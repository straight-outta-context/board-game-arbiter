variable "name" {
  type        = string
  description = "Name prefix for Lambda resources."
}

variable "environment" {
  type        = string
  description = "Deployment environment used as the candidate metric dimension."
}

variable "source_dir" {
  type        = string
  description = "Directory containing the Python Lambda package."
}

variable "model_source_dir" {
  type        = string
  description = "Directory containing the arbiter model package."
}

variable "functions" {
  description = "Lambda handlers and API Gateway route keys."
  type = map(object({
    handler   = string
    route_key = string
  }))
}

variable "runtime" {
  type        = string
  description = "Python Lambda runtime."
}

variable "memory_size" {
  type        = number
  description = "Memory allocated to each function in MB."
}

variable "timeout" {
  type        = number
  description = "Function timeout in seconds."
}

variable "log_retention_days" {
  type        = number
  description = "CloudWatch log retention."
}

variable "vector_bucket_name" {
  description = "S3 Vectors bucket queried by the arbiter."
  type        = string
}

variable "vector_index_name" {
  description = "S3 Vectors index queried by the arbiter."
  type        = string
}

variable "expose_errors" {
  description = "Whether API responses may include internal exception details."
  type        = bool
  default     = false
}

variable "raw_bucket_name" {
  description = "S3 bucket where uploaded source PDFs are stored."
  type        = string
}

variable "raw_prefix" {
  description = "Key prefix used for uploaded source PDFs."
  type        = string
}

variable "state_machine_arn" {
  description = "Ingestion state machine started after each document upload."
  type        = string
}

variable "appconfig_application_id" { type = string }
variable "appconfig_environment_id" { type = string }
variable "appconfig_profile_id" { type = string }
