# Alerts and the CloudWatch dashboard for this environment. The platform engineer
# owns this file. The dashboard has five sections, and every alarm here also has a
# widget in its section.
#
# Alarms email when they fire and again when they clear. Every alarm goes to the
# platform engineer, and the ones a teammate's role owns also go to that role. A quiet
# period with no traffic counts as fine, except for the health check, where silence
# means the check itself stopped working.

variable "alert_email" {
  description = "Email address that receives alarm notifications. Empty means no email."
  type        = string
  default     = ""
  sensitive   = true
}

variable "role_alert_emails" {
  description = "Teammates' emails by role (model-eng, data-eng, frontend-eng). Each gets the alarms their role owns."
  type        = map(list(string))
  default     = {}
  sensitive   = true
}

variable "monthly_budget_usd" {
  description = "Monthly AWS budget. The spend alarm fires when one day's estimated Bedrock spend passes a thirtieth of it. The deploy workflow sets it from budget_limit_usd in infra/org."
  type        = number
  default     = 100
}

variable "evaluation_pass_mark" {
  description = "Lowest evaluation pass rate, from 0 to 1, before the pass-rate alarm fires. The deploy workflow sets it and uses the same value for the evaluation itself."
  type        = number
  default     = 0.9
}

locals {
  monitoring_name = "bga-${var.environment}"

  chat_function = module.api.lambda_function_names["chat"]
  chat_log      = "/aws/lambda/${local.chat_function}"

  # Prices from the AWS Price List for Claude Haiku 4.5 in us-east-1, in dollars per
  # token: $1.10 per million input tokens and $5.50 per million output tokens.
  answer_model_id    = "us.anthropic.claude-haiku-4-5-20251001-v1:0"
  input_token_price  = 1.10 / 1000000
  output_token_price = 5.50 / 1000000
  spend_formula      = "FILL(tokens_in,0)*${local.input_token_price}+FILL(tokens_out,0)*${local.output_token_price}"

  # Each answer writes one log line with an "outcome" field. These count the lines for
  # each outcome. The pattern matches the exact text "outcome": "<value>", so a user
  # who types that text into a question is not counted.
  answer_outcomes = {
    Answered    = "answered"
    NoRuling    = "no_ruling"
    Unofficial  = "unofficial"
    UnknownGame = "unknown_game"
    Error       = "error"
  }
  answers_namespace = "BGA/Answers"
}

# Where alarm emails go. The platform engineer's topic gets every alarm. Each role
# topic gets only the alarms that role owns, set by alarm_targets below.

resource "aws_sns_topic" "alerts" {
  name = "${local.monitoring_name}-alerts"
}

resource "aws_sns_topic" "role" {
  for_each = toset(["model-eng", "data-eng"])
  name     = "${local.monitoring_name}-alerts-${each.key}"
}

locals {
  alarm_targets = {
    platform = [aws_sns_topic.alerts.arn]
    model    = [aws_sns_topic.alerts.arn, aws_sns_topic.role["model-eng"].arn]
    data     = [aws_sns_topic.alerts.arn, aws_sns_topic.role["data-eng"].arn]
  }

  # One entry per teammate email on a role topic. Indexes, not emails, name the
  # subscriptions, so the public deploy logs never show an address.
  role_subscriptions = flatten([
    for role in keys(aws_sns_topic.role) : [
      for email in lookup(var.role_alert_emails, role, []) : { role = role, email = email }
    ]
  ])
}

resource "aws_sns_topic_subscription" "role_email" {
  count     = nonsensitive(length(local.role_subscriptions))
  topic_arn = aws_sns_topic.role[local.role_subscriptions[count.index].role].arn
  protocol  = "email"
  endpoint  = local.role_subscriptions[count.index].email
}

# AWS emails a confirmation link to the address, and nothing arrives until someone
# clicks it.
resource "aws_sns_topic_subscription" "alert_email" {
  count     = nonsensitive(var.alert_email != "") ? 1 : 0
  topic_arn = aws_sns_topic.alerts.arn
  protocol  = "email"
  endpoint  = var.alert_email
}

# Answer outcomes, counted from the chat Lambda's log.

resource "aws_cloudwatch_log_metric_filter" "answer_outcome" {
  for_each = local.answer_outcomes

  name           = "${local.monitoring_name}-answers-${each.value}"
  log_group_name = local.chat_log
  pattern        = "\"\\\"outcome\\\": \\\"${each.value}\\\"\""

  metric_transformation {
    name          = each.key
    namespace     = local.answers_namespace
    value         = "1"
    default_value = "0"
  }

  # The log group belongs to the API module, so it has to exist first.
  depends_on = [module.api]
}

# A health check that loads the game list from outside AWS every 30 seconds. It spends
# no Bedrock tokens. Three checker regions is the minimum Route 53 allows.

resource "aws_route53_health_check" "api" {
  fqdn              = trimprefix(module.api.api_endpoint, "https://")
  type              = "HTTPS"
  port              = 443
  enable_sni        = true
  resource_path     = "/v1/games"
  request_interval  = 30
  failure_threshold = 2
  regions           = ["us-east-1", "us-west-1", "us-west-2"]

  tags = {
    Name = "${local.monitoring_name}-api"
  }
}

# Alarms, in the same order as the dashboard sections.

# 1. Infrastructure

resource "aws_cloudwatch_metric_alarm" "lambda_errors" {
  alarm_name          = "${local.monitoring_name}-lambda-errors"
  alarm_description   = "A Lambda function in this account failed or timed out. See Runbook in infra/README.md."
  namespace           = "AWS/Lambda"
  metric_name         = "Errors"
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 1
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = local.alarm_targets.platform
  ok_actions          = local.alarm_targets.platform
}

# 2. Pipeline

resource "aws_cloudwatch_metric_alarm" "upload_failed" {
  alarm_name          = "${local.monitoring_name}-upload-failed"
  alarm_description   = "A rulebook upload failed to process. See Runbook in infra/README.md."
  namespace           = "AWS/States"
  metric_name         = "ExecutionsFailed"
  dimensions          = { StateMachineArn = aws_sfn_state_machine.ingestion.arn }
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 1
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = local.alarm_targets.data
  ok_actions          = local.alarm_targets.data
}

# 3. Model

resource "aws_cloudwatch_metric_alarm" "no_ruling_rate" {
  alarm_name          = "${local.monitoring_name}-no-ruling-rate"
  alarm_description   = "Over half of at least 5 answers in an hour found no ruling. The index may be empty or retrieval broken. See Runbook in infra/README.md."
  evaluation_periods  = 1
  threshold           = 50
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = local.alarm_targets.model
  ok_actions          = local.alarm_targets.model

  dynamic "metric_query" {
    for_each = { answered = "Answered", no_ruling = "NoRuling", unofficial = "Unofficial" }
    content {
      id = metric_query.key
      metric {
        namespace   = local.answers_namespace
        metric_name = metric_query.value
        stat        = "Sum"
        period      = 3600
      }
    }
  }

  metric_query {
    id          = "rate"
    label       = "No-ruling rate (%)"
    return_data = true
    expression  = "IF(FILL(answered,0)+FILL(no_ruling,0)+FILL(unofficial,0) >= 5, 100*FILL(no_ruling,0)/(FILL(answered,0)+FILL(no_ruling,0)+FILL(unofficial,0)), 0)"
  }
}

resource "aws_cloudwatch_metric_alarm" "evaluation_pass_rate" {
  alarm_name          = "${local.monitoring_name}-evaluation-pass-rate"
  alarm_description   = "A model candidate's evaluation scored below the pass mark, so it was rejected. See Runbook in infra/README.md."
  namespace           = "BGA/Evaluation"
  metric_name         = "PassRate"
  dimensions          = { Environment = var.environment }
  statistic           = "Minimum"
  period              = 86400
  evaluation_periods  = 1
  threshold           = var.evaluation_pass_mark
  comparison_operator = "LessThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = local.alarm_targets.model
  ok_actions          = local.alarm_targets.model
}

# Canary alarms. The model release workflow sends 10% of requests to a newly approved
# model version for two hours. If any of these fire, an EventBridge rule in routing.tf
# rolls the candidate back at once, and the promotion Lambda checks them before
# promoting. The names must match _alarm_names() in model_promotion.py.

locals {
  candidate_dimensions = { Environment = var.environment, Role = "candidate" }

  candidate_alarms = {
    errors = {
      metric      = "ApplicationErrors", stat = "Sum", threshold = 3, periods = 1
      description = "At least three candidate application errors in five minutes."
    }
    latency = {
      metric      = "TotalLatency", stat = "p95", threshold = 25000, periods = 3
      description = "Candidate p95 latency is at least 25 seconds for fifteen minutes."
    }
    dependency-errors = {
      metric      = "DependencyErrors", stat = "Sum", threshold = 2, periods = 1
      description = "At least two candidate dependency errors in five minutes."
    }
    configuration-errors = {
      metric      = "ConfigurationErrors", stat = "Sum", threshold = 1, periods = 1
      description = "Any candidate prompt-loading or configuration error."
    }
  }
}

resource "aws_cloudwatch_metric_alarm" "candidate" {
  for_each = local.candidate_alarms

  alarm_name          = "${local.monitoring_name}-candidate-${each.key}"
  alarm_description   = "${each.value.description} The candidate is rolled back automatically. See Runbook in infra/README.md."
  namespace           = "BGA/Model"
  metric_name         = each.value.metric
  dimensions          = local.candidate_dimensions
  statistic           = each.value.stat == "Sum" ? "Sum" : null
  extended_statistic  = each.value.stat == "Sum" ? null : each.value.stat
  period              = 300
  evaluation_periods  = each.value.periods
  datapoints_to_alarm = each.value.periods
  threshold           = each.value.threshold
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = local.alarm_targets.model
  ok_actions          = local.alarm_targets.model
}

resource "aws_cloudwatch_metric_alarm" "candidate_error_rate" {
  alarm_name          = "${local.monitoring_name}-candidate-error-rate"
  alarm_description   = "Candidate application error rate is at least 5% for ten minutes. The candidate is rolled back automatically. See Runbook in infra/README.md."
  evaluation_periods  = 2
  datapoints_to_alarm = 2
  threshold           = 5
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = local.alarm_targets.model
  ok_actions          = local.alarm_targets.model

  dynamic "metric_query" {
    for_each = { errors = "ApplicationErrors", requests = "Requests" }
    content {
      id = metric_query.key
      metric {
        namespace   = "BGA/Model"
        metric_name = metric_query.value
        dimensions  = local.candidate_dimensions
        stat        = "Sum"
        period      = 300
      }
    }
  }

  metric_query {
    id          = "rate"
    label       = "Candidate error rate (%)"
    return_data = true
    expression  = "IF(requests>0,100*errors/requests,0)"
  }
}

# 4. Application

resource "aws_cloudwatch_metric_alarm" "api_5xx" {
  alarm_name          = "${local.monitoring_name}-api-5xx"
  alarm_description   = "The API returned 3 or more server errors in 5 minutes. See Runbook in infra/README.md."
  namespace           = "AWS/ApiGateway"
  metric_name         = "5xx"
  dimensions          = { ApiId = module.api.api_id }
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 3
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = local.alarm_targets.platform
  ok_actions          = local.alarm_targets.platform
}

resource "aws_cloudwatch_metric_alarm" "chat_latency" {
  alarm_name          = "${local.monitoring_name}-chat-latency"
  alarm_description   = "Chat answers took over 10 seconds at p95 for 15 minutes, with at least 5 answers in each 5 minutes. See Runbook in infra/README.md."
  evaluation_periods  = 3
  datapoints_to_alarm = 3
  threshold           = 10000
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = local.alarm_targets.platform
  ok_actions          = local.alarm_targets.platform

  metric_query {
    id = "p95"
    metric {
      namespace   = "AWS/Lambda"
      metric_name = "Duration"
      dimensions  = { FunctionName = local.chat_function }
      stat        = "p95"
      period      = 300
    }
  }

  metric_query {
    id = "requests"
    metric {
      namespace   = "AWS/Lambda"
      metric_name = "Invocations"
      dimensions  = { FunctionName = local.chat_function }
      stat        = "Sum"
      period      = 300
    }
  }

  metric_query {
    id          = "guarded"
    label       = "Chat p95 duration (ms), when there are at least 5 answers"
    return_data = true
    expression  = "IF(FILL(requests,0) >= 5, p95, 0)"
  }
}

resource "aws_cloudwatch_metric_alarm" "health_check" {
  alarm_name          = "${local.monitoring_name}-api-health-check"
  alarm_description   = "The game list did not load from outside AWS. See Runbook in infra/README.md."
  namespace           = "AWS/Route53"
  metric_name         = "HealthCheckStatus"
  dimensions          = { HealthCheckId = aws_route53_health_check.api.id }
  statistic           = "Minimum"
  period              = 60
  evaluation_periods  = 2
  threshold           = 1
  comparison_operator = "LessThanThreshold"
  treat_missing_data  = "breaching"
  alarm_actions       = local.alarm_targets.platform
  ok_actions          = local.alarm_targets.platform
}

# 5. Business

resource "aws_cloudwatch_metric_alarm" "daily_spend" {
  alarm_name          = "${local.monitoring_name}-daily-bedrock-spend"
  alarm_description   = "One day's estimated Bedrock spend on answers passed a thirtieth of the monthly budget. Evaluation runs count too. See Runbook in infra/README.md."
  evaluation_periods  = 1
  threshold           = var.monthly_budget_usd / 30
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = local.alarm_targets.platform
  ok_actions          = local.alarm_targets.platform

  dynamic "metric_query" {
    for_each = { tokens_in = "InputTokenCount", tokens_out = "OutputTokenCount" }
    content {
      id = metric_query.key
      metric {
        namespace   = "AWS/Bedrock"
        metric_name = metric_query.value
        dimensions  = { ModelId = local.answer_model_id }
        stat        = "Sum"
        period      = 86400
      }
    }
  }

  metric_query {
    id          = "spend"
    label       = "Estimated Bedrock spend per day (USD)"
    return_data = true
    expression  = local.spend_formula
  }
}

# The dashboard. Open it in the CloudWatch console under Dashboards.

locals {
  region = data.aws_region.current.region

  # How the widgets are chosen: counts show as totals for the time range picked at the
  # top of the dashboard, plus a line in 15-minute steps for the trend. Timings and
  # distances show as lines. setPeriodToTimeRange makes a widget total over the whole
  # selected range, so the numbers follow "last 3 hours", "today", or "last week".
  # Count numbers use FILL(x,0) so a quiet period shows 0 instead of "--".
  outcome_ids  = { for name in keys(local.answer_outcomes) : name => lower(name) }
  answered_sum = "FILL(answered,0)+FILL(noruling,0)+FILL(unofficial,0)"

  dashboard_widgets = [
    {
      type = "alarm", width = 24, height = 3
      properties = {
        title = "Alarms"
        alarms = concat([
          aws_cloudwatch_metric_alarm.lambda_errors.arn,
          aws_cloudwatch_metric_alarm.upload_failed.arn,
          aws_cloudwatch_metric_alarm.no_ruling_rate.arn,
          aws_cloudwatch_metric_alarm.api_5xx.arn,
          aws_cloudwatch_metric_alarm.chat_latency.arn,
          aws_cloudwatch_metric_alarm.health_check.arn,
          aws_cloudwatch_metric_alarm.daily_spend.arn,
          aws_cloudwatch_metric_alarm.evaluation_pass_rate.arn,
          aws_cloudwatch_metric_alarm.candidate_error_rate.arn,
        ], [for alarm in aws_cloudwatch_metric_alarm.candidate : alarm.arn])
      }
    },

    { type = "text", width = 24, height = 1, properties = { markdown = "## 1. Infrastructure" } },
    {
      type = "metric", width = 8, height = 6
      properties = {
        title                = "Lambda errors and timeouts per function, in the selected range"
        region               = local.region
        view                 = "bar"
        setPeriodToTimeRange = true
        metrics              = [[{ expression = "SEARCH('{AWS/Lambda,FunctionName} MetricName=\"Errors\"', 'Sum', 300)", id = "errors" }]]
      }
    },
    {
      type = "metric", width = 8, height = 6
      properties = {
        title  = "Bedrock latency for answers (ms)"
        region = local.region
        view   = "timeSeries"
        period = 300
        metrics = [
          ["AWS/Bedrock", "InvocationLatency", "ModelId", local.answer_model_id, { stat = "Average", label = "Average" }],
          ["AWS/Bedrock", "InvocationLatency", "ModelId", local.answer_model_id, { stat = "p95", label = "p95" }],
        ]
      }
    },
    {
      type = "metric", width = 8, height = 6
      properties = {
        title                = "Bedrock throttling and server errors, in the selected range"
        region               = local.region
        view                 = "singleValue"
        setPeriodToTimeRange = true
        metrics = concat(
          [
            ["AWS/Bedrock", "InvocationThrottles", "ModelId", local.answer_model_id, { stat = "Sum", id = "throttles", visible = false }],
            ["AWS/Bedrock", "InvocationServerErrors", "ModelId", local.answer_model_id, { stat = "Sum", id = "server_errors", visible = false }],
          ],
          [
            [{ expression = "FILL(throttles,0)", label = "Throttled requests", id = "throttles_shown" }],
            [{ expression = "FILL(server_errors,0)", label = "Server errors", id = "server_errors_shown" }],
          ],
        )
      }
    },

    { type = "text", width = 24, height = 1, properties = { markdown = "## 2. Pipeline" } },
    {
      type = "metric", width = 8, height = 6
      properties = {
        title                = "Rulebook uploads, in the selected range"
        region               = local.region
        view                 = "singleValue"
        setPeriodToTimeRange = true
        metrics = concat(
          [
            ["AWS/States", "ExecutionsStarted", "StateMachineArn", aws_sfn_state_machine.ingestion.arn, { stat = "Sum", id = "started", visible = false }],
            ["AWS/States", "ExecutionsSucceeded", "StateMachineArn", aws_sfn_state_machine.ingestion.arn, { stat = "Sum", id = "succeeded", visible = false }],
            ["AWS/States", "ExecutionsFailed", "StateMachineArn", aws_sfn_state_machine.ingestion.arn, { stat = "Sum", id = "failed", visible = false }],
          ],
          [
            [{ expression = "FILL(started,0)", label = "Started", id = "started_shown" }],
            [{ expression = "FILL(succeeded,0)", label = "Succeeded", id = "succeeded_shown" }],
            [{ expression = "FILL(failed,0)", label = "Failed", id = "failed_shown" }],
          ],
        )
      }
    },
    {
      type = "metric", width = 16, height = 6
      properties = {
        title  = "Rulebook uploads over time, per 15 minutes"
        region = local.region
        view   = "timeSeries"
        stat   = "Sum"
        period = 900
        metrics = [
          ["AWS/States", "ExecutionsStarted", "StateMachineArn", aws_sfn_state_machine.ingestion.arn, { label = "Started" }],
          ["AWS/States", "ExecutionsSucceeded", "StateMachineArn", aws_sfn_state_machine.ingestion.arn, { label = "Succeeded" }],
          ["AWS/States", "ExecutionsFailed", "StateMachineArn", aws_sfn_state_machine.ingestion.arn, { label = "Failed" }],
        ]
      }
    },

    { type = "text", width = 24, height = 1, properties = { markdown = "## 3. Model" } },
    {
      type = "metric", width = 8, height = 6
      properties = {
        title                = "Answers by outcome, in the selected range"
        region               = local.region
        view                 = "bar"
        setPeriodToTimeRange = true
        metrics              = [for name, id in local.outcome_ids : [local.answers_namespace, name, { stat = "Sum", label = name }]]
      }
    },
    {
      type = "metric", width = 4, height = 6
      properties = {
        title                = "No-ruling rate, in the selected range"
        region               = local.region
        view                 = "singleValue"
        setPeriodToTimeRange = true
        metrics = concat(
          [for name in ["Answered", "NoRuling", "Unofficial"] : [local.answers_namespace, name, { stat = "Sum", id = local.outcome_ids[name], visible = false }]],
          [[{ expression = "IF(${local.answered_sum} > 0, 100*FILL(noruling,0)/(${local.answered_sum}), 0)", label = "No ruling (%)", id = "rate" }]],
        )
      }
    },
    {
      type = "metric", width = 12, height = 6
      properties = {
        title   = "Answers by outcome over time, per 15 minutes"
        region  = local.region
        view    = "timeSeries"
        stacked = false
        period  = 900
        metrics = [for name, id in local.outcome_ids : [local.answers_namespace, name, { stat = "Sum", label = name }]]
      }
    },
    {
      type = "metric", width = 16, height = 6
      properties = {
        title  = "Retrieval closeness over time (distance of the closest passage, smaller is closer)"
        region = local.region
        view   = "timeSeries"
        period = 900
        metrics = [
          ["BGA/Answers", "ClosestDistance", "Environment", var.environment, { stat = "Average", label = "Average" }],
          ["BGA/Answers", "ClosestDistance", "Environment", var.environment, { stat = "p90", label = "Worst 10%" }],
        ]
      }
    },
    {
      type = "metric", width = 8, height = 6
      properties = {
        title                = "Average retrieval closeness, in the selected range"
        region               = local.region
        view                 = "singleValue"
        setPeriodToTimeRange = true
        metrics              = [["BGA/Answers", "ClosestDistance", "Environment", var.environment, { stat = "Average", label = "Closest passage distance" }]]
      }
    },
    {
      type = "metric", width = 8, height = 6
      properties = {
        title   = "Latest evaluation pass rate (0 to 1)"
        region  = local.region
        view    = "singleValue"
        period  = 3600
        metrics = [["BGA/Evaluation", "PassRate", "Environment", var.environment, { stat = "Minimum", label = "Pass rate" }]]
      }
    },
    {
      type = "metric", width = 16, height = 6
      properties = {
        title       = "Evaluation pass rate of each model candidate (0 to 1)"
        region      = local.region
        view        = "timeSeries"
        period      = 3600
        metrics     = [["BGA/Evaluation", "PassRate", "Environment", var.environment, { stat = "Minimum", label = "Pass rate" }]]
        annotations = { horizontal = [{ label = "Pass mark", value = var.evaluation_pass_mark }] }
      }
    },
    {
      type = "metric", width = 8, height = 6
      properties = {
        title                = "Canary candidate requests and errors, in the selected range"
        region               = local.region
        view                 = "singleValue"
        setPeriodToTimeRange = true
        metrics = concat(
          [
            ["BGA/Model", "Requests", "Environment", var.environment, "Role", "candidate", { stat = "Sum", id = "candidate_requests", visible = false }],
            ["BGA/Model", "ApplicationErrors", "Environment", var.environment, "Role", "candidate", { stat = "Sum", id = "candidate_errors", visible = false }],
          ],
          [
            [{ expression = "FILL(candidate_requests,0)", label = "Candidate requests", id = "candidate_requests_shown" }],
            [{ expression = "FILL(candidate_errors,0)", label = "Candidate errors", id = "candidate_errors_shown" }],
          ],
        )
      }
    },
    {
      type = "metric", width = 16, height = 6
      properties = {
        title   = "Canary candidate p95 latency (ms), empty when no canary runs"
        region  = local.region
        view    = "timeSeries"
        period  = 300
        metrics = [["BGA/Model", "TotalLatency", "Environment", var.environment, "Role", "candidate", { stat = "p95", label = "Candidate p95" }]]
      }
    },

    { type = "text", width = 24, height = 1, properties = { markdown = "## 4. Application\nSlow first answers after a quiet period are usually Lambda cold starts." } },
    {
      type = "metric", width = 8, height = 6
      properties = {
        title                = "API requests and errors, in the selected range"
        region               = local.region
        view                 = "singleValue"
        setPeriodToTimeRange = true
        metrics = concat(
          [
            ["AWS/ApiGateway", "Count", "ApiId", module.api.api_id, { stat = "Sum", id = "requests", visible = false }],
            ["AWS/ApiGateway", "4xx", "ApiId", module.api.api_id, { stat = "Sum", id = "errors_4xx", visible = false }],
            ["AWS/ApiGateway", "5xx", "ApiId", module.api.api_id, { stat = "Sum", id = "errors_5xx", visible = false }],
          ],
          [
            [{ expression = "FILL(requests,0)", label = "Requests", id = "requests_shown" }],
            [{ expression = "FILL(errors_4xx,0)", label = "4xx", id = "errors_4xx_shown" }],
            [{ expression = "FILL(errors_5xx,0)", label = "5xx", id = "errors_5xx_shown" }],
          ],
        )
      }
    },
    {
      type = "metric", width = 16, height = 6
      properties = {
        title  = "API requests and errors over time, per 5 minutes"
        region = local.region
        view   = "timeSeries"
        stat   = "Sum"
        period = 300
        metrics = [
          ["AWS/ApiGateway", "Count", "ApiId", module.api.api_id, { label = "Requests" }],
          ["AWS/ApiGateway", "4xx", "ApiId", module.api.api_id, { label = "4xx" }],
          ["AWS/ApiGateway", "5xx", "ApiId", module.api.api_id, { label = "5xx" }],
        ]
      }
    },
    {
      type = "metric", width = 12, height = 6
      properties = {
        title  = "Latency (ms)"
        region = local.region
        view   = "timeSeries"
        period = 300
        metrics = [
          ["AWS/ApiGateway", "Latency", "ApiId", module.api.api_id, { stat = "p50", label = "API p50" }],
          ["AWS/ApiGateway", "Latency", "ApiId", module.api.api_id, { stat = "p95", label = "API p95" }],
          ["AWS/Lambda", "Duration", "FunctionName", local.chat_function, { stat = "p95", label = "Chat p95" }],
        ]
      }
    },
    {
      type = "metric", width = 12, height = 6
      properties = {
        title   = "Answer time split into search and model (ms)"
        region  = local.region
        view    = "timeSeries"
        stacked = true
        period  = 300
        metrics = [
          ["BGA/Answers", "SearchLatency", "Environment", var.environment, { stat = "Average", label = "Search" }],
          ["BGA/Answers", "ModelLatency", "Environment", var.environment, { stat = "Average", label = "Model" }],
        ]
      }
    },
    {
      type = "metric", width = 8, height = 6
      properties = {
        title   = "Health check right now (1 means healthy)"
        region  = "us-east-1"
        view    = "singleValue"
        period  = 60
        metrics = [["AWS/Route53", "HealthCheckStatus", "HealthCheckId", aws_route53_health_check.api.id, { stat = "Minimum", label = "Healthy" }]]
      }
    },
    {
      type = "metric", width = 16, height = 6
      properties = {
        title   = "Health check from outside AWS over time (1 means healthy)"
        region  = "us-east-1"
        view    = "timeSeries"
        period  = 60
        metrics = [["AWS/Route53", "HealthCheckStatus", "HealthCheckId", aws_route53_health_check.api.id, { stat = "Minimum", label = "Healthy" }]]
      }
    },

    { type = "text", width = 24, height = 1, properties = { markdown = "## 5. Business\nSpend is an estimate from token counts and includes evaluation runs." } },
    {
      type = "metric", width = 6, height = 6
      properties = {
        title                = "Questions answered, in the selected range"
        region               = local.region
        view                 = "singleValue"
        setPeriodToTimeRange = true
        metrics = concat(
          [for name in ["Answered", "NoRuling", "Unofficial"] : [local.answers_namespace, name, { stat = "Sum", id = local.outcome_ids[name], visible = false }]],
          [[{ expression = local.answered_sum, label = "Questions", id = "questions" }]],
        )
      }
    },
    {
      type = "metric", width = 6, height = 6
      properties = {
        title                = "Estimated Bedrock spend, in the selected range (USD)"
        region               = local.region
        view                 = "singleValue"
        setPeriodToTimeRange = true
        metrics = concat(
          [for id, name in { tokens_in = "InputTokenCount", tokens_out = "OutputTokenCount" } : ["AWS/Bedrock", name, "ModelId", local.answer_model_id, { stat = "Sum", id = id, visible = false }]],
          [for name in ["Answered", "NoRuling", "Unofficial"] : [local.answers_namespace, name, { stat = "Sum", id = local.outcome_ids[name], visible = false }]],
          [
            [{ expression = local.spend_formula, label = "Spend", id = "spend" }],
            [{ expression = "IF(${local.answered_sum} > 0, spend/(${local.answered_sum}), 0)", label = "Per answer", id = "per_answer" }],
          ],
        )
      }
    },
    {
      type = "metric", width = 6, height = 6
      properties = {
        title                = "Average tokens per answer, in the selected range"
        region               = local.region
        view                 = "singleValue"
        setPeriodToTimeRange = true
        metrics = [
          ["BGA/Answers", "InputTokens", "Environment", var.environment, { stat = "Average", label = "Input" }],
          ["BGA/Answers", "OutputTokens", "Environment", var.environment, { stat = "Average", label = "Output" }],
        ]
      }
    },
    {
      type = "metric", width = 6, height = 6
      properties = {
        title  = "Estimated Bedrock spend per hour (USD)"
        region = local.region
        view   = "timeSeries"
        period = 3600
        metrics = concat(
          [for id, name in { tokens_in = "InputTokenCount", tokens_out = "OutputTokenCount" } : ["AWS/Bedrock", name, "ModelId", local.answer_model_id, { stat = "Sum", id = id, visible = false }]],
          [[{ expression = local.spend_formula, label = "Spend", id = "spend" }]],
        )
      }
    },
  ]
}

resource "aws_cloudwatch_dashboard" "main" {
  dashboard_name = local.monitoring_name
  dashboard_body = jsonencode({ widgets = local.dashboard_widgets })
}

output "dashboard_name" {
  description = "Name of this environment's CloudWatch dashboard."
  value       = aws_cloudwatch_dashboard.main.dashboard_name
}
