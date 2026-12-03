# Model service (RAG backend): the vector store that holds the embedded rule chunks.
# The code that fills and searches it is in model/arbiter/.

variable "embedding_dimensions" {
  description = "Vector size. Must match EMBED_DIMENSIONS in model/arbiter/config.py."
  type        = number
  default     = 1024
}

resource "aws_s3vectors_vector_bucket" "rules" {
  vector_bucket_name = "bga-${var.environment}-vectors"
  force_destroy      = true
}

resource "aws_s3vectors_index" "rules_chunks" {
  vector_bucket_name = aws_s3vectors_vector_bucket.rules.vector_bucket_name
  index_name         = "rules-chunks"
  data_type          = "float32"
  dimension          = var.embedding_dimensions
  distance_metric    = "cosine"

  # Stored and returned with each search hit, but never used in a filter, so
  # they do not count against the filterable metadata size limit.
  metadata_configuration {
    non_filterable_metadata_keys = ["text", "source_url", "source_title", "content_sha256"]
  }
}

output "vector_bucket_name" {
  description = "Set as ARBITER_VECTOR_BUCKET for the model code."
  value       = aws_s3vectors_vector_bucket.rules.vector_bucket_name
}

output "vector_index_name" {
  description = "Set as ARBITER_VECTOR_INDEX for the model code."
  value       = aws_s3vectors_index.rules_chunks.index_name
}
