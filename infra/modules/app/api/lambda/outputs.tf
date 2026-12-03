output "functions" {
  description = "Function details used by API Gateway."
  value = {
    for name, function in aws_lambda_function.this : name => {
      function_name = function.function_name
      invoke_arn    = function.invoke_arn
      route_key     = var.functions[name].route_key
    }
  }
}

