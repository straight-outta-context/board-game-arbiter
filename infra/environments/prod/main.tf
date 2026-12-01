# Everything in this environment comes from the shared app module.

data "aws_caller_identity" "current" {}

module "app" {
  source = "../../modules/app"

  environment = local.environment
}
