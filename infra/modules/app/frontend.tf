resource "aws_amplify_app" "site" {
  name     = "bga-${var.environment}"
  platform = "WEB"
}

resource "aws_amplify_branch" "site" {
  app_id      = aws_amplify_app.site.id
  branch_name = var.environment
  stage       = var.environment == "prod" ? "PRODUCTION" : "DEVELOPMENT"
}

locals {
  site_url = "https://${aws_amplify_branch.site.branch_name}.${aws_amplify_app.site.default_domain}"
}

output "amplify_app_id" {
  description = "Read by the deploy workflow to upload the built site."
  value       = aws_amplify_app.site.id
}

output "site_url" {
  description = "Address of the website."
  value       = local.site_url
}
