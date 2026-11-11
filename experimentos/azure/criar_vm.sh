#!/usr/bin/env bash
# Cria a máquina do TCC. CUSTA DINHEIRO enquanto estiver ligada (ver parar_vm.sh e apagar_tudo.sh).
set -euo pipefail
source "$(dirname "$0")/config.sh"
[ -f "$CHAVE" ] || ssh-keygen -t ed25519 -N "" -f "$CHAVE" -C tcc-azure
az group create -n "$GRUPO" -l "$REGIAO" -o none
az vm create -g "$GRUPO" -n "$VM" --image "$IMAGEM" --size "$TAMANHO" \
  --admin-username "$USUARIO" --ssh-key-values "$CHAVE.pub" \
  --os-disk-size-gb "$DISCO_GB" --storage-sku Premium_LRS \
  --public-ip-sku Standard --nsg-rule SSH -o table
# SSH só a partir do IP atual desta máquina
MEU_IP="$(curl -s https://api.ipify.org)"
NSG="$(az network nsg list -g "$GRUPO" --query '[0].name' -o tsv)"
az network nsg rule update -g "$GRUPO" --nsg-name "$NSG" -n default-allow-ssh \
  --source-address-prefixes "$MEU_IP/32" -o none
echo "VM criada: $(ip_da_vm) (SSH liberado só para $MEU_IP)"
