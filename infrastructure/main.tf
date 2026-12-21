terraform {
  required_version = ">= 1.6"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }
}
variable "bucket" { type = string }
variable "processor_secret" { type = string }
variable "webhook_secret" { type = string }
locals {
  functions = {
    processor = var.processor_secret
    webhook   = var.webhook_secret
  }
}
resource "aws_s3_bucket" "inbox" { bucket = var.bucket }
resource "aws_s3_bucket_public_access_block" "private" {
  bucket                  = aws_s3_bucket.inbox.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}
resource "aws_s3_bucket_versioning" "uploads" {
  bucket = aws_s3_bucket.inbox.id
  versioning_configuration { status = "Enabled" }
}
resource "aws_dynamodb_table" "ledger" {
  name         = "ura-envelopes"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "id"
  attribute {
    name = "id"
    type = "S"
  }
  point_in_time_recovery { enabled = true }
}
resource "aws_sqs_queue" "failed" {
  name                      = "ura-failed"
  message_retention_seconds = 1209600
}
resource "aws_iam_role" "function" {
  for_each           = local.functions
  name               = "ura-${each.key}"
  assume_role_policy = jsonencode({ Version = "2012-10-17", Statement = [{ Effect = "Allow", Principal = { Service = "lambda.amazonaws.com" }, Action = "sts:AssumeRole" }] })
}
resource "aws_cloudwatch_log_group" "logs" {
  for_each          = local.functions
  name              = "/aws/lambda/ura-${each.key}"
  retention_in_days = 14
}
resource "aws_iam_role_policy" "access" {
  for_each = local.functions
  role     = aws_iam_role.function[each.key].id
  policy = jsonencode({ Version = "2012-10-17", Statement = concat([
    { Effect = "Allow", Action = ["logs:CreateLogStream", "logs:PutLogEvents"], Resource = "${aws_cloudwatch_log_group.logs[each.key].arn}:*" },
    { Effect = "Allow", Action = ["secretsmanager:GetSecretValue"], Resource = each.value },
    { Effect = "Allow", Action = ["dynamodb:GetItem", "dynamodb:UpdateItem"], Resource = aws_dynamodb_table.ledger.arn }
    ], each.key == "processor" ? [
    { Effect = "Allow", Action = ["dynamodb:PutItem"], Resource = aws_dynamodb_table.ledger.arn },
    { Effect = "Allow", Action = ["s3:GetObjectVersion"], Resource = "${aws_s3_bucket.inbox.arn}/inbox/*" },
    { Effect = "Allow", Action = ["sqs:SendMessage"], Resource = aws_sqs_queue.failed.arn }
  ] : []) })
}
resource "aws_lambda_function" "worker" {
  for_each         = local.functions
  function_name    = "ura-${each.key}"
  role             = aws_iam_role.function[each.key].arn
  runtime          = "python3.13"
  handler          = "ura.cloud.${each.key}"
  filename         = "${path.module}/ura.zip"
  source_code_hash = filebase64sha256("${path.module}/ura.zip")
  timeout          = each.key == "processor" ? 180 : 20
  memory_size      = 512
  environment {
    variables = { BUCKET = var.bucket, TABLE = aws_dynamodb_table.ledger.name, SECRET = each.value }
  }
  dynamic "dead_letter_config" {
    for_each = each.key == "processor" ? [1] : []
    content { target_arn = aws_sqs_queue.failed.arn }
  }
  depends_on = [aws_iam_role_policy.access]
}
resource "aws_lambda_permission" "upload" {
  action         = "lambda:InvokeFunction"
  function_name  = aws_lambda_function.worker["processor"].function_name
  principal      = "s3.amazonaws.com"
  source_arn     = aws_s3_bucket.inbox.arn
  source_account = data.aws_caller_identity.current.account_id
}
resource "aws_s3_bucket_notification" "upload" {
  bucket = aws_s3_bucket.inbox.id
  lambda_function {
    lambda_function_arn = aws_lambda_function.worker["processor"].arn
    events              = ["s3:ObjectCreated:*"]
    filter_prefix       = "inbox/"
    filter_suffix       = ".pdf"
  }
  depends_on = [aws_lambda_permission.upload, aws_s3_bucket_versioning.uploads]
}
resource "aws_apigatewayv2_api" "connect" {
  name          = "ura-connect"
  protocol_type = "HTTP"
}
resource "aws_apigatewayv2_integration" "hook" {
  api_id                 = aws_apigatewayv2_api.connect.id
  integration_type       = "AWS_PROXY"
  integration_uri        = aws_lambda_function.worker["webhook"].invoke_arn
  payload_format_version = "2.0"
}
resource "aws_apigatewayv2_route" "hook" {
  api_id    = aws_apigatewayv2_api.connect.id
  route_key = "POST /connect"
  target    = "integrations/${aws_apigatewayv2_integration.hook.id}"
}
resource "aws_apigatewayv2_stage" "active" {
  api_id      = aws_apigatewayv2_api.connect.id
  name        = "$default"
  auto_deploy = true
  default_route_settings {
    throttling_burst_limit = 20
    throttling_rate_limit  = 10
  }
}
resource "aws_lambda_permission" "hook" {
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.worker["webhook"].function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_apigatewayv2_api.connect.execution_arn}/*/POST/connect"
}
output "connect_url" { value = "${aws_apigatewayv2_api.connect.api_endpoint}/connect" }
data "aws_caller_identity" "current" {}
