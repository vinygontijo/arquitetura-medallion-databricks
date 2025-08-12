# <-- permanece *exatamente* assim -->
terraform {
  backend "azurerm" {
    resource_group_name = "tfstate-rg"
    container_name      = "tfstate"
    key                 = "abi-databricks-infra.tfstate"
    # storage_account_name virá via backend‑config
  }
}
