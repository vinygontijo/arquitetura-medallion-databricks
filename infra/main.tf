# 1. Resource Group
# Dados do cliente Azure para obter Subscription ID (usado para compor IDs de recursos)
data "azurerm_client_config" "current" {}

resource "azurerm_resource_group" "rg" {
  name     = "${var.prefix}-rg"            # Nome do Resource Group, ex.: "abi-demo-rg"
  location = var.location                 # Localidade, ex.: "eastus"
}

# 2. Azure Databricks Workspace (Premium, com Public IP habilitado)
resource "azurerm_databricks_workspace" "dbw" {
  name                        = "${var.prefix}-workspace${var.workspace_name_suffix}"   # Nome do workspace, ex.: "abi-demo-workspace"
  resource_group_name         = azurerm_resource_group.rg.name                          # Resource Group definido acima
  location                    = var.location
  sku                         = var.db_sku                                             # Tier do workspace (p. ex., "standard" ou "premium")
  managed_resource_group_name = "${var.prefix}-workspace${var.workspace_name_suffix}-rg" # RG gerenciado para recursos do workspace
  public_network_access_enabled = true   # Habilitar acesso público (evita Private Link/VNet Injection)

  tags = {
    Environment = "Demo"
    Project     = var.prefix
  }
}

# 3. Cluster SINGLE-NODE (4 vCPUs)
resource "databricks_cluster" "etl" {
  provider   = databricks.workspace
  # Depende do workspace Databricks para evitar erros de autenticação
  depends_on = [azurerm_databricks_workspace.dbw]

  cluster_name            = "etl-mvp"
  spark_version           = "13.3.x-scala2.12"
  node_type_id            = var.node_type
  num_workers             = 0
  autotermination_minutes = 30

  spark_conf = {
    "spark.databricks.cluster.profile" = "singleNode"
    "spark.master"                     = "local[*]"
  }

  custom_tags = {
    ResourceClass = "SingleNode"
    project       = "beverage-mvp"
  }
}
