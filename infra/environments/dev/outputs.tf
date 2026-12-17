output "account_id" {
  value = data.aws_caller_identity.current.account_id
}

output "api_endpoint" {
  value = module.app.api_endpoint
}

output "data_bucket_name" {
  value = module.app.data_bucket_name
}

output "vector_bucket_name" {
  value = module.app.vector_bucket_name
}

output "vector_index_name" {
  value = module.app.vector_index_name
}

output "evaluation_vector_index_name" {
  value = module.app.evaluation_vector_index_name
}

output "evaluation_api_endpoint" {
  value = module.app.evaluation_api_endpoint
}


output "ingestion_state_machine_arn" {
  value = module.app.ingestion_state_machine_arn
}

output "amplify_app_id" {
  value = module.app.amplify_app_id
}

output "site_url" {
  value = module.app.site_url
}

output "model_routing" {
  value = module.app.model_routing
}
