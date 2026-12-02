module "api" {
  source = "../api"

  environment = var.environment
}

output "api_endpoint" {
  description = "Base URL of the public HTTP API."
  value       = module.api.api_endpoint
}

