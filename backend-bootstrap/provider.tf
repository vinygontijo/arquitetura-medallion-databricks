provider "azurerm" {
  features {
    # Permite destruir o RG mesmo que contenha recursos órfãos (evita lock ao destruir)
    resource_group {
      prevent_deletion_if_contains_resources = false
    }
  }
}
