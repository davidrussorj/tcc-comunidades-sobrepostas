#!/usr/bin/env python3
"""Compara as coberturas de rede_completa.py com as comunidades de referência do SNAP.

Protocolo do artigo do grupo (Seção 2.2 e Apêndice C): comunidades de referência
com pelo menos três vértices, sem duplicatas; a cobertura detectada é restrita
aos vértices da referência (hedonic.metrics.restrict_cover); as duas são
renumeradas para esse conjunto de vértices. Métricas: F1 simétrico por melhor
correspondência, ONMI (LFK) e Omega amostrado (10^5 pares), mais estatísticas.

Uso:
  python avaliar_referencia.py --rede orkut --cobertura top5000
"""

from __future__ import annotations

import argparse
import gzip
import json
import time
from pathlib import Path

import numpy as np

import rede_completa as rc

REFERENCIAS = {
    ("orkut", "top5000"): "Orkut/com-orkut.top5000.cmty.txt.gz",
    ("orkut", "all"): "Orkut/com-orkut.all.cmty.txt.gz",
    ("friendster", "top5000"): "Friendster/com-friendster.top5000.cmty.txt.gz",
    ("friendster", "all"): "Friendster/com-friendster.all.cmty.txt.gz",
    ("dblp", "top5000"): "DBLP/com-dblp.top5000.cmty.txt.gz",
    ("dblp", "all"): "DBLP/com-dblp.all.cmty.txt.gz",
}


def ids_originais(nome: str, base: Path) -> np.ndarray:
    """Novo id -> id original do SNAP; recalcula a partir das arestas se o cache não tiver."""
    arq = base / "cache" / f"{nome}.ids_originais.npy"
    if arq.exists():
        return np.load(arq)
    info = json.loads((base / "cache" / f"{nome}.info.json").read_text())
    pular, _, m = rc.cabecalho(Path(info["arquivo"]))
    arestas = rc.ler_arestas(Path(info["arquivo"]), pular, m)
    presente = np.zeros(int(arestas.max()) + 1, dtype=bool)
    presente[arestas[:, 0]] = True
    presente[arestas[:, 1]] = True
    ids = np.flatnonzero(presente)
    np.save(arq, ids)
    return ids


def ler_referencia(caminho: Path, para_novo: dict[int, int] | np.ndarray) -> list[list[int]]:
    """Comunidades com >= 3 vértices, em ids novos, sem duplicatas (como o artigo)."""
    vistas, comunidades = set(), []
    with gzip.open(caminho, "rt") as fh:
        for linha in fh:
            if not linha.strip() or linha.startswith("#"):
                continue
            membros = sorted({int(para_novo[int(x)]) for x in linha.split()})
            if len(membros) >= 3:
                chave = tuple(membros)
                if chave not in vistas:
                    vistas.add(chave)
                    comunidades.append(membros)
    return comunidades


def ler_cobertura(npz: Path) -> list[list[int]]:
    z = np.load(npz)
    inicio, rotulos = z["inicio"], z["rotulos"]
    por_rotulo: dict[int, list[int]] = {}
    for v in range(len(inicio) - 1):
        for c in rotulos[inicio[v]:inicio[v + 1]]:
            por_rotulo.setdefault(int(c), []).append(v)
    return list(por_rotulo.values())


def main() -> int:
    from hedonic.metrics import (evaluate_cover, overlapping_normalized_mutual_information_lfk,
                                 restrict_cover)

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rede", required=True)
    ap.add_argument("--cobertura", default="top5000", choices=["top5000", "all"])
    ap.add_argument("--execucoes", nargs="*", help="arquivos .npz (padrão: todos da rede)")
    ap.add_argument("--saida", type=Path, default=Path.home() / "communities" / "runs" / "rede-completa")
    a = ap.parse_args()

    base = a.saida / a.rede
    ids = ids_originais(a.rede, base)
    para_novo = np.full(int(ids.max()) + 1, -1, dtype=np.int64)
    para_novo[ids] = np.arange(len(ids))
    t0 = time.perf_counter()
    ref = ler_referencia(rc.DADOS / REFERENCIAS[(a.rede, a.cobertura)], para_novo)
    if any(min(c) < 0 for c in ref):
        raise SystemExit("a referência tem vértices fora da rede")
    universo = sorted({v for c in ref for v in c})
    local = {v: i for i, v in enumerate(universo)}
    ref_local = [[local[v] for v in c] for c in ref]
    rc.log(f"referência {a.cobertura}: {len(ref):,} comunidades, {len(universo):,} vértices "
           f"({time.perf_counter() - t0:.1f} s)")

    execucoes = [Path(p) for p in a.execucoes] if a.execucoes else sorted(base.glob(f"{a.rede}_M*.npz"))
    resultados = []
    for npz in execucoes:
        t1 = time.perf_counter()
        cob = restrict_cover(ler_cobertura(npz), ref)
        cob_local = [[local[v] for v in c] for c in cob]
        s = evaluate_cover(cob_local, ref_local, len(universo), compute_omega=True,
                           omega_sample_size=100_000, omega_seed=0)
        onmi = overlapping_normalized_mutual_information_lfk(cob_local, ref_local, n_vertices=len(universo))
        r = {"execucao": npz.name, "referencia": a.cobertura, "vertices_avaliados": len(universo),
             "comunidades_referencia": len(ref), "comunidades_detectadas_restritas": len(cob_local),
             "f1_simetrico": s["f1"], "onmi_lfk": onmi, "omega": s.get("omega"),
             "f1_um_para_um": s.get("one_to_one_f1", s.get("matching_f1")),
             "node_micro_f1": s.get("node_micro_f1"), "segundos": time.perf_counter() - t1}
        rc.log(json.dumps(r))
        resultados.append(r)
    (base / f"avaliacao_{a.cobertura}.json").write_text(json.dumps(resultados, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
