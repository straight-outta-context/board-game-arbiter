variable "region" {
  description = "Region where IAM Identity Center is turned on."
  type        = string
  default     = "us-east-1"
}

variable "aws_profile" {
  description = "AWS CLI profile for the management account."
  type        = string
  default     = "bga-admin"
}

variable "dev_account_email" {
  description = <<-EOT
    Email address for the dev account. AWS needs a different address for every account.
    Gmail, Outlook, and many other services ignore anything after a plus sign in the first
    part of an address, so name+bga-dev@gmail.com is delivered to name@gmail.com while AWS
    treats it as a new address.
  EOT
  type        = string
}

variable "prod_account_email" {
  description = "Email address for the prod account, such as name+bga-prod@gmail.com. See dev_account_email."
  type        = string
}

variable "admin_user_name" {
  description = "IAM Identity Center username of the platform engineer, created by hand during the AWS Instructions."
  type        = string
}

variable "team_members" {
  description = <<-EOT
    Team members to create in IAM Identity Center. The key is their username. role is
    model-eng, data-eng, or frontend-eng. github_username is optional and only needed to
    run the Approve model workflow. approves_models says whether someone may approve model
    versions, with the workflow and with bga-model-approver in prod. Leave it out to allow
    only model-eng.
  EOT
  type = map(object({
    email           = string
    first_name      = string
    last_name       = string
    role            = string
    github_username = optional(string)
    approves_models = optional(bool)
  }))
  default = {}

  validation {
    condition     = alltrue([for m in values(var.team_members) : contains(["model-eng", "data-eng", "frontend-eng"], m.role)])
    error_message = "Each team member's role must be model-eng, data-eng, or frontend-eng."
  }
}

variable "budget_limit_usd" {
  description = "Monthly budget for the whole organization, in US dollars."
  type        = number
  default     = 100
}

variable "budget_alert_email" {
  description = "Email address that receives budget alerts."
  type        = string
}
