variable "name" {
  type        = string
  description = "Name prefix for Lambda resources."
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

