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
