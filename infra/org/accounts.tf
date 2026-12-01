# The dev and prod accounts. full-teardown.sh closes them when it destroys this folder.
resource "aws_organizations_account" "env" {
  for_each = {
    dev  = var.dev_account_email
    prod = var.prod_account_email
  }

  name              = "bga-${each.key}"
  email             = each.value
  role_name         = "OrganizationAccountAccessRole"
  close_on_deletion = true

  lifecycle {
    # Typing a different email in a later setup.sh run would otherwise close the
    # account and make a new one, so the email is only used when the account is created.
    ignore_changes = [email, role_name]
  }
}
