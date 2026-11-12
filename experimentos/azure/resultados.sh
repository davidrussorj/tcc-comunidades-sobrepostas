#!/usr/bin/env bash
# Tabela das avaliações da calibração já concluídas na VM. Uso: ./resultados.sh REDE [COBERTURA]
set -euo pipefail
source "$(dirname "$0")/config.sh"
REDE="$1"; COB="${2:-all}"
ssh_vm "venv/bin/python - $REDE $COB" <<'PY'
import json, sys, glob, time
rede, cob = sys.argv[1], sys.argv[2]
arqs = glob.glob(f"resultados/{rede}/calibracao_{cob}_M*.jsonl")
linhas = [json.loads(l) for a in arqs for l in open(a) if l.strip()]
print(f"{rede} / gabarito {cob}: {len(linhas)} avaliações concluídas  ({time.strftime('%H:%M')} na VM)")
if linhas:
    print(f"{'M':>4} {'gamma':>11} {'sem':>3} {'F1':>7} {'comunidades':>12} {'pert./vért.':>11} {'tempo':>9}")
    for r in sorted(linhas, key=lambda r: (str(r['M']), r['gamma'], r['seed'])):
        M = 'n' if isinstance(r['M'], int) and r['M'] > 10**5 else r['M']
        if r.get('f1') is None:
            print(f"{M:>4} {r['gamma']:>11.4g} {r['seed']:>3} {'—':>7} {r.get('status','sem F1'):>24} {r['segundos_deteccao']/60:>7.1f}min")
            continue
        print(f"{M:>4} {r['gamma']:>11.4g} {r['seed']:>3} {r['f1']:>7.4f} {r['comunidades']:>12,} {r['pertinencias_media']:>11.2f} {r['segundos_deteccao']/60:>7.1f}min")
    ok = [r for r in linhas if r.get('f1') is not None]
    if ok:
        m = max(ok, key=lambda r: r['f1'])
        print(f"melhor até agora: γ={m['gamma']:.4g} (M={m['M']}, semente {m['seed']}), F1={m['f1']:.4f}")
for a in glob.glob(f"resultados/{rede}/calibracao_{cob}_M*_resumo.json"):
    print("RESUMO FINAL:", open(a).read())
PY
ssh_vm "tmux ls 2>/dev/null | sed 's/^/sessão ativa: /' || echo 'nenhuma sessão rodando'"
