module "api" {
  source = "./api"

  environment        = var.environment
  vector_bucket_name = aws_s3vectors_vector_bucket.rules.vector_bucket_name
  vector_index_name  = aws_s3vectors_index.rules_chunks.index_name
  raw_bucket_name    = aws_s3_bucket.data_pipeline.bucket
  raw_prefix         = aws_s3_object.raw_prefix.key
}

output "api_endpoint" {
  description = "Base URL of the public HTTP API."
  value       = module.api.api_endpoint
}
