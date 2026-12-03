variable "region" {
  description = "Region used everywhere in this project."
  type        = string
  default     = "us-east-1"
}

variable "aws_profile" {
  description = "AWS CLI profile for the management account."
  type        = string
  default     = "bga-admin"
}

variable "github_repo" {
  description = "GitHub repository in owner/name form, such as my-org/board-game-arbiter."
  type        = string
}

variable "github_subject_prefix" {
  description = <<-EOT
    How GitHub names this repo in the sign-in tokens it gives workflows. GitHub includes
    the owner's and repo's ID numbers, such as repo:my-org@123/board-game-arbiter@456, so
    a new repo with the same name could never use the deploy roles. setup.sh looks it up.
  EOT
  type        = string
}

variable "state_bucket" {
  description = "Name of the S3 bucket that holds the Terraform state, such as bga-tfstate-123456789012."
  type        = string
}
