#!/usr/bin/env bash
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
#   ./setup.sh

set -euo pipefail

cd "$(dirname "$0")"

export AWS_PROFILE="${AWS_PROFILE:-bga-admin}"

# Prints a question and returns the answer. A second argument is the default.
ask() {
  local answer
  if [[ -n "${2:-}" ]]; then
    read -e -r -p "$1 [$2]: " answer
    echo "${answer:-$2}"
  else
    read -e -r -p "$1: " answer
    echo "$answer"
  fi
}

if ! ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text 2>/dev/null); then
  echo "You are not signed in. Run: aws sso login --profile $AWS_PROFILE" >&2
  exit 1
fi

if ! gh auth status > /dev/null 2>&1; then
  echo "You are not signed in to the GitHub CLI. Run: gh auth login" >&2
  exit 1
fi

REGION=$(aws configure get region || true)
REGION="${REGION:-us-east-1}"
BUCKET="bga-tfstate-$ACCOUNT_ID"

echo "Management account: $ACCOUNT_ID"
echo "Region:             $REGION"
echo "State bucket:       $BUCKET"

# 1. Get the settings. The first run asks for them and saves them in terraform.tfvars
#    files, which Terraform reads on its own and git ignores. Later runs use the saved
#    files, so to change a setting, edit the file and run this again.

ORG_ANSWERS=org/terraform.tfvars
ACCESS_ANSWERS=access/terraform.tfvars

if [[ -f "$ORG_ANSWERS" && -f "$ACCESS_ANSWERS" ]]; then
  echo
  echo "Using the answers saved in infra/$ORG_ANSWERS and infra/$ACCESS_ANSWERS."
  echo "To change one, such as adding a teammate, edit that file and run this again."
else
  echo
  echo "The dev and prod accounts each need their own email address. You can use plus"
  echo "addresses of your own email, such as name+bga-dev@gmail.com and name+bga-prod@gmail.com."
  echo "After a full tear down, use new addresses, since a closed account's email cannot be reused."
  DEV_EMAIL=$(ask "Email for the dev account")
  PROD_EMAIL=$(ask "Email for the prod account")
  ADMIN_USER=$(ask "Your IAM Identity Center username")
  BUDGET_EMAIL=$(ask "Email for budget alerts")
  BUDGET_LIMIT=$(ask "Monthly budget in US dollars" "100")

  echo
  echo "Now enter every teammate, one at a time. Leave the username empty when you are done."
  TEAM=""
  while true; do
    USERNAME=$(ask "Teammate username")
    [[ -z "$USERNAME" ]] && break
    EMAIL=$(ask "  Email")
    FIRST=$(ask "  First name")
    LAST=$(ask "  Last name")
    ROLE=""
    until [[ "$ROLE" == "model-eng" || "$ROLE" == "data-eng" || "$ROLE" == "frontend-eng" ]]; do
      ROLE=$(ask "  Role (model-eng, data-eng, or frontend-eng)")
    done
    GITHUB_USER=$(ask "  GitHub username, or leave empty")
    GITHUB_FIELD=""
    if [[ -n "$GITHUB_USER" ]]; then
      GITHUB_FIELD=", github_username = \"$GITHUB_USER\""
    fi
    TEAM+="  \"$USERNAME\" = { email = \"$EMAIL\", first_name = \"$FIRST\", last_name = \"$LAST\", role = \"$ROLE\"$GITHUB_FIELD }"$'\n'
  done

  echo
  echo "Now enter the GitHub repository this project lives in. Write it as the owner, a"
  echo "slash, and the repository name, the same way it appears in the repository's URL."
  echo "For https://github.com/my-team/board-game-arbiter, enter my-team/board-game-arbiter."
  GUESS=$(git remote get-url origin 2>/dev/null | sed -E 's#.*github\.com[:/]##; s#\.git$##' || true)
  if [[ -n "$GUESS" ]]; then
    echo "This folder's git remote points to $GUESS. Press Enter to use it."
  fi
  GITHUB_REPO=""
  until [[ "$GITHUB_REPO" =~ ^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$ ]]; do
    [[ -n "$GITHUB_REPO" ]] && echo "  That is not in owner/name form. Try again."
    GITHUB_REPO=$(ask "GitHub repository" "$GUESS")
  done

  cat > "$ORG_ANSWERS" <<EOF
# Saved by setup.sh. Git ignores this file. Edit it and run ./setup.sh again to make
# changes. Anyone you remove from team_members loses their sign-in.

dev_account_email  = "$DEV_EMAIL"
prod_account_email = "$PROD_EMAIL"
admin_user_name    = "$ADMIN_USER"
budget_alert_email = "$BUDGET_EMAIL"
budget_limit_usd   = $BUDGET_LIMIT

# Role is model-eng, data-eng, or frontend-eng. github_username is optional. To let
# someone outside model-eng run the Approve model workflow, add approves_models = true.
team_members = {
${TEAM}}
EOF

  cat > "$ACCESS_ANSWERS" <<EOF
# Saved by setup.sh. Git ignores this file. Edit it and run ./setup.sh again to make
# changes.

github_repo = "$GITHUB_REPO"
EOF

  # Lines the file up the way Terraform formats it.
  terraform fmt "$ORG_ANSWERS" > /dev/null

  echo
  echo "Saved your answers in infra/$ORG_ANSWERS and infra/$ACCESS_ANSWERS."
fi

GITHUB_REPO=$(sed -n 's/^github_repo *= *"\(.*\)"$/\1/p' "$ACCESS_ANSWERS")

# These are worked out on every run, so they are not saved. Terraform reads any
# environment variable that starts with TF_VAR_ as the value of that variable.
# GitHub names the repo with its ID numbers in workflow sign-in tokens, so ask GitHub
# for the exact name the deploy roles should trust.
SUBJECT_PREFIX=$(gh api "repos/$GITHUB_REPO/actions/oidc/customization/sub" --jq .sub_claim_prefix)
export TF_VAR_region="$REGION" TF_VAR_aws_profile="$AWS_PROFILE" TF_VAR_state_bucket="$BUCKET"
export TF_VAR_github_subject_prefix="$SUBJECT_PREFIX"

# 2. Create the state bucket.

if ! aws s3api head-bucket --bucket "$BUCKET" 2>/dev/null; then
  echo
  echo "Creating the state bucket..."
  if [[ "$REGION" == "us-east-1" ]]; then
    aws s3api create-bucket --bucket "$BUCKET" --region "$REGION" > /dev/null
  else
    aws s3api create-bucket --bucket "$BUCKET" --region "$REGION" \
      --create-bucket-configuration "LocationConstraint=$REGION" > /dev/null
  fi
  aws s3api put-bucket-versioning --bucket "$BUCKET" --versioning-configuration Status=Enabled
fi

# 3. Run the org folder, then the access folder. Each one shows its plan and asks
#    you to type yes before changing anything.

for FOLDER in org access; do
  echo
  echo "Running the $FOLDER folder..."
  terraform -chdir="$FOLDER" init -input=false -reconfigure \
    -backend-config="bucket=$BUCKET" -backend-config="region=$REGION" \
    -backend-config="profile=$AWS_PROFILE" -backend-config="use_lockfile=true" > /dev/null
  terraform -chdir="$FOLDER" apply
done

# 4. Set up the GitHub repository.

echo
echo "Setting up the GitHub repository..."
REPO="$GITHUB_REPO"
DEV_ACCOUNT=$(terraform -chdir=org output -raw dev_account_id)
PROD_ACCOUNT=$(terraform -chdir=org output -raw prod_account_id)
DEV_ROLE=$(terraform -chdir=access output -raw dev_deploy_role_arn)
PROD_ROLE=$(terraform -chdir=access output -raw prod_deploy_role_arn)

gh repo edit "$REPO" --default-branch dev

# Values every workflow needs.
gh variable set AWS_REGION --repo "$REPO" --body "$REGION"
gh variable set TF_STATE_BUCKET --repo "$REPO" --body "$BUCKET"
gh variable set PLATFORM_ENGINEER --repo "$REPO" --body "$(gh api user --jq .login)"

# Alarm emails go to the budget alert address, and the daily spend alarm follows the
# monthly budget. The email is a secret so the public deploy logs never show it.
ALERT_EMAIL=$(sed -n 's/^budget_alert_email *= *"\(.*\)"$/\1/p' "$ORG_ANSWERS")
BUDGET_USD=$(sed -n 's/^budget_limit_usd *= *\([0-9.]*\).*$/\1/p' "$ORG_ANSWERS")
gh secret set ALERT_EMAIL --repo "$REPO" --body "$ALERT_EMAIL"
gh variable set MONTHLY_BUDGET_USD --repo "$REPO" --body "$BUDGET_USD"
# Each teammate also gets the alarms for their role, grouped by role in org/outputs.tf.
gh secret set ROLE_ALERT_EMAILS --repo "$REPO" --body "$(terraform -chdir=org output -json role_alert_emails)"
# GitHub users who may run the Approve model workflow, besides the platform engineer.
gh variable set MODEL_ENGINEERS --repo "$REPO" --body "$(terraform -chdir=org output -json model_engineers)"

# One GitHub environment for each AWS environment. Each only accepts deploys from its
# own branch.
for ENV in dev prod; do
  if [[ "$ENV" == dev ]]; then
    BRANCH=dev; ACCOUNT=$DEV_ACCOUNT; ROLE=$DEV_ROLE
  else
    BRANCH=main; ACCOUNT=$PROD_ACCOUNT; ROLE=$PROD_ROLE
  fi
  gh api -X PUT "repos/$REPO/environments/$ENV" --input - > /dev/null <<< \
    '{"deployment_branch_policy": {"protected_branches": false, "custom_branch_policies": true}}'
  # This fails harmlessly if the branch is already allowed from an earlier run.
  gh api -X POST "repos/$REPO/environments/$ENV/deployment-branch-policies" \
    -f name="$BRANCH" -f type=branch > /dev/null 2>&1 || true
  gh variable set AWS_ROLE_ARN --repo "$REPO" --env "$ENV" --body "$ROLE"
  gh variable set AWS_ACCOUNT_ID --repo "$REPO" --env "$ENV" --body "$ACCOUNT"
done

# Branch rules. If a rule with the same name exists, it gets replaced instead of
# duplicated.
ruleset() {
  local ID
  ID=$(gh api "repos/$REPO/rulesets" --jq ".[] | select(.name == \"$1\") | .id")
  if [[ -n "$ID" ]]; then
    gh api -X PUT "repos/$REPO/rulesets/$ID" --input - > /dev/null
  else
    gh api -X POST "repos/$REPO/rulesets" --input - > /dev/null
  fi
}

# main: a pull request with one approval, merge commits only, and no force pushes or
# deleting.
ruleset bga-main <<'JSON'
{"name": "bga-main", "target": "branch", "enforcement": "active",
 "conditions": {"ref_name": {"include": ["refs/heads/main"], "exclude": []}},
 "rules": [{"type": "deletion"}, {"type": "non_fast_forward"},
   {"type": "pull_request", "parameters": {"required_approving_review_count": 1,
     "dismiss_stale_reviews_on_push": false, "require_code_owner_review": false,
     "require_last_push_approval": false, "required_review_thread_resolution": false,
     "allowed_merge_methods": ["merge"]}}]}
JSON

# dev: no review needed, but no force pushes or deleting.
ruleset bga-dev <<'JSON'
{"name": "bga-dev", "target": "branch", "enforcement": "active",
 "conditions": {"ref_name": {"include": ["refs/heads/dev"], "exclude": []}},
 "rules": [{"type": "deletion"}, {"type": "non_fast_forward"}]}
JSON

echo
echo "Done. The dev account is $DEV_ACCOUNT and the prod account is $PROD_ACCOUNT."
