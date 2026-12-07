output "api_id" {
  description = "ID of the API Gateway HTTP API."
  value       = module.gateway.api_id
}

output "api_endpoint" {
  description = "Base URL of the API Gateway HTTP API."
  value       = module.gateway.api_endpoint
}

output "lambda_function_names" {
  description = "Lambda function name for each endpoint."
  value       = { for name, function in module.lambda.functions : name => function.function_name }
}

