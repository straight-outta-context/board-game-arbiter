terraform {
  required_version = ">= 1.10"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }

  # setup.sh passes the bucket and region when it runs terraform init.
  backend "s3" {
    key = "access/terraform.tfstate"
  }
}

locals {
  tags = {
    Project   = "bga"
    ManagedBy = "terraform"
  }
}

# The management account.
provider "aws" {
  region  = var.region
  profile = var.aws_profile

  default_tags {
    tags = local.tags
  }
}

# The dev and prod accounts, reached from the management account through the role
# AWS Organizations creates in every new account.
provider "aws" {
  alias   = "dev"
  region  = var.region
  profile = var.aws_profile

  assume_role {
    role_arn = "arn:aws:iam::${local.account_ids["bga-dev"]}:role/OrganizationAccountAccessRole"
  }

  default_tags {
    tags = merge(local.tags, { Environment = "dev" })
  }
}

provider "aws" {
  alias   = "prod"
  region  = var.region
  profile = var.aws_profile

  assume_role {
    role_arn = "arn:aws:iam::${local.account_ids["bga-prod"]}:role/OrganizationAccountAccessRole"
  }

  default_tags {
    tags = merge(local.tags, { Environment = "prod" })
  }
}
