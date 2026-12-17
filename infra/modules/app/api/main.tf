locals {
  name             = "bga-${var.environment}-api"
  source_dir       = abspath("${path.module}/../../../../api/gateway/src")
  model_source_dir = abspath("${path.module}/../../../../model")

  all_functions = {
    chat               = { handler = "handlers.chat.lambda_handler", route_key = "POST /v1/chat" }
    games              = { handler = "handlers.games.lambda_handler", route_key = "GET /v1/games" }
    documents          = { handler = "handlers.documents.lambda_handler", route_key = "POST /v1/documents" }
    document_ingestion = { handler = "handlers.document_ingestion.lambda_handler", route_key = "POST /v1/documents/{document_id}/ingestion" }
    document_status    = { handler = "handlers.document_status.lambda_handler", route_key = "GET /v1/documents/{document_id}" }
  }
  functions = {
    for name, function in local.all_functions : name => function
    if !var.chat_only || name == "chat"
  }
}

module "lambda" {
  source = "./lambda"

  name                     = local.name
  environment              = var.environment
  source_dir               = local.source_dir
  model_source_dir         = local.model_source_dir
  functions                = local.functions
  runtime                  = var.lambda_runtime
  memory_size              = var.lambda_memory_size
  timeout                  = var.lambda_timeout
  log_retention_days       = var.log_retention_days
  vector_bucket_name       = var.vector_bucket_name
  vector_index_name        = var.vector_index_name
  raw_bucket_name          = var.raw_bucket_name
  raw_prefix               = var.raw_prefix
  state_machine_arn        = var.state_machine_arn
  appconfig_application_id = var.appconfig_application_id
  appconfig_environment_id = var.appconfig_environment_id
  appconfig_profile_id     = var.appconfig_profile_id
  expose_errors            = var.environment != "prod"
}

module "gateway" {
  source = "./gateway"

  name               = local.name
  functions          = module.lambda.functions
  cors_allow_origins = var.cors_allow_origins
  log_retention_days = var.log_retention_days
}
