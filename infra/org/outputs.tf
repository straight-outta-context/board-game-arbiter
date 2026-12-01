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
