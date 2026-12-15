# The PowerShell version of setup.sh. Both do the same thing, so a change to one
# goes into the other in the same commit.
#
# Sets up everything Terraform manages outside the dev and prod environments:
#   1. Asks for the project's settings the first time and saves them in
#      org/terraform.tfvars and access/terraform.tfvars. Later runs use those files.
#   2. Creates the state bucket if it does not exist.
#   3. Runs the org folder, then the access folder.
#   4. Sets up the GitHub repository's variables, environments, and branch rules.
#
# The repository needs its first commit and both the main and dev branches before
# you run this. Run it from your own computer while signed in as bga-admin in the
# management account and signed in to the GitHub CLI as a repository admin:
#
#   .\setup.ps1
#
# If PowerShell says running scripts is disabled, run it this way instead:
#
#   powershell -ExecutionPolicy Bypass -File .\setup.ps1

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

# Prints a question and returns the answer. A second argument is the default.
function Ask([string]$Question, [string]$Default = '') {
  if ($Default) {
    $answer = Read-Host "$Question [$Default]"
    if ($answer) { return $answer }
    return $Default
  }
  Read-Host $Question
}

# Writes a file as UTF-8 without a byte order mark, which Windows PowerShell adds by
# default.
function Write-PlainFile([string]$Path, [string]$Text) {
  [IO.File]::WriteAllText((Join-Path $PSScriptRoot $Path), $Text, (New-Object Text.UTF8Encoding $false))
}

Push-Location $PSScriptRoot
try {
  if (-not $env:AWS_PROFILE) { Set-ScriptEnv AWS_PROFILE 'bga-admin' }

  $ACCOUNT_ID = Get-OptionalOutput { aws sts get-caller-identity --query Account --output text }
  if (-not $ACCOUNT_ID) { throw "You are not signed in. Run: aws sso login --profile $env:AWS_PROFILE" }

  if (-not (Test-Command { gh auth status })) { throw 'You are not signed in to the GitHub CLI. Run: gh auth login' }

  $REGION = Get-OptionalOutput { aws configure get region }
  if (-not $REGION) { $REGION = 'us-east-1' }
  $BUCKET = "bga-tfstate-$ACCOUNT_ID"

  Write-Host "Management account: $ACCOUNT_ID"
  Write-Host "Region:             $REGION"
  Write-Host "State bucket:       $BUCKET"

  # 1. Get the settings. The first run asks for them and saves them in terraform.tfvars
  #    files, which Terraform reads on its own and git ignores. Later runs use the saved
  #    files, so to change a setting, edit the file and run this again.

  $ORG_ANSWERS = 'org/terraform.tfvars'
  $ACCESS_ANSWERS = 'access/terraform.tfvars'

  if ((Test-Path $ORG_ANSWERS) -and (Test-Path $ACCESS_ANSWERS)) {
    Write-Host ''
    Write-Host "Using the answers saved in infra/$ORG_ANSWERS and infra/$ACCESS_ANSWERS."
    Write-Host 'To change one, such as adding a teammate, edit that file and run this again.'
  } else {
    Write-Host ''
    Write-Host 'The dev and prod accounts each need their own email address. You can use plus'
    Write-Host 'addresses of your own email, such as name+bga-dev@gmail.com and name+bga-prod@gmail.com.'
    Write-Host "After a full tear down, use new addresses, since a closed account's email cannot be reused."
    $DEV_EMAIL = Ask 'Email for the dev account'
    $PROD_EMAIL = Ask 'Email for the prod account'
    $ADMIN_USER = Ask 'Your IAM Identity Center username'
    $BUDGET_EMAIL = Ask 'Email for budget alerts'
    $BUDGET_LIMIT = Ask 'Monthly budget in US dollars' '100'

    Write-Host ''
    Write-Host 'Now enter every teammate, one at a time. Leave the username empty when you are done.'
    $TEAM = ''
    while ($true) {
      $USERNAME = Ask 'Teammate username'
      if (-not $USERNAME) { break }
      $EMAIL = Ask '  Email'
      $FIRST = Ask '  First name'
      $LAST = Ask '  Last name'
      do {
        $ROLE = Ask '  Role (model-eng, data-eng, or frontend-eng)'
      } until ($ROLE -in @('model-eng', 'data-eng', 'frontend-eng'))
      $GITHUB_USER = Ask '  GitHub username, or leave empty'
      $GITHUB_FIELD = ''
      if ($GITHUB_USER) { $GITHUB_FIELD = ", github_username = `"$GITHUB_USER`"" }
      $TEAM += "  `"$USERNAME`" = { email = `"$EMAIL`", first_name = `"$FIRST`", last_name = `"$LAST`", role = `"$ROLE`"$GITHUB_FIELD }`n"
    }

    Write-Host ''
    Write-Host 'Now enter the GitHub repository this project lives in. Write it as the owner, a'
    Write-Host 'slash, and the repository name, the same way it appears in the repository''s URL.'
    Write-Host 'For https://github.com/my-team/board-game-arbiter, enter my-team/board-game-arbiter.'
    $GUESS = Get-OptionalOutput { git remote get-url origin }
    if ($GUESS) {
      $GUESS = ($GUESS -replace '.*github\.com[:/]', '') -replace '\.git$', ''
      Write-Host "This folder's git remote points to $GUESS. Press Enter to use it."
    }
    $GITHUB_REPO = ''
    while ($GITHUB_REPO -notmatch '^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$') {
      if ($GITHUB_REPO) { Write-Host '  That is not in owner/name form. Try again.' }
      $GITHUB_REPO = Ask 'GitHub repository' $GUESS
    }

    Write-PlainFile $ORG_ANSWERS @"
# Saved by setup.sh or setup.ps1. Git ignores this file. Edit it and run the setup
# script again to make changes. Anyone you remove from team_members loses their sign-in.

dev_account_email  = "$DEV_EMAIL"
prod_account_email = "$PROD_EMAIL"
admin_user_name    = "$ADMIN_USER"
budget_alert_email = "$BUDGET_EMAIL"
budget_limit_usd   = $BUDGET_LIMIT

# Role is model-eng, data-eng, or frontend-eng. github_username is optional. To let
# someone outside model-eng run the Approve model workflow, add approves_models = true.
team_members = {
$TEAM}

"@

    Write-PlainFile $ACCESS_ANSWERS @"
# Saved by setup.sh or setup.ps1. Git ignores this file. Edit it and run the setup
# script again to make changes.

github_repo = "$GITHUB_REPO"

"@

    # Lines the file up the way Terraform formats it.
    Invoke-Checked { terraform fmt $ORG_ANSWERS } | Out-Null

    Write-Host ''
    Write-Host "Saved your answers in infra/$ORG_ANSWERS and infra/$ACCESS_ANSWERS."
  }

  $GITHUB_REPO = (Select-String -Path $ACCESS_ANSWERS -Pattern '^github_repo *= *"(.*)"$').Matches[0].Groups[1].Value

  # These are worked out on every run, so they are not saved. Terraform reads any
  # environment variable that starts with TF_VAR_ as the value of that variable.
  # GitHub names the repo with its ID numbers in workflow sign-in tokens, so ask GitHub
  # for the exact name the deploy roles should trust.
  $SUBJECT_PREFIX = Invoke-Checked { gh api "repos/$GITHUB_REPO/actions/oidc/customization/sub" --jq .sub_claim_prefix }
  Set-ScriptEnv TF_VAR_region $REGION
  Set-ScriptEnv TF_VAR_aws_profile $env:AWS_PROFILE
  Set-ScriptEnv TF_VAR_state_bucket $BUCKET
  Set-ScriptEnv TF_VAR_github_subject_prefix $SUBJECT_PREFIX

  # 2. Create the state bucket.

  if (-not (Test-Command { aws s3api head-bucket --bucket $BUCKET })) {
    Write-Host ''
    Write-Host 'Creating the state bucket...'
    if ($REGION -eq 'us-east-1') {
      Invoke-Checked { aws s3api create-bucket --bucket $BUCKET --region $REGION } | Out-Null
    } else {
      Invoke-Checked { aws s3api create-bucket --bucket $BUCKET --region $REGION --create-bucket-configuration "LocationConstraint=$REGION" } | Out-Null
    }
    Invoke-Checked { aws s3api put-bucket-versioning --bucket $BUCKET --versioning-configuration Status=Enabled } | Out-Null
  }

  # 3. Run the org folder, then the access folder. Each one shows its plan and asks
  #    you to type yes before changing anything.

  foreach ($FOLDER in @('org', 'access')) {
    Write-Host ''
    Write-Host "Running the $FOLDER folder..."
    Invoke-Checked { terraform "-chdir=$FOLDER" init -input=false -reconfigure "-backend-config=bucket=$BUCKET" "-backend-config=region=$REGION" "-backend-config=profile=$env:AWS_PROFILE" "-backend-config=use_lockfile=true" } | Out-Null
    terraform "-chdir=$FOLDER" apply
    if ($LASTEXITCODE -ne 0) { throw "Terraform did not finish in the $FOLDER folder." }
  }

  # 4. Set up the GitHub repository.

  Write-Host ''
  Write-Host 'Setting up the GitHub repository...'
  $REPO = $GITHUB_REPO
  $DEV_ACCOUNT = Invoke-Checked { terraform -chdir=org output -raw dev_account_id }
  $PROD_ACCOUNT = Invoke-Checked { terraform -chdir=org output -raw prod_account_id }
  $DEV_ROLE = Invoke-Checked { terraform -chdir=access output -raw dev_deploy_role_arn }
  $PROD_ROLE = Invoke-Checked { terraform -chdir=access output -raw prod_deploy_role_arn }

  Invoke-Checked { gh repo edit $REPO --default-branch dev } | Out-Null

  # Values every workflow needs.
  $LOGIN = Invoke-Checked { gh api user --jq .login }
  Invoke-Checked { gh variable set AWS_REGION --repo $REPO --body $REGION } | Out-Null
  Invoke-Checked { gh variable set TF_STATE_BUCKET --repo $REPO --body $BUCKET } | Out-Null
  Invoke-Checked { gh variable set PLATFORM_ENGINEER --repo $REPO --body $LOGIN } | Out-Null

  # Alarm emails go to the budget alert address, and the daily spend alarm follows the
  # monthly budget. The email is a secret so the public deploy logs never show it.
  $ALERT_EMAIL = (Select-String -Path $ORG_ANSWERS -Pattern '^budget_alert_email\s*=\s*"(.*)"$').Matches[0].Groups[1].Value
  $BUDGET_USD = (Select-String -Path $ORG_ANSWERS -Pattern '^budget_limit_usd\s*=\s*([0-9.]+)').Matches[0].Groups[1].Value
  Invoke-Checked { gh secret set ALERT_EMAIL --repo $REPO --body $ALERT_EMAIL } | Out-Null
  Invoke-Checked { gh variable set MONTHLY_BUDGET_USD --repo $REPO --body $BUDGET_USD } | Out-Null
  # Each teammate also gets the alarms for their role, grouped by role in org/outputs.tf.
  $ROLE_EMAILS = (Invoke-Checked { terraform -chdir=org output -json role_alert_emails }) -join ''
  Invoke-Checked { gh secret set ROLE_ALERT_EMAILS --repo $REPO --body $ROLE_EMAILS } | Out-Null
  # GitHub users who may run the Approve model workflow, besides the platform engineer.
  $MODEL_ENGINEERS = (Invoke-Checked { terraform -chdir=org output -json model_engineers }) -join ''
  Invoke-Checked { gh variable set MODEL_ENGINEERS --repo $REPO --body $MODEL_ENGINEERS } | Out-Null

  # One GitHub environment for each AWS environment. Each only accepts deploys from its
  # own branch.
  foreach ($ENV_NAME in @('dev', 'prod')) {
    if ($ENV_NAME -eq 'dev') {
      $BRANCH = 'dev'; $ACCOUNT = $DEV_ACCOUNT; $ROLE = $DEV_ROLE
    } else {
      $BRANCH = 'main'; $ACCOUNT = $PROD_ACCOUNT; $ROLE = $PROD_ROLE
    }
    $policy = '{"deployment_branch_policy": {"protected_branches": false, "custom_branch_policies": true}}'
    Invoke-Checked { $policy | gh api -X PUT "repos/$REPO/environments/$ENV_NAME" --input - } | Out-Null
    # This fails harmlessly if the branch is already allowed from an earlier run.
    Test-Command { gh api -X POST "repos/$REPO/environments/$ENV_NAME/deployment-branch-policies" -f "name=$BRANCH" -f type=branch } | Out-Null
    Invoke-Checked { gh variable set AWS_ROLE_ARN --repo $REPO --env $ENV_NAME --body $ROLE } | Out-Null
    Invoke-Checked { gh variable set AWS_ACCOUNT_ID --repo $REPO --env $ENV_NAME --body $ACCOUNT } | Out-Null
  }

  # Branch rules. If a rule with the same name exists, it gets replaced instead of
  # duplicated. The rule list is filtered here rather than with --jq, because Windows
  # PowerShell drops the double quotes a jq filter needs.
  function Set-Ruleset([string]$Name, [string]$Json) {
    $existing = Invoke-Checked { gh api "repos/$REPO/rulesets" } | Out-String | ConvertFrom-Json
    $id = ($existing | Where-Object { $_.name -eq $Name } | Select-Object -First 1).id
    if ($id) {
      Invoke-Checked { $Json | gh api -X PUT "repos/$REPO/rulesets/$id" --input - } | Out-Null
    } else {
      Invoke-Checked { $Json | gh api -X POST "repos/$REPO/rulesets" --input - } | Out-Null
    }
  }

  # main: a pull request with one approval, merge commits only, and no force pushes or
  # deleting.
  Set-Ruleset 'bga-main' @'
{"name": "bga-main", "target": "branch", "enforcement": "active",
 "conditions": {"ref_name": {"include": ["refs/heads/main"], "exclude": []}},
 "rules": [{"type": "deletion"}, {"type": "non_fast_forward"},
   {"type": "pull_request", "parameters": {"required_approving_review_count": 1,
     "dismiss_stale_reviews_on_push": false, "require_code_owner_review": false,
     "require_last_push_approval": false, "required_review_thread_resolution": false,
     "allowed_merge_methods": ["merge"]}}]}
'@

  # dev: no review needed, but no force pushes or deleting.
  Set-Ruleset 'bga-dev' @'
{"name": "bga-dev", "target": "branch", "enforcement": "active",
 "conditions": {"ref_name": {"include": ["refs/heads/dev"], "exclude": []}},
 "rules": [{"type": "deletion"}, {"type": "non_fast_forward"}]}
'@

  Write-Host ''
  Write-Host "Done. The dev account is $DEV_ACCOUNT and the prod account is $PROD_ACCOUNT."
} finally {
  foreach ($name in $script:SavedEnv.Keys) {
    [Environment]::SetEnvironmentVariable($name, $script:SavedEnv[$name])
  }
  Pop-Location
}
