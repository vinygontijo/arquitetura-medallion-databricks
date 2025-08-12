##############################################
#  MÓDULO – workflow ETL diário
##############################################
module "workflow" {
  source    = "../modules/databricks-jobs"
  providers = { databricks = databricks.workspace }

  cluster_id     = databricks_cluster.etl.id
  workspace_path = module.artifacts.workspace_path

  # ajuste aqui também, se existir
  schedule_cron  = "0 0 3 * * ?"     # <-- Quartz válido
}


# Exponha os IDs para conferência
output "job_id"       { value = module.workflow.job_id }
output "raw_dbfs"     { value = module.artifacts.raw_dbfs_path }
output "notebooks"    { value = module.artifacts.workspace_notebooks }

