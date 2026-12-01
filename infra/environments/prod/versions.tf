terraform {
  required_version = ">= 1.10"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }

  # full-teardown.sh or the workflows pass the bucket and region when they run
  # terraform init.
  backend "s3" {
    key = "environments/prod/terraform.tfstate"
  }
}

locals {
  environment = "prod"
}

provider "aws" {
  region = var.region

  # Stops every run, including tear downs, if it is signed in to the wrong account.
  allowed_account_ids = [var.expected_account_id]

  # GitHub Actions is already signed in to the prod account. When running by hand from
  # the management account, set assume_role_arn to reach the prod account.
  dynamic "assume_role" {
    for_each = var.assume_role_arn == null ? [] : [var.assume_role_arn]

    content {
      role_arn = assume_role.value
    }
  }

  default_tags {
    tags = {
      Project     = "bga"
      Environment = local.environment
      ManagedBy   = "terraform"
    }
  }
}
