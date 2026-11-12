#!/usr/bin/env bash
# Inicia a calibração na VM, numa sessão tmux (sobrevive à desconexão). Uso: ./rodar.sh REDE COBERTURA WORKERS [opções do calibrar.py]
set -euo pipefail
source "$(dirname "$0")/config.sh"
REDE="$1"; COB="${2:-all}"; W="${3:-2}"; EXTRA="${*:4}"  # opções extras do calibrar.py, ex.: --M 8 --limite-min 60
ssh_vm "tmux new-session -d -s $REDE 'HEDONIC_NETWORKS_DIR=\$HOME/dados /usr/bin/time -v venv/bin/python calibrar.py --rede $REDE --cobertura $COB --workers $W $EXTRA --saida \$HOME/resultados 2>&1 | tee -a \$HOME/$REDE.log'"
echo "rodando na VM (tmux '$REDE'). Acompanhe: ./acompanhar.sh $REDE"
