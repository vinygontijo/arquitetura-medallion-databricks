terraform {
  required_version = ">= 1.5"  # Versão mínima requerida do Terraform

  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "3.117.1"
    }
    azuread = {
      source  = "hashicorp/azuread"
      version = "3.3.0"
    }
    databricks = {
      source  = "databricks/databricks"
      version = "1.74.0"
    }
  }
}
