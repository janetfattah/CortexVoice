#!/usr/bin/env bash
set -euo pipefail

# ==============================================================================
# Script de déploiement Microsoft Azure — CortexVoice
# ==============================================================================
RESOURCE_GROUP="${RESOURCE_GROUP:-rg-cortexvoice-prod}"
LOCATION="${LOCATION:-francecentral}"

echo "[1/4] Création du Resource Group ${RESOURCE_GROUP} (${LOCATION})..."
az group create --name "${RESOURCE_GROUP}" --location "${LOCATION}" >/dev/null

echo "[2/4] Déploiement de l'infrastructure Bicep (ACR, Key Vault, Redis, ACA Env)..."
az deployment group create \
  --resource-group "${RESOURCE_GROUP}" \
  --template-file "$(dirname "$0")/main.bicep" \
  --parameters location="${LOCATION}"

echo "[3/4] Build & Push des images Docker vers Azure Container Registry..."
ACR_NAME=$(az acr list -g "${RESOURCE_GROUP}" --query "[0].name" -o tsv)
az acr build --registry "${ACR_NAME}" --image cortexvoice-orchestrator:latest ./services/ai-orchestrator
az acr build --registry "${ACR_NAME}" --image cortexvoice-telephony:latest ./apps/telephony-gateway
az acr build --registry "${ACR_NAME}" --image cortexvoice-web:latest ./apps/web

echo "[4/4] Infrastructure et images prêtes. Configurez vos secrets dans Azure Key Vault puis créez les 3 Container Apps."
