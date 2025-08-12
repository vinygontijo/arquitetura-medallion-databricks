output "workspace_url" { value = azurerm_databricks_workspace.dbw.workspace_url }
output "cluster_id"    { value = databricks_cluster.etl.id }
# (Opcional) Output do URL do workspace para uso em configuração do Databricks CLI/Provider
output "databricks_host" {
  description = "URL de acesso ao Azure Databricks Workspace"
  value       = "https://${azurerm_databricks_workspace.dbw.workspace_url}/"
}
