# ─────────────────────────────────────────────────
#  variables.tf — Terraform Input Variables
# ─────────────────────────────────────────────────

variable "aws_region" {
  type        = string
  description = "AWS Region to deploy resources into"
  default     = "us-east-1"
}

variable "environment" {
  type        = string
  description = "Environment name (e.g., dev, staging, prod)"
  default     = "dev"
}

variable "drone_id" {
  type        = string
  description = "Unique identifier for the drone (IoT Thing Name)"
  default     = "DRONE-001"
}

variable "s3_bucket_name" {
  type        = string
  description = "Name of the S3 bucket for processed telemetry data. Must be globally unique."
  default     = "drone-telemetry-data-melvinjosec"
}

variable "kinesis_stream_name" {
  type        = string
  description = "Name of the Kinesis Data Stream for ingesting telemetry"
  default     = "DroneDataStream"
}

variable "kinesis_stream_mode" {
  type        = string
  description = "Capacity mode for Kinesis Data Stream (ON_DEMAND or PROVISIONED)"
  default     = "ON_DEMAND"

  validation {
    condition     = contains(["ON_DEMAND", "PROVISIONED"], var.kinesis_stream_mode)
    error_message = "kinesis_stream_mode must be either ON_DEMAND or PROVISIONED."
  }
}

variable "lambda_function_name" {
  type        = string
  description = "Name of the Lambda function that processes streams to S3"
  default     = "DroneTelemetryProcessor"
}

variable "log_retention_days" {
  type        = number
  description = "Number of days to retain CloudWatch logs for the Lambda function"
  default     = 14
}

variable "alert_email" {
  type        = string
  description = "Email address to send pipeline alerts to. If empty, subscription is skipped."
  default     = ""
}

variable "enable_kms_encryption" {
  type        = bool
  description = "Enable AWS KMS customer-managed key encryption for S3 and Kinesis"
  default     = false
}

variable "lambda_aggregation_mode" {
  type        = string
  description = "Lambda S3 write mode: RECORD (per-message JSON) or BATCH_NDJSON (micro-batch NDJSON)"
  default     = "RECORD"

  validation {
    condition     = contains(["RECORD", "BATCH_NDJSON"], var.lambda_aggregation_mode)
    error_message = "lambda_aggregation_mode must be RECORD or BATCH_NDJSON."
  }
}

variable "enable_partition_manifest" {
  type        = bool
  description = "Generate S3 partition manifest index files alongside micro-batch NDJSON writes"
  default     = false
}
