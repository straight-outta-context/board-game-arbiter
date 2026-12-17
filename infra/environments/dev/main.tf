# Everything in this environment comes from the shared app module.

data "aws_caller_identity" "current" {}

module "app" {
  source = "../../modules/app"

  environment                      = local.environment
  data_bucket_name                 = var.data_bucket_name
  bgg_api_token_secret_arn         = var.bgg_api_token_secret_arn
  data_bucket_cors_allowed_origins = var.data_bucket_cors_allowed_origins
  alert_email                      = var.alert_email
  role_alert_emails                = var.role_alert_emails
  monthly_budget_usd               = var.monthly_budget_usd
  evaluation_pass_mark             = var.evaluation_pass_mark
}
