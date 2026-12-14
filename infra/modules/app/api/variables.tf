variable "environment" {
  description = "Deployment environment, such as dev or prod."
  type        = string
}

variable "lambda_runtime" {
  description = "Python runtime used by the API Lambda functions."
  type        = string
  default     = "python3.12"
}

variable "lambda_memory_size" {
  description = "Memory allocated to each API Lambda function in MB."
  type        = number
  default     = 256
}

variable "lambda_timeout" {
  description = "Maximum execution time for each API Lambda function in seconds."
  type        = number
  default     = 30
}

variable "log_retention_days" {
  description = "CloudWatch log retention for API Gateway and Lambda logs."
  type        = number
  default     = 14
}

variable "cors_allow_origins" {
  description = "Origins permitted to call the HTTP API from a browser."
  type        = list(string)
  default     = ["*"]
}

variable "vector_bucket_name" {
  description = "S3 Vectors bucket queried by the chat Lambda."
  type        = string
}

variable "vector_index_name" {
  description = "S3 Vectors index queried by the chat Lambda."
  type        = string
}

variable "raw_bucket_name" {
  description = "S3 bucket where uploaded source PDFs are stored."
  type        = string
}

variable "raw_prefix" {
  description = "Key prefix used for uploaded source PDFs."
  type        = string
  default     = "raw/"
}

variable "chat_only" {
  description = "Create only the chat function and route, for an isolated evaluation API."
  type        = bool
  default     = false
}

variable "state_machine_arn" {
  description = "Ingestion state machine started after each document upload."
  type        = string
}

variable "appconfig_application_id" {
  type        = string
  description = "AppConfig application containing model routing."
}

variable "appconfig_environment_id" {
  type        = string
  description = "AppConfig environment containing model routing."
}

variable "appconfig_profile_id" {
  type        = string
  description = "AppConfig profile containing model routing."
}
