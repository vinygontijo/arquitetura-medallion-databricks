#!/usr/bin/env bash
set -e
cd infra
terraform init -upgrade=false
terraform apply -auto-approve


echo "🔹 Etapa 1/3 – Backend bootstrap..."
terraform -chdir=backend-bootstrap init -upgrade=false -input=false
terraform -chdir=backend-bootstrap apply -auto-approve -input=false

echo "🔹 Etapa 2/3 – Inicializando diretório principal com backend remoto..."
terraform -chdir=infra init -migrate-state -upgrade=false -input=false

echo "🔹 Etapa 3/3 – Aplicando infraestrutura completa..."
terraform -chdir=infra apply -auto-approve -input=false
