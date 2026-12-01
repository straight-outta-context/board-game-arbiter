#!/usr/bin/env bash
#
# Sets up everything Terraform manages outside the dev and prod environments:
#   1. Asks for the project's settings. It asks every time and saves nothing, so
#      whatever you answer this run is what AWS ends up with.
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
    read -r -p "$1 [$2]: " answer
    echo "${answer:-$2}"
  else
    read -r -p "$1: " answer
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

# 1. Ask for the settings. Terraform reads any environment variable that starts with
#    TF_VAR_ as the value of the variable with the same name.

echo
echo "The dev and prod accounts each need their own email address. You can use plus"
echo "addresses of your own email, such as name+bga-dev@gmail.com and name+bga-prod@gmail.com."
echo "After a full tear down, use new addresses, since a closed account's email cannot be reused."
TF_VAR_dev_account_email=$(ask "Email for the dev account")
TF_VAR_prod_account_email=$(ask "Email for the prod account")
TF_VAR_admin_user_name=$(ask "Your IAM Identity Center username")
TF_VAR_budget_alert_email=$(ask "Email for budget alerts")
TF_VAR_budget_limit_usd=$(ask "Monthly budget in US dollars" "100")

echo
echo "Now enter every teammate, one at a time. Anyone you leave out loses their sign-in."
echo "Leave the username empty when you are done."
TF_VAR_team_members="{"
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
  TF_VAR_team_members+=" \"$USERNAME\" = { email = \"$EMAIL\", first_name = \"$FIRST\", last_name = \"$LAST\", role = \"$ROLE\" },"
done
TF_VAR_team_members+=" }"

echo
echo "Now enter the GitHub repository this project lives in. Write it as the owner, a"
echo "slash, and the repository name, the same way it appears in the repository's URL."
echo "For https://github.com/my-team/board-game-arbiter, enter my-team/board-game-arbiter."
GUESS=$(git remote get-url origin 2>/dev/null | sed -E 's#.*github\.com[:/]##; s#\.git$##' || true)
if [[ -n "$GUESS" ]]; then
  echo "This folder's git remote points to $GUESS. Press Enter to use it."
fi
TF_VAR_github_repo=""
until [[ "$TF_VAR_github_repo" =~ ^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$ ]]; do
  [[ -n "$TF_VAR_github_repo" ]] && echo "  That is not in owner/name form. Try again."
  TF_VAR_github_repo=$(ask "GitHub repository" "$GUESS")
done

export TF_VAR_dev_account_email TF_VAR_prod_account_email TF_VAR_admin_user_name \
  TF_VAR_budget_alert_email TF_VAR_budget_limit_usd TF_VAR_team_members TF_VAR_github_repo
export TF_VAR_region="$REGION" TF_VAR_aws_profile="$AWS_PROFILE" TF_VAR_state_bucket="$BUCKET"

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
REPO="$TF_VAR_github_repo"
DEV_ACCOUNT=$(terraform -chdir=org output -raw dev_account_id)
PROD_ACCOUNT=$(terraform -chdir=org output -raw prod_account_id)
DEV_ROLE=$(terraform -chdir=access output -raw dev_deploy_role_arn)
PROD_ROLE=$(terraform -chdir=access output -raw prod_deploy_role_arn)

gh repo edit "$REPO" --default-branch dev

# Values every workflow needs.
gh variable set AWS_REGION --repo "$REPO" --body "$REGION"
gh variable set TF_STATE_BUCKET --repo "$REPO" --body "$BUCKET"
gh variable set PLATFORM_ENGINEER --repo "$REPO" --body "$(gh api user --jq .login)"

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
