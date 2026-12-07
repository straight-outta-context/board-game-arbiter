data "aws_organizations_organization" "this" {}

locals {
  # Closed accounts stay in the Organization for 90 days with the same name, so only
  # look at active ones.
  account_ids = {
    for account in data.aws_organizations_organization.this.accounts :
    account.name => account.id if account.state == "ACTIVE"
  }
}

module "dev" {
  source    = "../modules/github-deploy-role"
  providers = { aws = aws.dev }

  github_subject_prefix = var.github_subject_prefix
  github_environment    = "dev"
}

module "prod" {
  source    = "../modules/github-deploy-role"
  providers = { aws = aws.prod }

  github_subject_prefix = var.github_subject_prefix
  github_environment    = "prod"
}

# Lets each deploy role read and write only its own environment's state file in the
# management account's state bucket.
data "aws_iam_policy_document" "state_bucket" {
  dynamic "statement" {
    for_each = {
      dev  = module.dev.role_arn
      prod = module.prod.role_arn
    }

    content {
      sid       = "${title(statement.key)}StateFile"
      actions   = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"]
      resources = ["arn:aws:s3:::${var.state_bucket}/environments/${statement.key}/terraform.tfstate*"]

      principals {
        type        = "AWS"
        identifiers = [statement.value]
      }
    }
  }

  statement {
    sid       = "ListBucket"
    actions   = ["s3:ListBucket"]
    resources = ["arn:aws:s3:::${var.state_bucket}"]

    principals {
      type        = "AWS"
      identifiers = [module.dev.role_arn, module.prod.role_arn]
    }
  }

  statement {
    sid       = "HttpsOnly"
    effect    = "Deny"
    actions   = ["s3:*"]
    resources = ["arn:aws:s3:::${var.state_bucket}", "arn:aws:s3:::${var.state_bucket}/*"]

    principals {
      type        = "*"
      identifiers = ["*"]
    }

    condition {
      test     = "Bool"
      variable = "aws:SecureTransport"
      values   = ["false"]
    }
  }
}

resource "aws_s3_bucket_policy" "state" {
  bucket = var.state_bucket
  policy = data.aws_iam_policy_document.state_bucket.json
}
