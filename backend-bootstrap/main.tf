#############################################
# RG + Storage Account + container "tfstate"
#############################################

# 0. Garante que o Resource Provider Microsoft.Storage esteja registrado na assinatura
#resource "azurerm_resource_provider_registration" "storage" {
#  name = "Microsoft.Storage"
#}

# 1. Resource Group do backend
resource "azurerm_resource_group" "backend" {
  name     = var.resource_group_name
  location = var.location
  tags     = var.tags
}

# 2. Sufixo aleatório para nome único do Storage Account (8 caracteres)
resource "random_string" "suffix" {
  length  = 8
  upper   = false
  lower   = true
  numeric = true
  special = false
}

# 3. Storage Account (SKU Standard LRS, tipo StorageV2)
resource "azurerm_storage_account" "backend" {
  name                     = "${var.storage_prefix}${random_string.suffix.result}"
  resource_group_name      = azurerm_resource_group.backend.name
  location                 = azurerm_resource_group.backend.location
  account_tier             = "Standard"
  account_replication_type = "LRS"
  account_kind             = "StorageV2"

  https_traffic_only_enabled = true      # substitui enable_https_traffic_only (força HTTPS)
  min_tls_version            = "TLS1_2"  # exige no mínimo TLS 1.2

  tags = var.tags

  #depends_on = [azurerm_resource_provider_registration.storage]
  timeouts {
    create = "15m"
  }
}

# 3.5 Aguarda ~15 segundos para propagação DNS do Storage Account (evita erro na criação do container)
resource "time_sleep" "wait_sa" {
  depends_on      = [azurerm_storage_account.backend]
  create_duration = "15s"
}

# 4. Container de blob (privado) onde ficará o estado (.tfstate)
resource "azurerm_storage_container" "state" {
  name                  = var.container_name
  storage_account_name  = azurerm_storage_account.backend.name
  container_access_type = "private"

  depends_on = [time_sleep.wait_sa]
}

########################
# Saídas (outputs) do módulo
########################
output "backend_rg" {
  value       = azurerm_resource_group.backend.name
  description = "Nome do Resource Group do backend"
}

output "backend_sa" {
  value       = azurerm_storage_account.backend.name
  description = "Nome do Storage Account usado como backend"
}

output "backend_container" {
  value       = azurerm_storage_container.state.name
  description = "Nome do container onde o state será gravado"
}
