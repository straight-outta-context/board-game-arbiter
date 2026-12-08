locals {
  api_allowed_origins = concat(
    [local.site_url],
    var.environment == "dev" ? ["http://localhost:5173"] : [],
  )
}

module "api" {
  source = "./api"

  environment        = var.environment
  vector_bucket_name = aws_s3vectors_vector_bucket.rules.vector_bucket_name
  vector_index_name  = aws_s3vectors_index.rules_chunks.index_name
  raw_bucket_name    = aws_s3_bucket.data_pipeline.bucket
  raw_prefix         = aws_s3_object.raw_prefix.key
  state_machine_arn  = aws_sfn_state_machine.ingestion.arn
  cors_allow_origins = local.api_allowed_origins
}

output "api_endpoint" {
  description = "Base URL of the public HTTP API."
  value       = module.api.api_endpoint
}

# A separate endpoint is safer than repointing the normal dev API at synthetic
# and adversarial fixtures. It exposes only POST /v1/chat and exists only in dev.
module "evaluation_api" {
  count  = var.environment == "dev" ? 1 : 0
  source = "./api"

  environment        = "${var.environment}-evaluation"
  vector_bucket_name = aws_s3vectors_vector_bucket.rules.vector_bucket_name
  vector_index_name  = aws_s3vectors_index.evaluation_chunks[0].index_name
  raw_bucket_name    = aws_s3_bucket.data_pipeline.bucket
  raw_prefix         = aws_s3_object.raw_prefix.key
  state_machine_arn  = aws_sfn_state_machine.ingestion.arn
  chat_only          = true
  cors_allow_origins = local.api_allowed_origins
}

output "evaluation_api_endpoint" {
  description = "Chat-only dev API backed by the evaluation corpus; null outside dev."
  value       = try(module.evaluation_api[0].api_endpoint, null)
}
