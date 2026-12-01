data "aws_ssoadmin_instances" "this" {}

locals {
  instance_arn      = tolist(data.aws_ssoadmin_instances.this.arns)[0]
  identity_store_id = tolist(data.aws_ssoadmin_instances.this.identity_store_ids)[0]

  # AWS managed policies each engineering role gets in the dev account. Every role
  # starts with read-only access. Add policies here as each person's work becomes clear.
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

# Everyone, including the platform engineer, gets this in prod.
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

# The platform engineer gets bga-admin (made by hand) in dev and read-only in prod.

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
  permission_set_arn = aws_ssoadmin_permission_set.readonly.arn
  principal_type     = "USER"
  principal_id       = data.aws_identitystore_user.admin.user_id
  target_type        = "AWS_ACCOUNT"
  target_id          = local.prod_account_id
}
