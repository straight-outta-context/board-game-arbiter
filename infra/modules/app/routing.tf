resource "aws_appconfig_application" "model" {
  name        = "bga-${var.environment}-model-routing"
  description = "Selects stable and candidate RAG registry versions at runtime."
}

resource "aws_appconfig_environment" "model" {
  application_id = aws_appconfig_application.model.id
  name           = var.environment
  description    = "${var.environment} model routing"
}

resource "aws_appconfig_configuration_profile" "model" {
  application_id = aws_appconfig_application.model.id
  name           = "model-routing"
  description    = "Stable/candidate registry versions and per-request candidate percentage."
  location_uri   = "hosted"
  type           = "AWS.Freeform"
}

resource "aws_appconfig_hosted_configuration_version" "initial" {
  application_id           = aws_appconfig_application.model.id
  configuration_profile_id = aws_appconfig_configuration_profile.model.configuration_profile_id
  content_type             = "application/json"
  content = jsonencode({
    stable_version    = null
    candidate_version = null
    candidate_percent = 0
  })
  description = "Initial routing uses the compiled stable defaults."
}

resource "aws_appconfig_deployment_strategy" "immediate" {
  name                           = "bga-${var.environment}-model-immediate"
  description                    = "Routing documents already contain the application canary percentage."
  deployment_duration_in_minutes = 0
  final_bake_time_in_minutes     = 0
  growth_factor                  = 100
  replicate_to                   = "NONE"
}

resource "aws_appconfig_deployment" "initial" {
  application_id           = aws_appconfig_application.model.id
  configuration_profile_id = aws_appconfig_configuration_profile.model.configuration_profile_id
  configuration_version    = aws_appconfig_hosted_configuration_version.initial.version_number
  deployment_strategy_id   = aws_appconfig_deployment_strategy.immediate.id
  environment_id           = aws_appconfig_environment.model.environment_id
  description              = "Initial model routing"
}

data "archive_file" "model_promotion" {
  type        = "zip"
  source_file = "${path.module}/model_promotion.py"
  output_path = "${path.root}/.terraform/bga-${var.environment}-model-promotion.zip"
}

data "aws_iam_policy_document" "promotion_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "model_promotion" {
  name               = "bga-${var.environment}-model-promotion"
  assume_role_policy = data.aws_iam_policy_document.promotion_assume.json
}

resource "aws_iam_role_policy_attachment" "model_promotion_logs" {
  role       = aws_iam_role.model_promotion.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"
}

data "aws_iam_policy_document" "model_promotion" {
  statement {
    actions = [
      "sagemaker:DescribeModelPackage",
      "appconfig:CreateHostedConfigurationVersion",
      "appconfig:StartDeployment",
      "appconfig:StartConfigurationSession",
      "appconfig:GetLatestConfiguration",
      "cloudwatch:PutMetricAlarm",
      "cloudwatch:DeleteAlarms",
      "cloudwatch:DescribeAlarms",
    ]
    resources = ["*"]
  }
}

resource "aws_iam_role_policy" "model_promotion" {
  name   = "bga-${var.environment}-model-promotion"
  role   = aws_iam_role.model_promotion.id
  policy = data.aws_iam_policy_document.model_promotion.json
}

resource "aws_lambda_function" "model_promotion" {
  function_name    = "bga-${var.environment}-model-promotion"
  description      = "Introduces an approved registry version as an AppConfig canary."
  role             = aws_iam_role.model_promotion.arn
  runtime          = "python3.12"
  architectures    = ["arm64"]
  handler          = "model_promotion.handler"
  filename         = data.archive_file.model_promotion.output_path
  source_code_hash = data.archive_file.model_promotion.output_base64sha256
  timeout          = 30

  environment {
    variables = {
      APPLICATION_ID  = aws_appconfig_application.model.id
      ENVIRONMENT_ID  = aws_appconfig_environment.model.environment_id
      PROFILE_ID      = aws_appconfig_configuration_profile.model.configuration_profile_id
      STRATEGY_ID     = aws_appconfig_deployment_strategy.immediate.id
      MODEL_GROUP     = aws_sagemaker_model_package_group.rag.model_package_group_name
      CANARY_PERCENT  = "10"
      BGA_ENVIRONMENT = var.environment
    }
  }

  depends_on = [
    aws_iam_role_policy_attachment.model_promotion_logs,
    aws_iam_role_policy.model_promotion,
    aws_appconfig_deployment.initial,
  ]
}

resource "aws_cloudwatch_event_rule" "approved_model" {
  name        = "bga-${var.environment}-approved-model"
  description = "Introduces approved bga-rag versions as canaries."
  event_pattern = jsonencode({
    source      = ["aws.sagemaker"]
    detail-type = ["SageMaker Model Package State Change"]
    detail = {
      ModelPackageGroupName = [aws_sagemaker_model_package_group.rag.model_package_group_name]
      ModelApprovalStatus   = ["Approved"]
    }
  })
}

data "aws_iam_policy_document" "canary_workflow_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["states.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "canary_workflow" {
  name               = "bga-${var.environment}-model-canary-workflow"
  assume_role_policy = data.aws_iam_policy_document.canary_workflow_assume.json
}

data "aws_iam_policy_document" "canary_workflow" {
  statement {
    actions   = ["lambda:InvokeFunction"]
    resources = [aws_lambda_function.model_promotion.arn]
  }
}

resource "aws_iam_role_policy" "canary_workflow" {
  name   = "bga-${var.environment}-model-canary-workflow"
  role   = aws_iam_role.canary_workflow.id
  policy = data.aws_iam_policy_document.canary_workflow.json
}

resource "aws_sfn_state_machine" "model_canary" {
  name     = "bga-${var.environment}-model-canary"
  role_arn = aws_iam_role.canary_workflow.arn
  definition = jsonencode({
    Comment = "Introduce an approved model at 10%, wait two hours, then promote if no alarm rolled it back."
    StartAt = "IntroduceCandidate"
    States = {
      IntroduceCandidate = {
        Type     = "Task"
        Resource = "arn:aws:states:::lambda:invoke"
        Parameters = {
          FunctionName = aws_lambda_function.model_promotion.arn
          Payload = {
            action    = "introduce"
            "event.$" = "$"
          }
        }
        ResultPath = "$.introduction"
        Next       = "WaitTwoHours"
      }
      WaitTwoHours = {
        Type    = "Wait"
        Seconds = 7200
        Next    = "CompleteCanary"
      }
      CompleteCanary = {
        Type     = "Task"
        Resource = "arn:aws:states:::lambda:invoke"
        Parameters = {
          FunctionName = aws_lambda_function.model_promotion.arn
          Payload = {
            action      = "complete"
            "version.$" = "$.introduction.Payload.candidate_version"
          }
        }
        End = true
      }
    }
  })
}

data "aws_iam_policy_document" "approved_model_event_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["events.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "approved_model_event" {
  name               = "bga-${var.environment}-approved-model-event"
  assume_role_policy = data.aws_iam_policy_document.approved_model_event_assume.json
}

data "aws_iam_policy_document" "approved_model_event" {
  statement {
    actions   = ["states:StartExecution"]
    resources = [aws_sfn_state_machine.model_canary.arn]
  }
}

resource "aws_iam_role_policy" "approved_model_event" {
  name   = "bga-${var.environment}-approved-model-event"
  role   = aws_iam_role.approved_model_event.id
  policy = data.aws_iam_policy_document.approved_model_event.json
}

resource "aws_cloudwatch_event_target" "approved_model" {
  rule     = aws_cloudwatch_event_rule.approved_model.name
  arn      = aws_sfn_state_machine.model_canary.arn
  role_arn = aws_iam_role.approved_model_event.arn
}

resource "aws_cloudwatch_event_rule" "failed_canary" {
  name        = "bga-${var.environment}-failed-model-canary"
  description = "Rolls back a candidate as soon as one of its failure alarms enters ALARM."
  event_pattern = jsonencode({
    source      = ["aws.cloudwatch"]
    detail-type = ["CloudWatch Alarm State Change"]
    detail = {
      alarmName = [{ prefix = "bga-${var.environment}-candidate-" }]
      state = {
        value = ["ALARM"]
      }
    }
  })
}

resource "aws_cloudwatch_event_target" "failed_canary" {
  rule  = aws_cloudwatch_event_rule.failed_canary.name
  arn   = aws_lambda_function.model_promotion.arn
  input = jsonencode({ action = "rollback" })
}

resource "aws_lambda_permission" "failed_canary" {
  statement_id  = "AllowEventBridgeCanaryRollback"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.model_promotion.function_name
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.failed_canary.arn
}

output "model_routing" {
  description = "Identifiers used by model lifecycle automation."
  value = {
    application_id = aws_appconfig_application.model.id
    environment_id = aws_appconfig_environment.model.environment_id
    profile_id     = aws_appconfig_configuration_profile.model.configuration_profile_id
    strategy_id    = aws_appconfig_deployment_strategy.immediate.id
  }
}
