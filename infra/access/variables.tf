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

variable "state_bucket" {
  description = "Name of the S3 bucket that holds the Terraform state, such as bga-tfstate-123456789012."
  type        = string
}
