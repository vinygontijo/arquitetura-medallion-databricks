# Caminho local → remoto
variable "csv_files" {
  type = map(string)
  default = {
    # ⇣⇣  adicione ../  ⇣⇣
    "../data/raw/abi_bus_case1_beverage_sales_20210726.csv"        = "abi_bus_case1_beverage_sales.csv"
    "../data/raw/abi_bus_case1_beverage_channel_group_20210726.csv" = "abi_bus_case1_beverage_channel_group.csv"
  }
}

variable "notebook_files" {
  type    = list(string)
  default = [
    # ⇣⇣  adicione ../  ⇣⇣
    "../notebooks/01_ingest_raw.py",
    "../notebooks/02_dimensional_model.py",
    "../notebooks/03_aggregations_kpis.py"
  ]
}

# Caminho no DBFS – sem prefixo dbfs:
variable "raw_dbfs_path" {
  type    = string
  default = "/mnt/abi/raw"         # <— remover “dbfs:”
}

variable "workspace_path" {
  description = "Diretório do workspace onde os notebooks serão importados"
  type        = string
  default     = "/Repos/beverage_mvp"   # ou deixe sem default
}
