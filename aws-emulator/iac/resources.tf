# The same three resources as the parity test, for the emulator. Run through ../09_iac.sh, which
# sources emu-env.sh: the provider then reads AWS_ENDPOINT_URL, the emulator's credentials file
# and AWS_CA_BUNDLE from the environment, so nothing here is emulator-specific but path-style S3.
# v5/ and v6/ hold this file (a symlink) and a different AWS provider pin.
provider "aws" {
  region            = "us-west-2"
  s3_use_path_style = true
}

resource "aws_s3_bucket" "receipts" {
  bucket = "m2c-tf-receipts"
}

resource "aws_s3_bucket_versioning" "receipts" {
  bucket = aws_s3_bucket.receipts.id
  versioning_configuration { status = "Enabled" }
}

resource "aws_dynamodb_table" "orders" {
  name         = "m2c-tf-orders"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "pk"
  attribute {
    name = "pk"
    type = "S"
  }
  point_in_time_recovery { enabled = true }
}

resource "aws_sqs_queue" "dlq" {
  name = "m2c-tf-work-dlq"
}

resource "aws_sqs_queue" "work" {
  name                       = "m2c-tf-work"
  visibility_timeout_seconds = 30
  redrive_policy             = jsonencode({ deadLetterTargetArn = aws_sqs_queue.dlq.arn, maxReceiveCount = 3 })
}

output "queue_url" { value = aws_sqs_queue.work.url }
output "table_arn" { value = aws_dynamodb_table.orders.arn }
