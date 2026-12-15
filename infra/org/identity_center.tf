data "aws_ssoadmin_instances" "this" {}

locals {
  instance_arn      = tolist(data.aws_ssoadmin_instances.this.arns)[0]
  identity_store_id = tolist(data.aws_ssoadmin_instances.this.identity_store_ids)[0]

  # AWS managed policies each engineering role gets in the dev account. Every role
  # starts with read-only access. Extra permissions for a role go in its policy in
  # the next section.
  eng_roles = {
    model-eng    = ["arn:aws:iam::aws:policy/ReadOnlyAccess"]
    data-eng     = ["arn:aws:iam::aws:policy/ReadOnlyAccess"]
    frontend-eng = ["arn:aws:iam::aws:policy/ReadOnlyAccess"]
  }

  eng_policy_attachments = merge([
    for role, policies in local.eng_roles : {
      for policy in policies : "${role}/${element(split("/", policy), 1)}" => {
        role   = role
        policy = policy
      }
    }
  ]...)

  dev_account_id  = aws_organizations_account.env["dev"].id
  prod_account_id = aws_organizations_account.env["prod"].id

  # Teammates who may approve model versions: everyone with the model-eng role, unless
  # their approves_models is false, plus anyone whose approves_models is true. They get
  # bga-model-approver in prod, and outputs.tf lists their GitHub usernames for the
  # Approve model workflow.
  model_approvers = {
    for username, member in var.team_members : username => member
    if coalesce(member.approves_models, member.role == "model-eng")
  }
}

# Permission sets. These show up as roles when someone signs in through the access portal.

resource "aws_ssoadmin_permission_set" "eng" {
  for_each = local.eng_roles

  name             = "bga-${each.key}"
  description      = "Board Game Arbiter ${each.key} access to the dev account"
  instance_arn     = local.instance_arn
  session_duration = "PT8H"
}

resource "aws_ssoadmin_managed_policy_attachment" "eng" {
  for_each = local.eng_policy_attachments

  instance_arn       = local.instance_arn
  permission_set_arn = aws_ssoadmin_permission_set.eng[each.value.role].arn
  managed_policy_arn = each.value.policy
}

# Extra permissions some roles need in the dev account, on top of read-only. These only
# point at the dev account. Prod's one exception, model approval, is in
# bga-model-approver below. The bucket
# names must match the ones in infra/modules/app/.

locals {
  haiku_model_id = "anthropic.claude-haiku-4-5-20251001-v1:0"

  # Haiku runs through a US inference profile that can send a request to any of these
  # regions, so each region's copy of the model has to be allowed.
  haiku_regions = ["us-east-1", "us-east-2", "us-west-2"]

  haiku_profile_arn = "arn:aws:bedrock:${var.region}:${local.dev_account_id}:inference-profile/us.${local.haiku_model_id}"
  vector_bucket_arn = "arn:aws:s3vectors:${var.region}:${local.dev_account_id}:bucket/bga-dev-vectors"
  data_bucket_arn   = "arn:aws:s3:::board-game-arbiter-data-dev"
}

# The model engineer calls Haiku and Titan, and reads and writes the vector index.
data "aws_iam_policy_document" "model_eng" {
  statement {
    sid       = "UseHaikuThroughItsProfile"
    actions   = ["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"]
    resources = [local.haiku_profile_arn]
  }

  statement {
    sid       = "HaikuInEachRegionOfItsProfile"
    actions   = ["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"]
    resources = [for region in local.haiku_regions : "arn:aws:bedrock:${region}::foundation-model/${local.haiku_model_id}"]

    # Only when the request comes through the profile, not by calling a region directly.
    condition {
      test     = "StringLike"
      variable = "bedrock:InferenceProfileArn"
      values   = [local.haiku_profile_arn]
    }
  }

  statement {
    sid       = "EmbedWithTitan"
    actions   = ["bedrock:InvokeModel"]
    resources = ["arn:aws:bedrock:${var.region}::foundation-model/amazon.titan-embed-text-v2:0"]
  }

  # GetVectors is needed for searches that return metadata.
  statement {
    sid = "ReadAndWriteTheVectorIndex"
    actions = [
      "s3vectors:GetVectorBucket",
      "s3vectors:GetIndex",
      "s3vectors:ListIndexes",
      "s3vectors:QueryVectors",
      "s3vectors:GetVectors",
      "s3vectors:ListVectors",
      "s3vectors:PutVectors",
      "s3vectors:DeleteVectors",
    ]
    resources = [local.vector_bucket_arn, "${local.vector_bucket_arn}/index/*"]
  }

  # Adding a model version and writing evaluation results onto it. Read-only access
  # already covers listing and describing versions. Approving one uses the same
  # UpdateModelPackage action.
  statement {
    sid     = "RegisterAndScoreModelVersions"
    actions = ["sagemaker:CreateModelPackage", "sagemaker:UpdateModelPackage"]
    resources = [
      "arn:aws:sagemaker:${var.region}:${local.dev_account_id}:model-package-group/bga-rag",
      "arn:aws:sagemaker:${var.region}:${local.dev_account_id}:model-package/bga-rag/*",
    ]
  }

  # Running a model version whose prompt is stored in Bedrock Prompt Management, for
  # example when evaluating it locally. The deploy workflow publishes the prompts.
  statement {
    sid       = "RunStoredPrompts"
    actions   = ["bedrock:RenderPrompt"]
    resources = ["arn:aws:bedrock:${var.region}:${local.dev_account_id}:prompt/*"]
  }

  # Reading and changing which model versions the dev API serves, with dev.routing.
  statement {
    sid = "ChangeModelRoutingInDev"
    actions = [
      "appconfig:StartConfigurationSession",
      "appconfig:GetLatestConfiguration",
      "appconfig:CreateHostedConfigurationVersion",
      "appconfig:StartDeployment",
    ]
    resources = [
      "arn:aws:appconfig:${var.region}:${local.dev_account_id}:application/*",
      "arn:aws:appconfig:${var.region}:${local.dev_account_id}:deploymentstrategy/*",
    ]
  }
}

# The data engineer uploads rulebooks and their extracted text and chunks to the data
# bucket. Read-only access already covers reading and listing it.
data "aws_iam_policy_document" "data_eng" {
  statement {
    sid       = "WriteTheDataBucket"
    actions   = ["s3:PutObject", "s3:DeleteObject"]
    resources = ["${local.data_bucket_arn}/*"]
  }
}

resource "aws_ssoadmin_permission_set_inline_policy" "eng" {
  for_each = {
    model-eng = data.aws_iam_policy_document.model_eng.json
    data-eng  = data.aws_iam_policy_document.data_eng.json
  }

  instance_arn       = local.instance_arn
  permission_set_arn = aws_ssoadmin_permission_set.eng[each.key].arn
  inline_policy      = each.value
}

# Every engineering group gets this in prod.
resource "aws_ssoadmin_permission_set" "readonly" {
  name             = "bga-readonly"
  description      = "Board Game Arbiter read-only access, used for prod"
  instance_arn     = local.instance_arn
  session_duration = "PT8H"
}

resource "aws_ssoadmin_managed_policy_attachment" "readonly" {
  instance_arn       = local.instance_arn
  permission_set_arn = aws_ssoadmin_permission_set.readonly.arn
  managed_policy_arn = "arn:aws:iam::aws:policy/ReadOnlyAccess"
}

# Everyone in local.model_approvers and the platform engineer get this in prod, on top of
# read-only. It adds only what approving a model version needs: reading which version is stable,
# and changing a version's approval status, which starts its canary.
resource "aws_ssoadmin_permission_set" "model_approver" {
  name             = "bga-model-approver"
  description      = "Board Game Arbiter read-only access plus model approval, used for prod"
  instance_arn     = local.instance_arn
  session_duration = "PT8H"
}

resource "aws_ssoadmin_managed_policy_attachment" "model_approver" {
  instance_arn       = local.instance_arn
  permission_set_arn = aws_ssoadmin_permission_set.model_approver.arn
  managed_policy_arn = "arn:aws:iam::aws:policy/ReadOnlyAccess"
}

data "aws_iam_policy_document" "model_approver" {
  # Read-only access already covers listing and describing versions.
  statement {
    sid       = "ApproveOrRejectModelVersions"
    actions   = ["sagemaker:UpdateModelPackage"]
    resources = ["arn:aws:sagemaker:${var.region}:${local.prod_account_id}:model-package/bga-rag/*"]
  }

  # Reading the routing, with dev.routing show, to find the stable version to compare
  # against. Changing the routing stays with the canary workflow.
  statement {
    sid       = "ReadModelRouting"
    actions   = ["appconfig:StartConfigurationSession", "appconfig:GetLatestConfiguration"]
    resources = ["arn:aws:appconfig:${var.region}:${local.prod_account_id}:application/*"]
  }
}

resource "aws_ssoadmin_permission_set_inline_policy" "model_approver" {
  instance_arn       = local.instance_arn
  permission_set_arn = aws_ssoadmin_permission_set.model_approver.arn
  inline_policy      = data.aws_iam_policy_document.model_approver.json
}

# One group per engineering role, and the team members in them.

resource "aws_identitystore_group" "eng" {
  for_each = local.eng_roles

  identity_store_id = local.identity_store_id
  display_name      = "bga-${each.key}"
  description       = "Board Game Arbiter ${each.key}"
}

resource "aws_identitystore_user" "member" {
  for_each = var.team_members

  identity_store_id = local.identity_store_id
  user_name         = each.key
  display_name      = "${each.value.first_name} ${each.value.last_name}"

  name {
    given_name  = each.value.first_name
    family_name = each.value.last_name
  }

  emails {
    value   = each.value.email
    primary = true
  }
}

resource "aws_identitystore_group_membership" "member" {
  for_each = var.team_members

  identity_store_id = local.identity_store_id
  group_id          = aws_identitystore_group.eng[each.value.role].group_id
  member_id         = aws_identitystore_user.member[each.key].user_id
}

# Engineering groups get their own role in dev and read-only in prod.

resource "aws_ssoadmin_account_assignment" "eng_dev" {
  for_each = local.eng_roles

  instance_arn       = local.instance_arn
  permission_set_arn = aws_ssoadmin_permission_set.eng[each.key].arn
  principal_type     = "GROUP"
  principal_id       = aws_identitystore_group.eng[each.key].group_id
  target_type        = "AWS_ACCOUNT"
  target_id          = local.dev_account_id
}

resource "aws_ssoadmin_account_assignment" "eng_prod" {
  for_each = local.eng_roles

  instance_arn       = local.instance_arn
  permission_set_arn = aws_ssoadmin_permission_set.readonly.arn
  principal_type     = "GROUP"
  principal_id       = aws_identitystore_group.eng[each.key].group_id
  target_type        = "AWS_ACCOUNT"
  target_id          = local.prod_account_id
}

# Each teammate who may approve model versions also gets bga-model-approver in prod.
resource "aws_ssoadmin_account_assignment" "approver_prod" {
  for_each = local.model_approvers

  instance_arn       = local.instance_arn
  permission_set_arn = aws_ssoadmin_permission_set.model_approver.arn
  principal_type     = "USER"
  principal_id       = aws_identitystore_user.member[each.key].user_id
  target_type        = "AWS_ACCOUNT"
  target_id          = local.prod_account_id
}

# The platform engineer gets bga-admin (made by hand) in dev and bga-model-approver in
# prod, so they can approve a model version when the model engineer is away.

data "aws_ssoadmin_permission_set" "admin" {
  instance_arn = local.instance_arn
  name         = "bga-admin"
}

data "aws_identitystore_user" "admin" {
  identity_store_id = local.identity_store_id

  alternate_identifier {
    unique_attribute {
      attribute_path  = "UserName"
      attribute_value = var.admin_user_name
    }
  }
}

resource "aws_ssoadmin_account_assignment" "admin_dev" {
  instance_arn       = local.instance_arn
  permission_set_arn = data.aws_ssoadmin_permission_set.admin.arn
  principal_type     = "USER"
  principal_id       = data.aws_identitystore_user.admin.user_id
  target_type        = "AWS_ACCOUNT"
  target_id          = local.dev_account_id
}

resource "aws_ssoadmin_account_assignment" "admin_prod" {
  instance_arn       = local.instance_arn
  permission_set_arn = aws_ssoadmin_permission_set.model_approver.arn
  principal_type     = "USER"
  principal_id       = data.aws_identitystore_user.admin.user_id
  target_type        = "AWS_ACCOUNT"
  target_id          = local.prod_account_id
}
