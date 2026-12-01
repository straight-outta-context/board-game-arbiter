# Everything that makes up the app. The dev and prod folders both build this module,
# so the two environments always match.
#
# Put each service in its own file in this folder, such as ingestion.tf, model.tf, and
# frontend.tf, so team members edit different files. Two rules keep tear downs working:
#   - Give every new variable a default value.
#   - Set force_destroy = true on every S3 bucket, so it can be deleted with files in it.

variable "environment" {
  description = "Which environment this is, dev or prod. Use it in resource names."
  type        = string
}
