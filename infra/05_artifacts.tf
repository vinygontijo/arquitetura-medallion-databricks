##############################################
#  MÓDULO – artefatos (dados + notebooks)
##############################################
module "artifacts" {
  source    = "../modules/databricks-artifacts"
  providers = { databricks = databricks.workspace }

  workspace_path = "/Workspace/Shared/${var.prefix}-mvp"  # ⇐ mudou
  raw_dbfs_path  = "/mnt/abi/raw"
}
