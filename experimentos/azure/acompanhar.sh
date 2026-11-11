#!/usr/bin/env bash
# Últimas linhas do log da VM e uso de memória. Uso: ./acompanhar.sh REDE
set -euo pipefail
source "$(dirname "$0")/config.sh"
ssh_vm "tail -n 15 \$HOME/$1.log; free -g | head -2; tmux ls 2>/dev/null || echo '(nenhuma sessão tmux)'"
