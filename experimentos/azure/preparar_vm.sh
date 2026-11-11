#!/usr/bin/env bash
# Prepara a VM: pacotes, hedonic 2.0.0, scripts do TCC e dados do SNAP. Roda DAQUI (usa ssh).
set -euo pipefail
source "$(dirname "$0")/config.sh"
AQUI="$(cd "$(dirname "$0")/.." && pwd)"
scp -i "$CHAVE" -o StrictHostKeyChecking=accept-new "$AQUI"/{rede_completa,avaliar_referencia,pontuacao,calibrar}.py "$USUARIO@$(ip_da_vm):~/"
ssh_vm bash -s -- "$HEDONIC_COMMIT" <<'REMOTO'
set -euo pipefail
COMMIT="$1"
sudo apt-get update -q && sudo apt-get install -yq python3-venv python3-dev build-essential git tmux wget time
[ -d hedonic ] || git clone -q https://github.com/lucaslopes/hedonic.git
cd hedonic && git checkout -q "$COMMIT" && cd ..
[ -d venv ] || python3 -m venv venv
venv/bin/pip install -q --upgrade pip
venv/bin/pip install -q -e "hedonic[cli]"
venv/bin/python -c "import hedonic, hedonic._core; print('hedonic ok', hedonic.__file__)"
mkdir -p dados/Orkut dados/Friendster
cd dados
S=https://snap.stanford.edu/data/bigdata/communities
for f in Orkut/com-orkut.ungraph.txt.gz Orkut/com-orkut.all.cmty.txt.gz Orkut/com-orkut.top5000.cmty.txt.gz; do
  [ -s "$f" ] || wget -q -O "$f" "$S/$(basename "$f")"
done
ls -la Orkut
# Friendster (9,4 GB) em segundo plano: o Orkut já pode rodar enquanto baixa. Progresso em ~/download_friendster.log
nohup bash -c "for f in com-friendster.all.cmty.txt.gz com-friendster.top5000.cmty.txt.gz com-friendster.ungraph.txt.gz; do
  [ -s Friendster/\$f ] || wget -q -O Friendster/\$f.parcial $S/\$f && mv Friendster/\$f.parcial Friendster/\$f; done; echo FIM" \
  > ~/download_friendster.log 2>&1 &
echo "download do Friendster iniciado em segundo plano"
REMOTO
echo "pronto. Exemplo: ./rodar.sh orkut all 6"
