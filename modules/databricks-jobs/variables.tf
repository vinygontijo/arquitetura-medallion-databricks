variable "cluster_id"        { type = string }
variable "workspace_path"    { type = string }


variable "schedule_cron" {
  type        = string
  description = "Quartz cron (sec min hour dom mon dow)"
  default     = "0 0 3 * * ?"        # 03:00 UTC diário
}
