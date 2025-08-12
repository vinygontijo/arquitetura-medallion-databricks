# Caminho em que você gravou os CSVs
output "raw_dbfs_path" {
  value = var.raw_dbfs_path          # <- mesmo nome usado no módulo
}

# Lista de paths dos notebooks importados
output "workspace_notebooks" {
  value = local.nb_workspace_files   # map/list criado em main.tf
}

# (já existia) diretório dentro do workspace
output "workspace_path" {
  value = var.workspace_path
}

