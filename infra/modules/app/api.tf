module "api" {
  source = "./api"

  environment        = var.environment
  vector_bucket_name = aws_s3vectors_vector_bucket.rules.vector_bucket_name
  vector_index_name  = aws_s3vectors_index.rules_chunks.index_name
}

output "api_endpoint" {
  description = "Base URL of the public HTTP API."
  value       = module.api.api_endpoint
}

