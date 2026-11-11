#!/usr/bin/env bash
# Desaloca a VM: para de cobrar processamento (o disco continua cobrando pouco). Religar: az vm start.
set -euo pipefail
source "$(dirname "$0")/config.sh"
az vm deallocate -g "$GRUPO" -n "$VM"
echo "VM desalocada. Para religar: AZURE_CONFIG_DIR=$AZURE_CONFIG_DIR az vm start -g $GRUPO -n $VM"
