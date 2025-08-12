#########################################
# infra/variables.tf   (atualizado)
#########################################

variable "location" {
  description = "Região Azure onde o Databricks será criado"
  type        = string
  default     = "eastus"
}

variable "prefix" {
  description = "Prefixo usado nos nomes de RG e Workspace"
  type        = string
  default     = "abi-demo"
}

# ⬇️  Altere aqui o SKU padrão para STANDARD
variable "db_sku" {
  description = "SKU do Azure Databricks: 'standard' ou 'premium'"
  type        = string
  default     = "standard"               # antes: premium
  validation {
    condition     = contains(["standard", "premium"], lower(var.db_sku))
    error_message = "Escolha 'standard' ou 'premium'."
  }
}

# VM de 4 vCPUs suportada em East US
variable "node_type" {
  description = "Tipo de instância para o nó do cluster Databricks"
  type        = string
  default     = "Standard_D4pds_v6" # ← tipo mais disponível em eastus
}


#########################################
# Variáveis opcionais
#########################################

# Ativa ou não o "Secure Cluster Connectivity" (sem IP público) no workspace Databricks
variable "secure_cluster_connectivity" {
  type        = bool
  description = "Habilita a opção 'Secure Cluster Connectivity (No Public IP)' no workspace Databricks. Use false para habilitar IP público."
  default     = false            # false por padrão (IP público habilitado)
}

# Sufixo para diferenciar nomes de workspace (ex.: -dev, -prod)
variable "workspace_name_suffix" {
  type        = string
  description = "Sufixo opcional anexado ao nome do workspace"
  default     = ""               # vazio por padrão
}
