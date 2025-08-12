provider "azurerm" {
  # (autenticação via variáveis de ambiente padrão: ARM_CLIENT_ID, ARM_CLIENT_SECRET, ARM_TENANT_ID)
  features {
    resource_group {
      prevent_deletion_if_contains_resources = false
    }
  }
}

provider "azuread" {
  # (mantido vazio - usa configuração padrão de autenticação)
}

provider "databricks" {
  alias                       = "workspace"
  azure_workspace_resource_id = "/subscriptions/${data.azurerm_client_config.current.subscription_id}/resourceGroups/${var.prefix}-rg/providers/Microsoft.Databricks/workspaces/${var.prefix}-workspace${var.workspace_name_suffix}"
  # (usa SPN do Azure definido nas variáveis de ambiente para autenticar no workspace)
}
