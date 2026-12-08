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
  description = "Browser origins allowed to upload with a future presigned URL."
  type        = list(string)
  default     = ["http://localhost:3000", "http://localhost:5173"]
}

locals {
  data_bucket_name = var.data_bucket_name == null ? "board-game-arbiter-data-${var.environment}" : var.data_bucket_name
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
    allowed_origins = var.data_bucket_cors_allowed_origins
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

output "data_bucket_name" {
  description = "S3 bucket containing raw/, extracted/, and chunks/."
  value       = aws_s3_bucket.data_pipeline.bucket
}

output "raw_prefix" {
  description = "S3 key prefix where original PDF documents are stored."
  value       = aws_s3_object.raw_prefix.key
}
