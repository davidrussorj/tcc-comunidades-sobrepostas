#!/usr/bin/env bash
# Mostra a assinatura em uso e as cotas de vCPU da região (só leitura).
set -euo pipefail
source "$(dirname "$0")/config.sh"
az account show --query "{assinatura:name, id:id, estado:state}" -o table
az vm list-usage --location "$REGIAO" -o table \
  --query "[?contains(name.localizedValue,'vCPUs') && limit>\`0\`].{familia:name.localizedValue, em_uso:currentValue, limite:limit}"
