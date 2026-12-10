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

# Isolated index for evaluation fixtures in each account. Keeping test chunks
# separate prevents sample or adversarial content from being retrieved by the
# live application. Prod has no public route backed by this index.
resource "aws_s3vectors_index" "evaluation_chunks" {
  vector_bucket_name = aws_s3vectors_vector_bucket.rules.vector_bucket_name
  index_name         = "rules-chunks-evaluation"
  data_type          = "float32"
  dimension          = var.embedding_dimensions
  distance_metric    = "cosine"

  metadata_configuration {
    non_filterable_metadata_keys = ["text", "source_url", "source_title", "content_sha256"]
  }
}

# The model registry: each version of the RAG's settings (answer model, prompt,
# top_k) is one model package in this group. model/arbiter/registry.py reads and
# writes it. Must match GROUP there.
resource "aws_sagemaker_model_package_group" "rag" {
  model_package_group_name        = "bga-rag"
  model_package_group_description = "Board Game Arbiter RAG settings, one package per version."
}

output "vector_bucket_name" {
  description = "Set as ARBITER_VECTOR_BUCKET for the model code."
  value       = aws_s3vectors_vector_bucket.rules.vector_bucket_name
}

output "vector_index_name" {
  description = "Set as ARBITER_VECTOR_INDEX for the model code."
  value       = aws_s3vectors_index.rules_chunks.index_name
}

output "evaluation_vector_index_name" {
  description = "Isolated evaluation fixture index; never queried by the live application."
  value       = aws_s3vectors_index.evaluation_chunks.index_name
}
