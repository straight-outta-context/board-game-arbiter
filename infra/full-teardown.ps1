# The PowerShell version of full-teardown.sh. Both do the same thing, so a change to
# one goes into the other in the same commit.
#
# Undoes everything setup.sh or setup.ps1 and the workflows created, in reverse order:
#   0. Removes the GitHub repository's variables, environments, and branch rules.
#   1. Destroys everything in prod, then dev.
#   2. Destroys the access folder (the GitHub deploy roles).
#   3. Stops if anything is still tagged in the dev or prod accounts, such as
#      resources someone made by hand, since closing an account does not always
#      stop their charges.
#   4. Destroys the org folder. This deletes teammates' sign-ins and the budget, and
#      closes the dev and prod accounts.
#   5. Deletes the state bucket.
#   6. Deletes the answers the setup script saved, since a rebuild needs new account emails.
#
# Only what you made by hand in First-Time Setup is left: the Organization, IAM
# Identity Center, your own user, and bga-admin. None of them cost money.
# It is safe to run again if it stops partway.
#
# Run it from your own computer while signed in as bga-admin in the management account:
#
#   .\full-teardown.ps1
#
# If PowerShell says running scripts is disabled, run it this way instead:
#
#   powershell -ExecutionPolicy Bypass -File .\full-teardown.ps1

$ErrorActionPreference = 'Stop'

# Environment variables this script sets, with their old values, so they can be put
# back when it ends. Unlike bash, PowerShell would otherwise keep them in your session.
$script:SavedEnv = @{}
function Set-ScriptEnv([string]$Name, [string]$Value) {
  if (-not $script:SavedEnv.ContainsKey($Name)) {
    $script:SavedEnv[$Name] = [Environment]::GetEnvironmentVariable($Name)
  }
  [Environment]::SetEnvironmentVariable($Name, $Value)
}

# Runs a command such as aws or terraform, returns its output, and stops the script
# if it fails.
function Invoke-Checked([scriptblock]$Command) {
  $output = & $Command
  if ($LASTEXITCODE -ne 0) { throw "This command failed: $Command" }
  $output
}

# Runs a command and returns its output, or nothing if it fails. Its errors are hidden.
function Get-OptionalOutput([scriptblock]$Command) {
  $previous = $ErrorActionPreference
  $ErrorActionPreference = 'Continue'
  try {
    $output = & $Command 2>$null
    if ($LASTEXITCODE -eq 0) { $output }
  } finally {
    $ErrorActionPreference = $previous
  }
}

# Runs a command, hides its output and errors, and returns whether it worked.
function Test-Command([scriptblock]$Command) {
  $previous = $ErrorActionPreference
  $ErrorActionPreference = 'Continue'
  try {
    & $Command 2>$null | Out-Null
    $LASTEXITCODE -eq 0
  } finally {
    $ErrorActionPreference = $previous
  }
}

Push-Location $PSScriptRoot
try {
  if (-not $env:AWS_PROFILE) { Set-ScriptEnv AWS_PROFILE 'bga-admin' }

  $MANAGEMENT_ID = Invoke-Checked { aws sts get-caller-identity --query Account --output text }

  if (-not (Test-Command { gh auth status })) { throw 'You are not signed in to the GitHub CLI. Run: gh auth login' }
  $REGION = Get-OptionalOutput { aws configure get region }
  if (-not $REGION) { $REGION = 'us-east-1' }
  $BUCKET = "bga-tfstate-$MANAGEMENT_ID"

  if (-not (Test-Command { aws s3api head-bucket --bucket $BUCKET })) {
    Write-Host "The state bucket $BUCKET does not exist, so there is nothing to tear down."
    return
  }

  $DEV_ID = Invoke-Checked { aws organizations list-accounts --query "Accounts[?Name=='bga-dev' && Status=='ACTIVE'].Id" --output text }
  $PROD_ID = Invoke-Checked { aws organizations list-accounts --query "Accounts[?Name=='bga-prod' && Status=='ACTIVE'].Id" --output text }

  Write-Host 'This permanently deletes everything setup.sh created, including the dev and prod'
  Write-Host 'accounts. Closed accounts cannot be reopened after 90 days, and their email'
  Write-Host 'addresses can never be used for another AWS account.'
  Write-Host ''
  Write-Host "  Management account: $MANAGEMENT_ID"
  Write-Host "  Dev account:        $(if ($DEV_ID) { $DEV_ID } else { 'not found' })"
  Write-Host "  Prod account:       $(if ($PROD_ID) { $PROD_ID } else { 'not found' })"
  Write-Host "  State bucket:       $BUCKET"
  Write-Host ''
  $ANSWER = Read-Host 'Type the management account ID to continue'
  if ($ANSWER -ne $MANAGEMENT_ID) {
    Write-Host 'That does not match, so nothing was changed.'
    return
  }

  # Points a folder at its state file in the state bucket.
  function Initialize-Folder([string]$Folder) {
    Invoke-Checked { terraform "-chdir=$Folder" init -input=false -reconfigure "-backend-config=bucket=$BUCKET" "-backend-config=region=$REGION" "-backend-config=use_lockfile=true" } | Out-Null
  }

  # 0. Remove the GitHub settings. The repo name comes from the access folder's state,
  #    so this is skipped if the access folder is already gone.
  Initialize-Folder 'access'
  $REPO = Get-OptionalOutput { terraform -chdir=access output -raw github_repo }
  if ($REPO) {
    Write-Host ''
    Write-Host "Removing the GitHub settings from $REPO..."
    # The rule list is filtered here rather than with --jq, because Windows PowerShell
    # drops the double quotes a jq filter needs.
    $rulesets = Invoke-Checked { gh api "repos/$REPO/rulesets" } | Out-String | ConvertFrom-Json
    foreach ($ruleset in ($rulesets | Where-Object { $_.name -eq 'bga-main' -or $_.name -eq 'bga-dev' })) {
      Invoke-Checked { gh api -X DELETE "repos/$REPO/rulesets/$($ruleset.id)" } | Out-Null
    }
    # Deleting an environment also deletes its variables.
    foreach ($ENV_NAME in @('dev', 'prod')) {
      Test-Command { gh api -X DELETE "repos/$REPO/environments/$ENV_NAME" } | Out-Null
    }
    foreach ($NAME in @('AWS_REGION', 'TF_STATE_BUCKET', 'PLATFORM_ENGINEER', 'MONTHLY_BUDGET_USD', 'MODEL_ENGINEERS')) {
      Test-Command { gh variable delete $NAME --repo $REPO } | Out-Null
    }
    Test-Command { gh secret delete ALERT_EMAIL --repo $REPO } | Out-Null
    Test-Command { gh secret delete ROLE_ALERT_EMAILS --repo $REPO } | Out-Null
  }

  # 1. Destroy each environment, prod first.
  foreach ($ENV_NAME in @('prod', 'dev')) {
    if ($ENV_NAME -eq 'prod') { $ACCOUNT_ID = $PROD_ID } else { $ACCOUNT_ID = $DEV_ID }
    if (-not $ACCOUNT_ID) { continue }

    Write-Host ''
    Write-Host "Destroying everything in $ENV_NAME..."
    Initialize-Folder "environments/$ENV_NAME"
    terraform "-chdir=environments/$ENV_NAME" destroy -input=false -auto-approve `
      -var "region=$REGION" `
      -var "expected_account_id=$ACCOUNT_ID" `
      -var "assume_role_arn=arn:aws:iam::${ACCOUNT_ID}:role/OrganizationAccountAccessRole"
    if ($LASTEXITCODE -ne 0) { throw "Terraform could not destroy $ENV_NAME." }
  }

  # 2. Destroy the access folder. Terraform only needs real values for the variables
  #    it uses to look things up while destroying, so the rest are placeholders.
  Set-ScriptEnv TF_VAR_region $REGION
  Set-ScriptEnv TF_VAR_aws_profile $env:AWS_PROFILE
  Set-ScriptEnv TF_VAR_state_bucket $BUCKET
  Set-ScriptEnv TF_VAR_github_repo $(if ($REPO) { $REPO } else { 'unused/unused' })
  Set-ScriptEnv TF_VAR_github_subject_prefix 'unused'
  Set-ScriptEnv TF_VAR_dev_account_email 'unused'
  Set-ScriptEnv TF_VAR_prod_account_email 'unused'
  Set-ScriptEnv TF_VAR_budget_alert_email 'unused'

  Write-Host ''
  Write-Host 'Removing the GitHub deploy roles...'
  Initialize-Folder 'access'
  # Skip folders that are already empty, such as when this script is run a second time.
  if (Invoke-Checked { terraform -chdir=access state list }) {
    terraform -chdir=access destroy -input=false -auto-approve
    if ($LASTEXITCODE -ne 0) { throw 'Terraform could not destroy the access folder.' }
  }

  # 3. Stop if anything is left over. This only finds resources that have tags.
  Write-Host ''
  Write-Host 'Checking the dev and prod accounts for leftover resources...'
  $FOUND_LEFTOVERS = $false
  foreach ($ACCOUNT_ID in @($DEV_ID, $PROD_ID)) {
    if (-not $ACCOUNT_ID) { continue }
    $KEY, $SECRET, $TOKEN = (Invoke-Checked { aws sts assume-role `
      --role-arn "arn:aws:iam::${ACCOUNT_ID}:role/OrganizationAccountAccessRole" `
      --role-session-name full-teardown `
      --query 'Credentials.[AccessKeyId,SecretAccessKey,SessionToken]' --output text }) -split '\s+'

    # Use the dev or prod account's keys for this one call, then go back to your profile.
    $profileBefore = $env:AWS_PROFILE
    Remove-Item Env:AWS_PROFILE
    $env:AWS_ACCESS_KEY_ID = $KEY; $env:AWS_SECRET_ACCESS_KEY = $SECRET; $env:AWS_SESSION_TOKEN = $TOKEN
    try {
      $LEFTOVERS = Invoke-Checked { aws resourcegroupstaggingapi get-resources --region $REGION `
        --query 'ResourceTagMappingList[].ResourceARN' --output text }
    } finally {
      Remove-Item Env:AWS_ACCESS_KEY_ID, Env:AWS_SECRET_ACCESS_KEY, Env:AWS_SESSION_TOKEN
      $env:AWS_PROFILE = $profileBefore
    }

    $LEFTOVERS = ($LEFTOVERS | Out-String).Trim()
    if ($LEFTOVERS -and $LEFTOVERS -ne 'None') {
      Write-Host "Account $ACCOUNT_ID still has these resources:"
      $LEFTOVERS -split '\s+' | ForEach-Object { Write-Host "  $_" }
      $FOUND_LEFTOVERS = $true
    }
  }
  if ($FOUND_LEFTOVERS) {
    Write-Host ''
    Write-Host 'Delete those resources by hand, then run .\full-teardown.ps1 again.'
    throw 'Leftover resources found.'
  }

  # 4. Destroy the org folder.
  Write-Host ''
  Write-Host 'Removing sign-ins and the budget, and closing the dev and prod accounts. This can take a few minutes...'
  Initialize-Folder 'org'
  if (Invoke-Checked { terraform -chdir=org state list }) {
    Set-ScriptEnv TF_VAR_admin_user_name (Invoke-Checked { terraform -chdir=org output -raw admin_user_name })
    terraform -chdir=org destroy -input=false -auto-approve
    if ($LASTEXITCODE -ne 0) { throw 'Terraform could not destroy the org folder.' }
  }

  # 5. Empty and delete the state bucket. It has versioning, so every old version and
  #    delete marker has to go too. The list goes through a file, because Windows
  #    PowerShell drops the double quotes in JSON passed as an argument.
  Write-Host ''
  Write-Host "Deleting the state bucket $BUCKET..."
  $deleteFile = [IO.Path]::GetTempFileName()
  try {
    foreach ($KIND in @('Versions', 'DeleteMarkers')) {
      while ($true) {
        $OBJECTS = (Invoke-Checked { aws s3api list-object-versions --bucket $BUCKET --max-items 1000 `
          --query "${KIND}[].{Key:Key,VersionId:VersionId}" --output json } | Out-String).Trim()
        if ($OBJECTS -eq 'null' -or $OBJECTS -eq '[]') { break }
        [IO.File]::WriteAllText($deleteFile, "{`"Objects`": $OBJECTS, `"Quiet`": true}", (New-Object Text.UTF8Encoding $false))
        Invoke-Checked { aws s3api delete-objects --bucket $BUCKET --delete "file://$deleteFile" } | Out-Null
      }
    }
  } finally {
    Remove-Item $deleteFile -ErrorAction SilentlyContinue
  }
  Invoke-Checked { aws s3api delete-bucket --bucket $BUCKET } | Out-Null

  # 6. Delete the saved answers. A rebuild needs new emails for the dev and prod
  #    accounts, so the setup script should ask again.
  Remove-Item 'org/terraform.tfvars', 'access/terraform.tfvars' -ErrorAction SilentlyContinue

  Write-Host ''
  Write-Host 'Done. To rebuild, run the setup script again with new email addresses for the dev'
  Write-Host 'and prod accounts, since the old ones cannot be reused.'
} finally {
  foreach ($name in $script:SavedEnv.Keys) {
    [Environment]::SetEnvironmentVariable($name, $script:SavedEnv[$name])
  }
  Pop-Location
}
