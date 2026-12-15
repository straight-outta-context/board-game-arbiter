output "dev_account_id" {
  value = local.dev_account_id
}

output "prod_account_id" {
  value = local.prod_account_id
}

# full-teardown.sh reads this so it does not have to ask for it.
output "admin_user_name" {
  value = var.admin_user_name
}

# setup.sh saves this as the ROLE_ALERT_EMAILS GitHub secret, so each teammate gets
# the alarms for their role.
output "role_alert_emails" {
  value = {
    for role in ["model-eng", "data-eng", "frontend-eng"] :
    role => [for member in values(var.team_members) : member.email if member.role == role]
  }
  sensitive = true
}

# setup.sh saves this as the MODEL_ENGINEERS GitHub variable. The Approve model workflow
# only runs for these GitHub users and the platform engineer. That is everyone with the
# model-eng role, plus anyone whose approves_models is true, if they have a github_username.
output "model_engineers" {
  value = [
    for member in values(var.team_members) : member.github_username
    if member.github_username != null && coalesce(member.approves_models, member.role == "model-eng")
  ]
}
