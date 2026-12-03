variable "name" {
  type        = string
  description = "Name used for API Gateway resources."
}

variable "functions" {
  description = "Lambda functions exposed through API Gateway."
  type = map(object({
    function_name = string
    invoke_arn    = string
    route_key     = string
  }))
}

variable "cors_allow_origins" {
  type        = list(string)
  description = "Origins permitted to call the API from a browser."
}

variable "log_retention_days" {
  type        = number
  description = "CloudWatch log retention."
}

