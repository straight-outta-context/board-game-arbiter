#!/usr/bin/env bash
#
# Undoes everything setup.sh and the workflows created, in reverse order:
#   0. Removes the GitHub repository's variables, environments, and branch rules.
#   1. Destroys everything in prod, then dev.
#   2. Destroys the access folder (the GitHub deploy roles).
#   3. Stops if anything is still tagged in the dev or prod accounts, such as
#      resources someone made by hand, since closing an account does not always
#      stop their charges.
#   4. Destroys the org folder. This deletes teammates' sign-ins and the budget, and
#      closes the dev and prod accounts.
#   5. Deletes the state bucket.
#   6. Deletes the answers setup.sh saved, since a rebuild needs new account emails.
#
# Only what you made by hand in First-Time Setup is left: the Organization, IAM
# Identity Center, your own user, and bga-admin. None of them cost money.
# It is safe to run again if it stops partway.
#
# Run it from your own computer while signed in as bga-admin in the management account:
#
#   ./full-teardown.sh

set -euo pipefail

cd "$(dirname "$0")"

export AWS_PROFILE="${AWS_PROFILE:-bga-admin}"

MANAGEMENT_ID=$(aws sts get-caller-identity --query Account --output text)

if ! gh auth status > /dev/null 2>&1; then
  echo "You are not signed in to the GitHub CLI. Run: gh auth login" >&2
  exit 1
fi
REGION=$(aws configure get region || true)
REGION="${REGION:-us-east-1}"
BUCKET="bga-tfstate-$MANAGEMENT_ID"

if ! aws s3api head-bucket --bucket "$BUCKET" 2>/dev/null; then
  echo "The state bucket $BUCKET does not exist, so there is nothing to tear down."
  exit 0
fi

DEV_ID=$(aws organizations list-accounts --query "Accounts[?Name=='bga-dev' && Status=='ACTIVE'].Id" --output text)
PROD_ID=$(aws organizations list-accounts --query "Accounts[?Name=='bga-prod' && Status=='ACTIVE'].Id" --output text)

echo "This permanently deletes everything setup.sh created, including the dev and prod"
echo "accounts. Closed accounts cannot be reopened after 90 days, and their email"
echo "addresses can never be used for another AWS account."
echo
echo "  Management account: $MANAGEMENT_ID"
echo "  Dev account:        ${DEV_ID:-not found}"
echo "  Prod account:       ${PROD_ID:-not found}"
echo "  State bucket:       $BUCKET"
echo
read -r -p "Type the management account ID to continue: " ANSWER
if [[ "$ANSWER" != "$MANAGEMENT_ID" ]]; then
  echo "That does not match, so nothing was changed."
  exit 1
fi

# Points a folder at its state file in the state bucket.
init() {
  terraform -chdir="$1" init -input=false -reconfigure \
    -backend-config="bucket=$BUCKET" -backend-config="region=$REGION" \
    -backend-config="use_lockfile=true" > /dev/null
}

# 0. Remove the GitHub settings. The repo name comes from the access folder's state,
#    so this is skipped if the access folder is already gone.
init access
REPO=$(terraform -chdir=access output -raw github_repo 2>/dev/null || true)
if [[ -n "$REPO" ]]; then
  echo
  echo "Removing the GitHub settings from $REPO..."
  for ID in $(gh api "repos/$REPO/rulesets" --jq '.[] | select(.name == "bga-main" or .name == "bga-dev") | .id'); do
    gh api -X DELETE "repos/$REPO/rulesets/$ID"
  done
  # Deleting an environment also deletes its variables.
  for ENV in dev prod; do
    gh api -X DELETE "repos/$REPO/environments/$ENV" > /dev/null 2>&1 || true
  done
  for NAME in AWS_REGION TF_STATE_BUCKET PLATFORM_ENGINEER MONTHLY_BUDGET_USD MODEL_ENGINEERS; do
    gh variable delete "$NAME" --repo "$REPO" > /dev/null 2>&1 || true
  done
  gh secret delete ALERT_EMAIL --repo "$REPO" > /dev/null 2>&1 || true
  gh secret delete ROLE_ALERT_EMAILS --repo "$REPO" > /dev/null 2>&1 || true
fi

# 1. Destroy each environment, prod first.
for ENV in prod dev; do
  if [[ "$ENV" == "prod" ]]; then ACCOUNT_ID="$PROD_ID"; else ACCOUNT_ID="$DEV_ID"; fi
  [[ -z "$ACCOUNT_ID" ]] && continue

  echo
  echo "Destroying everything in $ENV..."
  init "environments/$ENV"
  terraform -chdir="environments/$ENV" destroy -input=false -auto-approve \
    -var "region=$REGION" \
    -var "expected_account_id=$ACCOUNT_ID" \
    -var "assume_role_arn=arn:aws:iam::$ACCOUNT_ID:role/OrganizationAccountAccessRole"
done

# 2. Destroy the access folder. Terraform only needs real values for the variables
#    it uses to look things up while destroying, so the rest are placeholders.
export TF_VAR_region="$REGION" TF_VAR_aws_profile="$AWS_PROFILE" TF_VAR_state_bucket="$BUCKET"
export TF_VAR_github_repo="${REPO:-unused/unused}" TF_VAR_github_subject_prefix="unused"
export TF_VAR_dev_account_email="unused" TF_VAR_prod_account_email="unused" TF_VAR_budget_alert_email="unused"

echo
echo "Removing the GitHub deploy roles..."
init access
# Skip folders that are already empty, such as when this script is run a second time.
if [[ -n "$(terraform -chdir=access state list)" ]]; then
  terraform -chdir=access destroy -input=false -auto-approve
fi

# 3. Stop if anything is left over. This only finds resources that have tags.
echo
echo "Checking the dev and prod accounts for leftover resources..."
FOUND_LEFTOVERS=false
for ACCOUNT_ID in "$DEV_ID" "$PROD_ID"; do
  [[ -z "$ACCOUNT_ID" ]] && continue
  read -r KEY SECRET TOKEN < <(aws sts assume-role \
    --role-arn "arn:aws:iam::$ACCOUNT_ID:role/OrganizationAccountAccessRole" \
    --role-session-name full-teardown \
    --query 'Credentials.[AccessKeyId,SecretAccessKey,SessionToken]' --output text)
  LEFTOVERS=$(env -u AWS_PROFILE AWS_ACCESS_KEY_ID="$KEY" AWS_SECRET_ACCESS_KEY="$SECRET" AWS_SESSION_TOKEN="$TOKEN" \
    aws resourcegroupstaggingapi get-resources --region "$REGION" \
    --query 'ResourceTagMappingList[].ResourceARN' --output text)
  if [[ -n "$LEFTOVERS" && "$LEFTOVERS" != "None" ]]; then
    echo "Account $ACCOUNT_ID still has these resources:"
    echo "$LEFTOVERS" | tr '\t' '\n' | sed 's/^/  /'
    FOUND_LEFTOVERS=true
  fi
done
if [[ "$FOUND_LEFTOVERS" == true ]]; then
  echo
  echo "Delete those resources by hand, then run ./full-teardown.sh again."
  exit 1
fi

# 4. Destroy the org folder.
echo
echo "Removing sign-ins and the budget, and closing the dev and prod accounts. This can take a few minutes..."
init org
if [[ -n "$(terraform -chdir=org state list)" ]]; then
  TF_VAR_admin_user_name=$(terraform -chdir=org output -raw admin_user_name)
  export TF_VAR_admin_user_name
  terraform -chdir=org destroy -input=false -auto-approve
fi

# 5. Empty and delete the state bucket. It has versioning, so every old version and
#    delete marker has to go too.
echo
echo "Deleting the state bucket $BUCKET..."
for KIND in Versions DeleteMarkers; do
  while true; do
    OBJECTS=$(aws s3api list-object-versions --bucket "$BUCKET" --max-items 1000 \
      --query "${KIND}[].{Key:Key,VersionId:VersionId}" --output json)
    if [[ "$OBJECTS" == "null" || "$OBJECTS" == "[]" ]]; then
      break
    fi
    aws s3api delete-objects --bucket "$BUCKET" --delete "{\"Objects\": $OBJECTS, \"Quiet\": true}" > /dev/null
  done
done
aws s3api delete-bucket --bucket "$BUCKET"

# 6. Delete the saved answers. A rebuild needs new emails for the dev and prod
#    accounts, so setup.sh should ask again.
rm -f org/terraform.tfvars access/terraform.tfvars

echo
echo "Done. To rebuild, run ./setup.sh again with new email addresses for the dev and"
echo "prod accounts, since the old ones cannot be reused."
