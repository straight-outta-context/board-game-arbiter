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
    key = "org/terraform.tfstate"
  }
}

provider "aws" {
  region  = var.region
  profile = var.aws_profile

  default_tags {
    tags = {
      Project   = "bga"
      ManagedBy = "terraform"
    }
  }
}
