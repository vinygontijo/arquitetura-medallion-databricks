# **ARQUITETURA MEDALHÃO · Provisionamento Azure + Databricks com Terraform ≥ 1.8** 

> Projeto-modelo de **Infraestrutura-como-Código** em dois módulos:
> 
> * **backend-bootstrap** – cria **Resource Group**, **Storage Account**  
>   e **container privado** onde o estado remoto (`.tfstate`) será salvo.  
> * **infra** – utiliza esse backend para provisionar um **Workspace Azure Databricks**
>   (SKU *Standard*) e um **cluster single-node** (runtime 15.4 LTS, VM `Standard_D4ds_v5`).

---

## Estrutura de pastas

```text
ARQUITETURA_MEDALHAO/
├── backend-bootstrap/          # Backend remoto
│   ├── main.tf
│   ├── variables.tf
│   ├── versions.tf
│   ├── provider.tf
│   ├── backend.auto.tfvars
│   └── terraform.tfstate*
├── infra/                      # Infra Databricks
│   ├── main.tf
│   ├── providers.tf
│   ├── variables.tf
│   ├── versions.tf
│   ├── outputs.tf
│   ├── infra.auto.tfvars
│   └── backend.hcl*            # (gerado no passo 3.2)
├── bootstrap.sh                # Script helper opcional
├── requirements.txt            # Dependências Python (se houver automação)
└── Readme.md                   # Este arquivo
```

---

## 1 · Pré-requisitos

| Ferramenta          | Versão mínima | Como instalar |
|---------------------|---------------|---------------|
| **Terraform**       | `>= 1.8`      | [Guia rápido](#instalar-terraform-no-wsl) |
| **Azure CLI**       | `>= 2.60`     | `curl -sL https://aka.ms/InstallAzureCLIDeb \| sudo bash` |
| **Conta Azure**     | Permissão **Contributor** na subscription | – |
| **(Opc.) VS Code**  | Ext. *Remote – WSL* e *HashiCorp Terraform* | – |

### Instalar Terraform no WSL

<details>
<summary><strong>Script tudo-em-um (Ubuntu)</strong></summary>

```bash
#!/usr/bin/env bash
set -euo pipefail

sudo apt update && sudo apt install -y wget gpg software-properties-common
wget -O- https://apt.releases.hashicorp.com/gpg |
  sudo gpg --dearmor -o /usr/share/keyrings/hashicorp-archive-keyring.gpg

echo "deb [arch=$(dpkg --print-architecture) \
  signed-by=/usr/share/keyrings/hashicorp-archive-keyring.gpg] \
  https://apt.releases.hashicorp.com $(lsb_release -cs) main" |
  sudo tee /etc/apt/sources.list.d/hashicorp.list

sudo apt update
sudo apt install -y terraform=1.8.*     # ajuste a versão se desejar
terraform -install-autocomplete         # opcional
terraform -version
```
</details>

---

## 2 · Autenticação

Usa-se um **Service Principal** (client-secret) para autenticar os providers
**azurerm** e **databricks**.

```bash
# 1 · Credenciais Azure
export ARM_CLIENT_ID="xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx"
export ARM_CLIENT_SECRET="xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"
export ARM_TENANT_ID="yyyyyyyy-yyyy-yyyy-yyyy-yyyyyyyyyyyy"
export ARM_SUBSCRIPTION_ID="zzzzzzzz-zzzz-zzzz-zzzz-zzzzzzzzzzzz"

# 2 · Provider Databricks herda as mesmas variáveis
export DATABRICKS_AZURE_CLIENT_ID=$ARM_CLIENT_ID
export DATABRICKS_AZURE_CLIENT_SECRET=$ARM_CLIENT_SECRET
export DATABRICKS_AZURE_TENANT_ID=$ARM_TENANT_ID
```

> 💡 Salve as exportações num arquivo **.env** e execute  
> `source .env` sempre que abrir um novo terminal.

---

## 3 · Passo-a-passo de provisionamento

```bash
# Clona o repositório e entra na pasta
git clone <url-do-repo>
cd ARQUITETURA_MEDALHAO

# Carrega variáveis ARM_* (ou use 'az login' se preferir autenticar via CLI)
source .env
```

### 3.1 · Backend remoto

```bash
cd backend-bootstrap
terraform init
terraform apply -auto-approve     # cria RG + Storage Account + container
```

Anote os *outputs* retornados:

* `backend_rg` – Resource Group  
* `backend_sa` – Storage Account  
* `backend_container` – Container do estado remoto  

### 3.2 · Gerar `backend.hcl` para o módulo **infra**

```bash
cd ../infra

cat > backend.hcl <<EOF
resource_group_name  = "$(terraform -chdir=../backend-bootstrap output -raw backend_rg)"
storage_account_name = "$(terraform -chdir=../backend-bootstrap output -raw backend_sa)"
container_name       = "$(terraform -chdir=../backend-bootstrap output -raw backend_container)"
key                  = "arquitetura-medalhao-infra.tfstate"
EOF
```

### 3.3 · Provisionar a infraestrutura Databricks

```bash
terraform init   -backend-config=backend.hcl
terraform apply  -auto-approve
```

Recursos criados:

* **Workspace Azure Databricks** (SKU *Standard*)  
* **Cluster single-node** (runtime 15.4 LTS, VM `Standard_D4ds_v5`)  
* Outros recursos definidos em `infra/*.tf`

---

## 4 · Limpeza (destroy)

```bash
# Remove infra Databricks
cd infra
terraform destroy -auto-approve

# Remove backend remoto
cd ../backend-bootstrap
terraform destroy -auto-approve
```

---

## 5 · Referências

* [Terraform → Azure Provider](https://registry.terraform.io/providers/hashicorp/azurerm/latest/docs)
* [Terraform → Databricks Provider](https://registry.terraform.io/providers/databricks/databricks/latest/docs)
* [HashiCorp Configuration Language (HCL)](https://developer.hashicorp.com/terraform/language)
