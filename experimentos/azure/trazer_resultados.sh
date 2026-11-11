#!/usr/bin/env bash
# Copia os resultados da VM para ~/communities/runs/azure/ (sem os caches grandes de arestas).
set -euo pipefail
source "$(dirname "$0")/config.sh"
DEST="$HOME/communities/runs/azure"; mkdir -p "$DEST"
rsync -av -e "ssh -i $CHAVE" --exclude 'cache/*.npy' --exclude 'cache/*.npz' "$USUARIO@$(ip_da_vm):resultados/" "$DEST/"
rsync -av -e "ssh -i $CHAVE" "$USUARIO@$(ip_da_vm):*.log" "$DEST/"
