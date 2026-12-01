output "dev_deploy_role_arn" {
  description = "setup.sh saves this as AWS_ROLE_ARN in the dev environment on GitHub."
  value       = module.dev.role_arn
}

output "prod_deploy_role_arn" {
  description = "setup.sh saves this as AWS_ROLE_ARN in the prod environment on GitHub."
  value       = module.prod.role_arn
}

# full-teardown.sh reads this so it removes the GitHub settings from the right repo.
output "github_repo" {
  value = var.github_repo
}
