# DESAFIO AMBEV · Provisionamento Azure + Databricks com **Terraform ≥ 1.8**

> Projeto‑modelo de **Infraestrutura‑como‑Código** em dois módulos:
> 
> * **backend‑bootstrap** – cria **Resource Group**, **Storage Account**  
>   e **container privado** onde o estado remoto (`.tfstate`) será salvo.  
> * **infra** – utiliza esse backend para provisionar um **Workspace Azure Databricks**
>   (SKU *Standard*) e um **cluster single‑node** (runtime 15.4 LTS, VM `Standard_D4ds_v5`).

---

## Estrutura de pastas

```text
DESAFIO_AMBEV/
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
│   └── backend.hcl*            # (gerado no passo 3.2)
├── bootstrap.sh                # Script helper opcional
├── requirements.txt            # Dependências Python (se houver automação)
└── Readme.md                   # Este arquivo
```

---

## 1 · Pré‑requisitos

| Ferramenta          | Versão mínima | Como instalar |
|---------------------|---------------|---------------|
| **Terraform**       | `>= 1.8`      | [Guia rápido](#instalar-terraform-no-wsl) |
| **Azure CLI**       | `>= 2.60`     | `curl -sL https://aka.ms/InstallAzureCLIDeb \| sudo bash` |
| **Conta Azure**     | Permissão **Contributor** na subscription | – |
| **(Opc.) VS Code**  | Ext. *Remote – WSL* e *HashiCorp Terraform* | – |

### Instalar Terraform no WSL

<details>
<summary><strong>Script tudo‑em‑um (Ubuntu)</strong></summary>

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

Usa‑se um **Service Principal** (client‑secret) para autenticar os providers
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

> 💡 Salve as exportações num arquivo **.env** e execute  
> `source .env` sempre que abrir um novo terminal.

---

## 3 · Passo‑a‑passo de provisionamento

```bash
# Clona o repositório e entra na pasta
git clone <url‑do‑repo>
cd DESAFIO_AMBEV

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

* `backend_rg` – Resource Group  
* `backend_sa` – Storage Account  
* `backend_container` – Container do estado remoto  

### 3.2 · Gerar `backend.hcl` para o módulo **infra**

```bash
cd ../infra

cat > backend.hcl <<EOF
resource_group_name  = "$(terraform -chdir=../backend-bootstrap output -raw backend_rg)"
storage_account_name = "$(terraform -chdir=../backend-bootstrap output -raw backend_sa)"
container_name       = "$(terraform -chdir=../backend-bootstrap output -raw backend_container)"
key                  = "desafio-ambev-infra.tfstate"
EOF
```

### 3.3 · Provisionar a infraestrutura Databricks

```bash
terraform init   -backend-config=backend.hcl
terraform apply  -auto-approve
```

Recursos criados:

* **Workspace Azure Databricks** (SKU *Standard*)  
* **Cluster single‑node** (runtime 15.4 LTS, VM `Standard_D4ds_v5`)  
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

* [Terraform → Azure Provider](https://registry.terraform.io/providers/hashicorp/azurerm/latest/docs)
* [Terraform → Databricks Provider](https://registry.terraform.io/providers/databricks/databricks/latest/docs)
* [HashiCorp Configuration Language (HCL)](https://developer.hashicorp.com/terraform/language)



# Beverage BI — Lakehouse / DW Pipeline  
*(Bronze → Silver → Gold)*  

## 1. Visão geral

Este repositório implementa o fluxo completo de dados do **case Beverage**:

| Camada | Objetivo de negócio | Tabelas principais |
| ------ | ------------------ | ------------------ |
| **Bronze** | Preservar _landing_ bruto, garantir idempotência e rastreabilidade (_source_file_, _ingest_ts_). | `beverage_bronze.beverage_sales_raw`, `beverage_bronze.beverage_channel_raw` |
| **Silver** | Modelo estrela “enterprise-ready”<br> • Dimensões SCD-2 com chaves substitutas<br> • Fato incremental _append-only_ | Dimensões → `dim_brand`, `dim_trade_channel`, `dim_date`  •  Fato → `fact_sales` :contentReference[oaicite:0]{index=0}&#8203;:contentReference[oaicite:1]{index=1} |
| **Gold** | Entregar tabelas agregadas (marts) prontas para BI/IA — sem necessidade de _joins_. | `agg_top3_trade_group_region`, `agg_monthly_brand`, `agg_lowest_brand_region`, `agg_mom_growth` :contentReference[oaicite:2]{index=2}&#8203;:contentReference[oaicite:3]{index=3} |

---

## 2. Ingestão (Bronze)

| Característica | Como foi implementado |
| -------------- | -------------------- |
| **Idempotência** | Tabelas‐log `__files_sales` e `__files_channel` garantem que o mesmo CSV nunca seja processado 2 ×. |
| **Esquema explícito** | `sales_schema` e `channel_schema` evitam inferência errada de tipos. |
| **Auditoria** | Colunas técnicas `_source_file` e `_ingest_ts` adicionadas em tempo de execução. |
| **Particionamento** | `beverage_sales_raw` é particionada por `YEAR/MONTH` (ótimo p/ *pruning*). |

> **Benefício** A Bronze serve como staging histórico — podemos sempre reprocessar camadas superiores sem depender da origem.

---

## 3. Modelagem Multidimensional (Silver)

### 3.1 Dimensões SCD-2  
Cada alteração detectada pelo hash `_hash_src` encerra a versão antiga (`is_current = false`, `effective_to = data - 1`) e cria uma nova linha com a flag `is_current = true`.

| Dimensão | Business key | Colunas de histórico |
| -------- | ------------ | -------------------- |
| **`dim_brand`** | `CE_BRAND_FLVR` | `_hash_src`, `effective_from`, `effective_to`, `is_current` |
| **`dim_trade_channel`** | `TRADE_CHNL_DESC` | *idem* |

### 3.2 Calendário (`dim_date`)
Gerado automaticamente a partir do menor e maior `DATE` encontrados na Bronze — garante continuidade de datas.

### 3.3 Fato (`fact_sales`)
* _Carga incremental_: somente vendas posteriores à maior data já carregada.  
* _FKs resolvidas_ contra as versões **vigentes** das dimensões.

**Grão**: “valor vendido de **uma marca** em **um canal** em **uma data**”.

---

## 4. Camada Gold — KPI marts

| KPI | Mart (tabela Delta) | Principais colunas |
| --- | ------------------ | ------------------ |
| **Top-3 grupos de canal por região** | `agg_top3_trade_group_region` | `region`, `trade_group_desc`, `sales_usd`, `rank_reg` |
| **Vendas mensais por marca** | `agg_monthly_brand` | `year`, `month`, `brand_sk`, `sales_usd` |
| **Marca com menor venda por região** | `agg_lowest_brand_region` | `region`, `brand_sk`, `sales_usd` |
| **Crescimento MoM por marca** | `agg_mom_growth` | `year`, `month`, `brand_sk`, `mom_growth_pct` |

Todos os marts são **reprocessáveis** (modo `overwrite`) e mantêm esquema Delta (time-travel, VACUUM, OPTIMIZE).

---

## 5. Linha do tempo de processamento

```mermaid
graph TD
    A[CSV Landing<br>(dbfs:/mnt/abi/raw)] --> B[Bronze<br>Delta]
    B --> C[Dimensões SCD-2<br>+ Fato incremental]
    C --> D[Silver Star Schema]
    D --> E[Gold KPI Marts]
