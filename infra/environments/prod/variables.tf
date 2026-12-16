variable "expected_account_id" {
  description = "The prod account ID. Terraform stops if it is signed in to any other account."
  type        = string
}

variable "region" {
  description = "Region used everywhere in this project."
  type        = string
  default     = "us-east-1"
}

variable "assume_role_arn" {
  description = "Role to assume when running by hand from the management account, such as arn:aws:iam::ACCOUNT_ID:role/OrganizationAccountAccessRole."
  type        = string
  default     = null
}

variable "data_bucket_name" {
  description = "Optional globally unique data bucket name. Defaults to a readable environment-specific name."
  type        = string
  default     = null
}

variable "bgg_api_token_secret_arn" {
  description = "Optional Secrets Manager ARN for the approved BGG XML API token; enables monthly BGG metadata sync."
  type        = string
  default     = null
}

variable "data_bucket_cors_allowed_origins" {
  description = "Additional browser origins allowed to use presigned upload URLs. The Amplify site is always included."
  type        = list(string)
  default     = ["http://localhost:3000", "http://localhost:5173"]
}

variable "alert_email" {
  description = "Email address for alarm notifications. The deploy workflow sets it from the ALERT_EMAIL GitHub secret."
  type        = string
  default     = ""
  sensitive   = true
}

variable "monthly_budget_usd" {
  description = "Monthly AWS budget, used by the daily spend alarm. The deploy workflow sets it from the MONTHLY_BUDGET_USD GitHub variable."
  type        = number
  default     = 100
}

variable "evaluation_pass_mark" {
  description = "Lowest evaluation pass rate, from 0 to 1, before the pass-rate alarm fires. The deploy workflow sets it, and the evaluation step uses the same value."
  type        = number
  default     = 0.9
}

variable "role_alert_emails" {
  description = "Teammates' emails by role (model-eng, data-eng, frontend-eng), for role alarm emails. The deploy workflow sets it from the ROLE_ALERT_EMAILS GitHub secret."
  type        = map(list(string))
  default     = {}
  sensitive   = true
}
