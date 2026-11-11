#!/usr/bin/env bash
# APAGA a VM, o disco e tudo do grupo. Traga os resultados antes (trazer_resultados.sh).
set -euo pipefail
source "$(dirname "$0")/config.sh"
read -r -p "Apagar o grupo '$GRUPO' e TUDO dentro dele? Digite 'apagar': " r
[ "$r" = "apagar" ] && az group delete -n "$GRUPO" --yes && echo "apagado."
