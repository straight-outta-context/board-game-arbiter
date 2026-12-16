# Data pipeline: the bucket that holds uploaded rulebooks and what is made from them,
# the processor and indexer Lambdas, the FIFO indexing queue, and the state machine.
#
#   Presigned browser PUT -> raw/<id>.<ext> -> POST ingestion -> StartExecution
#     1. ProcessDocument: raw/<id>.<ext> -> extracted/<id>.jsonl + chunks/<id>.jsonl
#     2. IndexChunks:     sends a FIFO queue job and waits for the worker callback
#     3. Indexer Lambda:  chunks/<id>.jsonl -> embeddings in the S3 Vectors index
#
# Both Lambdas share one ZIP built by data_pipeline/build_lambda.py. Run that script
# before terraform plan or apply; the deploy workflow does it for you.

variable "data_bucket_name" {
  description = "Optional globally unique S3 bucket name. Defaults to a readable name containing the environment."
  type        = string
  default     = null

  validation {
    condition     = var.data_bucket_name == null || can(regex("^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$", var.data_bucket_name))
    error_message = "data_bucket_name must be a valid lowercase S3 bucket name."
  }
}

variable "data_bucket_cors_allowed_origins" {
  description = "Browser origins allowed to upload with a presigned URL."
  type        = list(string)
  default     = ["http://localhost:3000", "http://localhost:5173"]
}

locals {
  data_bucket_name = var.data_bucket_name == null ? "board-game-arbiter-data-${var.environment}" : var.data_bucket_name
}

locals {
  indexing_queue_name = "bga-${var.environment}-ingestion-indexing.fifo"
  indexing_dlq_name   = "bga-${var.environment}-ingestion-indexing-dlq.fifo"
}

resource "aws_s3_bucket" "data_pipeline" {
  bucket        = local.data_bucket_name
  force_destroy = true
}

resource "aws_s3_bucket_ownership_controls" "data_pipeline" {
  bucket = aws_s3_bucket.data_pipeline.id

  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

resource "aws_s3_bucket_public_access_block" "data_pipeline" {
  bucket                  = aws_s3_bucket.data_pipeline.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "data_pipeline" {
  bucket = aws_s3_bucket.data_pipeline.id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_versioning" "data_pipeline" {
  bucket = aws_s3_bucket.data_pipeline.id

  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_cors_configuration" "data_pipeline" {
  bucket = aws_s3_bucket.data_pipeline.id

  cors_rule {
    allowed_headers = ["*"]
    allowed_methods = ["PUT", "HEAD"]
    allowed_origins = distinct(concat(var.data_bucket_cors_allowed_origins, [local.site_url]))
    expose_headers  = ["ETag"]
    max_age_seconds = 3000
  }
}

# S3 folders are key prefixes. This marker makes raw/ visible before the first
# document is uploaded; uploaded PDFs are stored below this prefix.
resource "aws_s3_object" "raw_prefix" {
  bucket  = aws_s3_bucket.data_pipeline.id
  key     = "raw/"
  content = ""

  depends_on = [aws_s3_bucket_ownership_controls.data_pipeline]
}

# A single FIFO message group serializes indexing without reserving account concurrency.
resource "aws_sqs_queue" "indexing_dlq" {
  name                      = local.indexing_dlq_name
  fifo_queue                = true
  message_retention_seconds = 1209600
  sqs_managed_sse_enabled   = true
}

resource "aws_sqs_queue" "indexing" {
  name                        = local.indexing_queue_name
  fifo_queue                  = true
  content_based_deduplication = true
  message_retention_seconds   = 86400
  visibility_timeout_seconds  = 1800
  sqs_managed_sse_enabled     = true
  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.indexing_dlq.arn
    maxReceiveCount     = 5
  })
}

variable "pipeline_package_path" {
  description = "ZIP built by data_pipeline/build_lambda.py. Defaults to its output path."
  type        = string
  default     = null
}

variable "pipeline_log_retention_days" {
  description = "CloudWatch log retention for the pipeline Lambdas and state machine."
  type        = number
  default     = 14
}

data "aws_region" "current" {}

locals {
  pipeline_name         = "bga-${var.environment}-ingestion"
  pipeline_package_path = coalesce(var.pipeline_package_path, abspath("${path.module}/../../../data_pipeline/build/lambda_package.zip"))
  extracted_prefix      = "extracted/"
  chunks_prefix         = "chunks/"
  titan_embed_model_arn = "arn:aws:bedrock:${data.aws_region.current.region}::foundation-model/amazon.titan-embed-text-v2:0"

  pipeline_functions = {
    processor = {
      handler     = "lambda_handlers.processor_handler.lambda_handler"
      description = "Extracts and chunks one uploaded rules PDF"
      memory_size = 1024
    }
    indexer = {
      handler     = "lambda_handlers.indexer_handler.lambda_handler"
      description = "Embeds one document's chunks into the rules vector index"
      memory_size = 512
    }
  }

  # Lambda errors that usually clear on their own and are worth retrying.
  lambda_transient_errors = [
    "Lambda.ServiceException",
    "Lambda.AWSLambdaException",
    "Lambda.SdkClientException",
    "Lambda.TooManyRequestsException",
  ]
}

# ---------------------------------------------------------------------------
# Lambdas
# ---------------------------------------------------------------------------

data "aws_iam_policy_document" "pipeline_lambda_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "pipeline_lambda" {
  for_each           = local.pipeline_functions
  name               = "${local.pipeline_name}-${each.key}"
  description        = "Execution role for the ${each.key} pipeline Lambda"
  assume_role_policy = data.aws_iam_policy_document.pipeline_lambda_assume.json
}

resource "aws_iam_role_policy_attachment" "pipeline_lambda_logs" {
  for_each   = local.pipeline_functions
  role       = aws_iam_role.pipeline_lambda[each.key].name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"
}

data "aws_iam_policy_document" "processor_access" {
  statement {
    sid       = "ReadRawDocuments"
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.data_pipeline.arn}/${aws_s3_object.raw_prefix.key}*"]
  }

  statement {
    sid     = "WriteArtifacts"
    actions = ["s3:PutObject"]
    resources = [
      "${aws_s3_bucket.data_pipeline.arn}/${local.extracted_prefix}*",
      "${aws_s3_bucket.data_pipeline.arn}/${local.chunks_prefix}*",
    ]
  }
}

data "aws_iam_policy_document" "indexer_access" {
  statement {
    sid = "ConsumeIndexingQueue"
    actions = [
      "sqs:ReceiveMessage",
      "sqs:DeleteMessage",
      "sqs:ChangeMessageVisibility",
      "sqs:GetQueueAttributes",
    ]
    resources = [aws_sqs_queue.indexing.arn]
  }

  statement {
    sid       = "ListChunks"
    actions   = ["s3:ListBucket"]
    resources = [aws_s3_bucket.data_pipeline.arn]
    condition {
      test     = "StringLike"
      variable = "s3:prefix"
      values   = ["${local.chunks_prefix}*"]
    }
  }

  statement {
    sid       = "ReadChunks"
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.data_pipeline.arn}/${local.chunks_prefix}*"]
  }

  statement {
    sid       = "EmbedWithTitan"
    actions   = ["bedrock:InvokeModel"]
    resources = [local.titan_embed_model_arn]
  }

  statement {
    sid       = "WriteVectors"
    actions   = ["s3vectors:PutVectors"]
    resources = [aws_s3vectors_index.rules_chunks.index_arn]
  }

  statement {
    sid       = "CompleteIndexingWorkflow"
    actions   = ["states:SendTaskSuccess", "states:SendTaskFailure"]
    resources = ["*"]
  }
}

resource "aws_iam_role_policy" "processor_access" {
  name   = "${local.pipeline_name}-processor-access"
  role   = aws_iam_role.pipeline_lambda["processor"].id
  policy = data.aws_iam_policy_document.processor_access.json
}

resource "aws_iam_role_policy" "indexer_access" {
  name   = "${local.pipeline_name}-indexer-access"
  role   = aws_iam_role.pipeline_lambda["indexer"].id
  policy = data.aws_iam_policy_document.indexer_access.json
}

resource "aws_cloudwatch_log_group" "pipeline_lambda" {
  for_each          = local.pipeline_functions
  name              = "/aws/lambda/${local.pipeline_name}-${each.key}"
  retention_in_days = var.pipeline_log_retention_days
}

resource "aws_lambda_function" "pipeline" {
  for_each      = local.pipeline_functions
  function_name = "${local.pipeline_name}-${each.key}"
  description   = each.value.description
  role          = aws_iam_role.pipeline_lambda[each.key].arn
  handler       = each.value.handler
  runtime       = "python3.12"
  architectures = ["arm64"]

  # fileexists keeps terraform destroy working when the ZIP has not been built.
  filename         = local.pipeline_package_path
  source_code_hash = fileexists(local.pipeline_package_path) ? filebase64sha256(local.pipeline_package_path) : null
  memory_size      = each.value.memory_size
  timeout          = 300

  environment {
    variables = {
      BGA_BUCKET            = aws_s3_bucket.data_pipeline.bucket
      BGA_RAW_PREFIX        = aws_s3_object.raw_prefix.key
      BGA_EXTRACTED_PREFIX  = local.extracted_prefix
      BGA_CHUNKS_PREFIX     = local.chunks_prefix
      BGA_CHUNK_SIZE        = "1800"
      BGA_CHUNK_OVERLAP     = "200"
      ARBITER_VECTOR_BUCKET = aws_s3vectors_vector_bucket.rules.vector_bucket_name
      ARBITER_VECTOR_INDEX  = aws_s3vectors_index.rules_chunks.index_name
    }
  }

  depends_on = [
    aws_cloudwatch_log_group.pipeline_lambda,
    aws_iam_role_policy_attachment.pipeline_lambda_logs,
    aws_iam_role_policy.processor_access,
    aws_iam_role_policy.indexer_access,
  ]

  lifecycle {
    precondition {
      condition     = fileexists(local.pipeline_package_path)
      error_message = "Pipeline Lambda ZIP not found at ${local.pipeline_package_path}. Run: python data_pipeline/build_lambda.py"
    }
  }
}

resource "aws_lambda_event_source_mapping" "indexing_queue" {
  event_source_arn = aws_sqs_queue.indexing.arn
  function_name    = aws_lambda_function.pipeline["indexer"].arn
  batch_size       = 1
  enabled          = true
  depends_on       = [aws_iam_role_policy.indexer_access]
}

# BGG metadata sync. Terraform creates the token secret empty, and someone puts the
# approved token in it by hand, so the token never reaches Terraform state or GitHub.
# Until then, the monthly run finds no token and exits without doing anything.
resource "aws_secretsmanager_secret" "bgg_api_token" {
  name                    = "bga-${var.environment}-bgg-api-token"
  description             = "Approved BoardGameGeek XML API token for the monthly metadata sync"
  recovery_window_in_days = 0
}

resource "aws_iam_role" "bgg_sync" {
  name               = "${local.pipeline_name}-bgg-sync"
  assume_role_policy = data.aws_iam_policy_document.pipeline_lambda_assume.json
}

resource "aws_iam_role_policy_attachment" "bgg_sync_logs" {
  role       = aws_iam_role.bgg_sync.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"
}

data "aws_iam_policy_document" "bgg_sync_access" {
  statement {
    actions   = ["secretsmanager:GetSecretValue"]
    resources = [aws_secretsmanager_secret.bgg_api_token.arn]
  }
  statement {
    sid       = "CheckBggSyncStatePrefix"
    actions   = ["s3:ListBucket"]
    resources = [aws_s3_bucket.data_pipeline.arn]
    condition {
      test     = "StringLike"
      variable = "s3:prefix"
      values   = ["bgg-state/*"]
    }
  }
  statement {
    actions   = ["s3:GetObject", "s3:PutObject"]
    resources = ["${aws_s3_bucket.data_pipeline.arn}/raw/*", "${aws_s3_bucket.data_pipeline.arn}/bgg-state/*"]
  }
  statement {
    actions   = ["states:StartExecution"]
    resources = [aws_sfn_state_machine.ingestion.arn]
  }
  statement {
    actions   = ["states:DescribeExecution"]
    resources = ["${replace(aws_sfn_state_machine.ingestion.arn, ":stateMachine:", ":execution:")}:*"]
  }
}

resource "aws_iam_role_policy" "bgg_sync_access" {
  name   = "${local.pipeline_name}-bgg-sync-access"
  role   = aws_iam_role.bgg_sync.id
  policy = data.aws_iam_policy_document.bgg_sync_access.json
}

resource "aws_lambda_function" "bgg_sync" {
  function_name    = "${local.pipeline_name}-bgg-sync"
  description      = "Fetches changed BoardGameGeek game metadata monthly"
  role             = aws_iam_role.bgg_sync.arn
  handler          = "lambda_handlers.bgg_sync_handler.lambda_handler"
  runtime          = "python3.12"
  architectures    = ["arm64"]
  filename         = local.pipeline_package_path
  source_code_hash = fileexists(local.pipeline_package_path) ? filebase64sha256(local.pipeline_package_path) : null
  timeout          = 300
  memory_size      = 256

  environment {
    variables = {
      BGA_BUCKET                      = aws_s3_bucket.data_pipeline.bucket
      BGA_INGESTION_STATE_MACHINE_ARN = aws_sfn_state_machine.ingestion.arn
      BGA_BGG_TOKEN_SECRET_ARN        = aws_secretsmanager_secret.bgg_api_token.arn
    }
  }

  depends_on = [aws_iam_role_policy_attachment.bgg_sync_logs, aws_iam_role_policy.bgg_sync_access]
}

resource "aws_cloudwatch_event_rule" "bgg_sync_monthly" {
  name                = "${local.pipeline_name}-bgg-sync-monthly"
  description         = "Refresh selected BGG game metadata on the first day of each month"
  schedule_expression = "cron(0 8 1 * ? *)"
}

resource "aws_cloudwatch_event_target" "bgg_sync_monthly" {
  rule      = aws_cloudwatch_event_rule.bgg_sync_monthly.name
  target_id = "bgg-metadata-sync"
  arn       = aws_lambda_function.bgg_sync.arn
}

resource "aws_lambda_permission" "bgg_sync_eventbridge" {
  statement_id  = "AllowEventBridgeBggSync"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.bgg_sync.function_name
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.bgg_sync_monthly.arn
}

# The sync used to exist only when an ARN was set. These keep dev's existing resources.
moved {
  from = aws_iam_role.bgg_sync[0]
  to   = aws_iam_role.bgg_sync
}
moved {
  from = aws_iam_role_policy_attachment.bgg_sync_logs[0]
  to   = aws_iam_role_policy_attachment.bgg_sync_logs
}
moved {
  from = aws_iam_role_policy.bgg_sync_access[0]
  to   = aws_iam_role_policy.bgg_sync_access
}
moved {
  from = aws_lambda_function.bgg_sync[0]
  to   = aws_lambda_function.bgg_sync
}
moved {
  from = aws_cloudwatch_event_rule.bgg_sync_monthly[0]
  to   = aws_cloudwatch_event_rule.bgg_sync_monthly
}
moved {
  from = aws_cloudwatch_event_target.bgg_sync_monthly[0]
  to   = aws_cloudwatch_event_target.bgg_sync_monthly
}
moved {
  from = aws_lambda_permission.bgg_sync_eventbridge[0]
  to   = aws_lambda_permission.bgg_sync_eventbridge
}

# ---------------------------------------------------------------------------
# State machine
# ---------------------------------------------------------------------------

data "aws_iam_policy_document" "state_machine_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["states.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "state_machine" {
  name               = "${local.pipeline_name}-state-machine"
  description        = "Lets the ingestion state machine run the pipeline Lambdas"
  assume_role_policy = data.aws_iam_policy_document.state_machine_assume.json
}

data "aws_iam_policy_document" "state_machine_access" {
  statement {
    sid     = "InvokePipelineLambdas"
    actions = ["lambda:InvokeFunction"]
    resources = [
      aws_lambda_function.pipeline["processor"].arn,
      "${aws_lambda_function.pipeline["processor"].arn}:*",
    ]
  }

  statement {
    sid       = "QueueIndexingJobs"
    actions   = ["sqs:SendMessage"]
    resources = [aws_sqs_queue.indexing.arn]
  }

  # Step Functions needs these account-wide to deliver its logs to CloudWatch.
  statement {
    sid = "DeliverLogs"
    actions = [
      "logs:CreateLogDelivery",
      "logs:GetLogDelivery",
      "logs:UpdateLogDelivery",
      "logs:DeleteLogDelivery",
      "logs:ListLogDeliveries",
      "logs:PutResourcePolicy",
      "logs:DescribeResourcePolicies",
      "logs:DescribeLogGroups",
    ]
    resources = ["*"]
  }
}

resource "aws_iam_role_policy" "state_machine_access" {
  name   = "${local.pipeline_name}-state-machine-access"
  role   = aws_iam_role.state_machine.id
  policy = data.aws_iam_policy_document.state_machine_access.json
}

resource "aws_cloudwatch_log_group" "state_machine" {
  name              = "/aws/vendedlogs/states/${local.pipeline_name}"
  retention_in_days = var.pipeline_log_retention_days
}

resource "aws_sfn_state_machine" "ingestion" {
  name     = local.pipeline_name
  type     = "STANDARD"
  role_arn = aws_iam_role.state_machine.arn

  # Input, sent by POST /v1/documents:
  #   {"document_id": "...", "raw_bucket": "...", "raw_key": "raw/<id>.pdf", "metadata": {...}}
  definition = jsonencode({
    Comment        = "Process an uploaded rules PDF into chunks, then index the chunks."
    StartAt        = "ProcessDocument"
    TimeoutSeconds = 86400
    States = {
      ProcessDocument = {
        Type     = "Task"
        Resource = "arn:aws:states:::lambda:invoke"
        Parameters = {
          FunctionName = aws_lambda_function.pipeline["processor"].arn
          "Payload.$"  = "$"
        }
        # Returns {document_id, status, extracted_block_count, chunk_count, bucket, extracted_key, chunks_key}
        OutputPath = "$.Payload"
        Retry = [{
          ErrorEquals     = local.lambda_transient_errors
          IntervalSeconds = 2
          MaxAttempts     = 3
          BackoffRate     = 2
        }]
        Catch = [{
          ErrorEquals = ["States.ALL"]
          ResultPath  = "$.error"
          Next        = "IngestionFailed"
        }]
        Next = "IndexChunks"
      }

      IndexChunks = {
        Type     = "Task"
        Resource = "arn:aws:states:::sqs:sendMessage.waitForTaskToken"
        Parameters = {
          QueueUrl       = aws_sqs_queue.indexing.url
          MessageGroupId = "indexing"
          MessageBody = {
            "document_id.$" = "$.document_id"
            "bucket.$"      = "$.bucket"
            "chunks_key.$"  = "$.chunks_key"
            "task_token.$"  = "$$.Task.Token"
          }
        }
        # The FIFO worker calls SendTaskSuccess or SendTaskFailure after indexing.
        Catch = [{
          ErrorEquals = ["States.ALL"]
          ResultPath  = "$.error"
          Next        = "IngestionFailed"
        }]
        Next = "Succeeded"
      }

      Succeeded = {
        Type = "Succeed"
      }

      IngestionFailed = {
        Type      = "Fail"
        ErrorPath = "$.error.Error"
        CausePath = "$.error.Cause"
      }
    }
  })

  logging_configuration {
    log_destination        = "${aws_cloudwatch_log_group.state_machine.arn}:*"
    include_execution_data = true
    level                  = "ERROR"
  }

  depends_on = [aws_iam_role_policy.state_machine_access]
}

output "ingestion_state_machine_arn" {
  description = "Started by POST /v1/documents after each upload."
  value       = aws_sfn_state_machine.ingestion.arn
}

output "data_bucket_name" {
  description = "S3 bucket containing raw/, extracted/, and chunks/."
  value       = aws_s3_bucket.data_pipeline.bucket
}

output "raw_prefix" {
  description = "S3 key prefix where original PDF documents are stored."
  value       = aws_s3_object.raw_prefix.key
}

output "indexing_queue_url" {
  description = "FIFO queue that serializes document indexing jobs."
  value       = aws_sqs_queue.indexing.url
}
