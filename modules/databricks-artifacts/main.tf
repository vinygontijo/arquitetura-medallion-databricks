############ CSV → DBFS ############
resource "databricks_dbfs_file" "csvs" {
  for_each = var.csv_files

  source = each.key
  path   = "${var.raw_dbfs_path}/${each.value}"

  #  ➜ Se continuar usando provider velho,
  #      comente a linha abaixo.
  #overwrite = true
}

############ Notebooks #############
# converte lista → map (chave única = path do arquivo)
resource "databricks_notebook" "nbs" {
  for_each = { for f in var.notebook_files : f => f }

  source   = each.key
  path     = "${var.workspace_path}/${basename(each.key)}"
  language = "PYTHON"
}

# modules/databricks-artifacts/main.tf
locals {
  nb_workspace_files = [
    for p in var.notebook_files :
    "${var.workspace_path}/${basename(p)}"
  ]
}

