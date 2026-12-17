locals {
  archive_path = "${path.root}/.terraform/${var.name}.zip"
  package_files = merge(
    {
      for filename in fileset(var.source_dir, "**") : "api/${filename}" => {
        path     = "${var.source_dir}/${filename}"
        filename = filename
      } if !strcontains(filename, "__pycache__") && !endswith(filename, ".pyc")
    },
    {
      for filename in fileset(var.model_source_dir, "arbiter/**") : "model/${filename}" => {
        path     = "${var.model_source_dir}/${filename}"
        filename = filename
      } if !strcontains(filename, "__pycache__") && !endswith(filename, ".pyc")
    },
  )
}

data "archive_file" "this" {
  type        = "zip"
  output_path = local.archive_path

  dynamic "source" {
    for_each = local.package_files
    content {
      content  = file(source.value.path)
      filename = source.value.filename
    }
  }
}

data "aws_iam_policy_document" "assume_role" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "this" {
  name               = "${var.name}-lambda"
  description        = "Execution role for the Board Game Arbiter API Lambdas"
  assume_role_policy = data.aws_iam_policy_document.assume_role.json
}

resource "aws_iam_role_policy_attachment" "logs" {
  role       = aws_iam_role.this.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"
}

data "aws_iam_policy_document" "model_access" {
  statement {
    sid       = "PublishCandidateMetrics"
    actions   = ["cloudwatch:PutMetricData"]
    resources = ["*"]
  }

  statement {
    sid = "InvokeBedrockModels"
    actions = [
      "bedrock:InvokeModel",
      "bedrock:RenderPrompt",
    ]
    resources = ["*"]
  }

  # Bedrock uses AWS Marketplace to activate third-party models on first use.
  statement {
    sid = "EnableBedrockMarketplaceModels"
    actions = [
      "aws-marketplace:Subscribe",
      "aws-marketplace:Unsubscribe",
      "aws-marketplace:ViewSubscriptions",
    ]
    resources = ["*"]
  }

  statement {
    sid = "QueryRulesIndex"
    actions = [
      "s3vectors:GetVectors",
      "s3vectors:QueryVectors",
    ]
    resources = ["*"]
  }

  statement {
    sid = "ReadRegisteredModelSettings"
    actions = [
      "sagemaker:DescribeModelPackage",
      "sagemaker:ListModelPackages",
    ]
    resources = ["*"]
  }

  statement {
    sid = "ReadModelRouting"
    actions = [
      "appconfig:StartConfigurationSession",
      "appconfig:GetLatestConfiguration",
    ]
    resources = ["*"]
  }

}

resource "aws_iam_role_policy" "model_access" {
  name   = "${var.name}-model-access"
  role   = aws_iam_role.this.id
  policy = data.aws_iam_policy_document.model_access.json
}

data "aws_iam_policy_document" "raw_upload" {
  statement {
    sid       = "UploadRawDocuments"
    actions   = ["s3:PutObject", "s3:GetObject"]
    resources = ["arn:aws:s3:::${var.raw_bucket_name}/${trim(var.raw_prefix, "/")}/*"]
  }

  statement {
    sid       = "StartIngestion"
    actions   = ["states:StartExecution"]
    resources = [var.state_machine_arn]
  }

  statement {
    sid       = "ReadIngestionStatus"
    actions   = ["states:DescribeExecution"]
    resources = ["${replace(var.state_machine_arn, ":stateMachine:", ":execution:")}:*"]
  }
}

resource "aws_iam_role_policy" "raw_upload" {
  name   = "${var.name}-raw-upload"
  role   = aws_iam_role.this.id
  policy = data.aws_iam_policy_document.raw_upload.json
}

resource "aws_cloudwatch_log_group" "this" {
  for_each          = var.functions
  name              = "/aws/lambda/${var.name}-${each.key}"
  retention_in_days = var.log_retention_days
}

resource "aws_lambda_function" "this" {
  for_each      = var.functions
  function_name = "${var.name}-${each.key}"
  description   = "Handles ${each.value.route_key}"
  role          = aws_iam_role.this.arn
  handler       = each.value.handler
  runtime       = var.runtime
  architectures = ["arm64"]

  filename         = data.archive_file.this.output_path
  source_code_hash = data.archive_file.this.output_base64sha256
  memory_size      = var.memory_size
  timeout          = var.timeout

  environment {
    variables = {
      ARBITER_VECTOR_BUCKET         = var.vector_bucket_name
      ARBITER_VECTOR_INDEX          = var.vector_index_name
      ARBITER_EXPOSE_ERRORS         = tostring(var.expose_errors)
      BGA_RAW_BUCKET                = var.raw_bucket_name
      BGA_RAW_PREFIX                = var.raw_prefix
      BGA_STATE_MACHINE_ARN         = var.state_machine_arn
      ARBITER_APPCONFIG_APPLICATION = var.appconfig_application_id
      ARBITER_APPCONFIG_ENVIRONMENT = var.appconfig_environment_id
      ARBITER_APPCONFIG_PROFILE     = var.appconfig_profile_id
      ARBITER_ENVIRONMENT           = var.environment
    }
  }

  depends_on = [
    aws_cloudwatch_log_group.this,
    aws_iam_role_policy_attachment.logs,
    aws_iam_role_policy.model_access,
    aws_iam_role_policy.raw_upload,
  ]
}

