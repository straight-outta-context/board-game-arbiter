# Lets GitHub Actions sign in to one AWS account with OIDC, without stored access keys.

terraform {
  required_providers {
    aws = {
      source = "hashicorp/aws"
    }
  }
}

variable "github_subject_prefix" {
  description = "How GitHub names this repo in its sign-in tokens, such as repo:my-org@123/board-game-arbiter@456."
  type        = string
}

variable "github_environment" {
  description = "The GitHub environment whose jobs may use this role, such as dev or prod."
  type        = string
}

resource "aws_iam_openid_connect_provider" "github" {
  url            = "https://token.actions.githubusercontent.com"
  client_id_list = ["sts.amazonaws.com"]
}

data "aws_iam_policy_document" "trust" {
  statement {
    actions = ["sts:AssumeRoleWithWebIdentity"]

    principals {
      type        = "Federated"
      identifiers = [aws_iam_openid_connect_provider.github.arn]
    }

    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:aud"
      values   = ["sts.amazonaws.com"]
    }

    # Only jobs from this repo that deploy to this GitHub environment can use the role.
    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:sub"
      values   = ["${var.github_subject_prefix}:environment:${var.github_environment}"]
    }
  }
}

resource "aws_iam_role" "deploy" {
  name               = "bga-github-deploy"
  description        = "Used by GitHub Actions to run Terraform and deploy code"
  assume_role_policy = data.aws_iam_policy_document.trust.json
}

# Full admin, but only inside this one account. Terraform has to create whatever
# services the team adds, so a narrower list would break deploys.
resource "aws_iam_role_policy_attachment" "deploy_admin" {
  role       = aws_iam_role.deploy.name
  policy_arn = "arn:aws:iam::aws:policy/AdministratorAccess"
}

output "role_arn" {
  value = aws_iam_role.deploy.arn
}
