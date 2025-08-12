############################
# Variáveis do backend
############################
variable "location" {
  description = "Região onde o backend será criado."
  type        = string
  default     = "eastus"
}

variable "resource_group_name" {
  description = "Nome do Resource Group que conterá o Storage Account do state."
  type        = string
  default     = "tfstate-rg"
}

variable "storage_prefix" {
  description = "Prefixo para o nome do Storage Account (até 16 caracteres minúsculos ou números)."
  type        = string
  default     = "tfstate"
  validation {
    condition     = length(var.storage_prefix) <= 16 && can(regex("^[a-z0-9]+$", var.storage_prefix))
    error_message = "Use até 16 caracteres minúsculos ou números, sem hífens."
  }
}

variable "container_name" {
  description = "Nome do container (privado) que armazenará o arquivo de state do Terraform."
  type        = string
  default     = "tfstate"
}

variable "tags" {
  description = "Mapa de tags a ser aplicado aos recursos do backend."
  type        = map(string)
  default     = {
    ambiente = "desenvolvimento"
  }
}
