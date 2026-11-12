#!/usr/bin/env python3
"""Calibra a resolução γ do hedonic na rede inteira contra um gabarito do SNAP (protocolo do artigo, Ap. F).

1. Varredura: 11 valores de γ em escala log sobre [1e-6, 0.5] (razão ~3,7) e uma sonda em γ = 0,999,
   todos com a semente 0 e sem teto de pertinências (M = n), espaço de ação aberto, início em singletons.
2. Expansão: enquanto o melhor γ estiver numa ponta da grade, acrescenta um passo além dela.
3. Refinamento: em cada rodada, avalia em paralelo pontos igualmente espaçados em log γ entre os vizinhos
   do melhor, até o intervalo ficar mais estreito que 10% (o artigo usa razão áurea; aqui a busca é em
   grade paralela, com o mesmo critério de parada).
4. Fração mais simples: se a fração de menor denominador dentro do intervalo final tiver F1 a no máximo
   δ = 0,002 do melhor, ela é a escolhida (como no artigo).
5. Confirmação com as sementes 0 a 4; registra mediana, desvio e amplitude (o artigo faz uma checagem
   extra quando a amplitude passa de 5δ; aqui ela só é sinalizada).

Cada avaliação vai para um registro JSONL; rodar de novo reaproveita o que já terminou.
O F1 é o simétrico por melhor correspondência (pontuacao.py, conferido contra hedonic.metrics).

Uso:
  python calibrar.py --rede orkut --cobertura all --workers 4
"""

from __future__ import annotations

import argparse
import json
import math
import os
import random
import time

from fractions import Fraction
from pathlib import Path

import numpy as np

import avaliar_referencia as ar
import pontuacao as pt
import rede_completa as rc

DELTA = 0.002
ESTADO: dict = {}  # herdado pelos processos filhos (fork): arestas (mmap), referência, universo


def avaliar(gamma: float, seed: int) -> dict:
    """Uma detecção + pontuação. Roda num processo filho; usa ESTADO herdado do pai."""
    import hedonic._core as core

    e = ESTADO
    rss0 = rc.pico_rss_gb()
    t0 = time.perf_counter()
    linhas, n_com, qualidade = core.cover(e["n"], e["arestas"], random.Random(seed), max_memberships=e["M"],
                                          resolution=gamma, allow_isolation=e["isolamento"])
    t_det = time.perf_counter() - t0
    k = np.fromiter((len(r) for r in linhas), dtype=np.int64, count=e["n"])
    inicio = np.concatenate([[0], np.cumsum(k)])
    rotulos = np.fromiter((c for r in linhas for c in r), dtype=np.int64, count=int(inicio[-1]))
    del linhas
    t1 = time.perf_counter()
    pred = pt.restringir(*pt.cobertura_de_linhas(inicio, rotulos), e["universo"])
    s = pt.f1_simetrico(pred, e["ref"], e["n"])
    return {
        "gamma": gamma, "seed": seed, "M": e["M"], "allow_isolation": e["isolamento"],
        "f1": s["f1"], "f1_det_ref": s["f1_detectada_para_referencia"],
        "f1_ref_det": s["f1_referencia_para_detectada"], "comunidades": int(n_com), "qualidade": qualidade,
        "pertinencias_media": float(k.mean()), "pertinencias_max": int(k.max()),
        "fracao_sobrepostos": float((k > 1).mean()),
        "segundos_deteccao": t_det, "segundos_pontuacao": time.perf_counter() - t1,
        "pico_rss_gb": rc.pico_rss_gb(), "pico_rss_gb_inicio": rss0, "pid": os.getpid(),
        "quando": time.strftime("%Y-%m-%d %H:%M:%S"),
    }


class Registro:
    """Registro JSONL das avaliações, chaveado por (γ, semente, M, isolamento)."""

    def __init__(self, caminho: Path):
        self.caminho, self.dados = caminho, {}
        if caminho.exists():
            for linha in caminho.read_text().splitlines():
                if linha.strip():
                    r = json.loads(linha)
                    self.dados[self.chave(r["gamma"], r["seed"], r["M"], r["allow_isolation"])] = r

    @staticmethod
    def chave(gamma, seed, M, iso):
        return (f"{gamma:.12g}", int(seed), int(M), bool(iso))

    def get(self, gamma, seed):
        return self.dados.get(self.chave(gamma, seed, ESTADO["M"], ESTADO["isolamento"]))

    def add(self, r):
        self.dados[self.chave(r["gamma"], r["seed"], r["M"], r["allow_isolation"])] = r
        with self.caminho.open("a") as fh:
            fh.write(json.dumps(r) + "\n")


def _filho(gamma: float, seed: int, caminho: str) -> None:
    """Processo de uma avaliação: grava o registro em JSON (o pai lê ao terminar)."""
    r = avaliar(gamma, seed)
    with open(caminho, "w") as fh:
        json.dump(r, fh)


def rodar_lote(pontos: list[tuple[float, int]], reg: Registro, workers: int) -> None:
    """Roda as avaliações que faltam, até `workers` ao mesmo tempo, cada uma num processo próprio.

    Com ESTADO["limite_s"], uma avaliação que passar do limite é encerrada e registrada como
    'tempo_esgotado' (sem F1); a busca segue com as demais.
    """
    import multiprocessing as mp
    import tempfile

    faltam = [(g, s) for g, s in pontos if reg.get(g, s) is None]
    if not faltam:
        return
    limite = ESTADO.get("limite_s")
    rc.log(f"lote: {len(faltam)} avaliações ({workers} em paralelo"
           f"{f', limite {limite / 60:.1f} min' if limite else ''}): " + ", ".join(f"γ={g:.4g}/s{s}" for g, s in faltam))
    ctx = mp.get_context("fork")
    fila, ativos = list(faltam), {}
    while fila or ativos:
        while fila and len(ativos) < workers:
            g, s = fila.pop(0)
            fd, caminho = tempfile.mkstemp(suffix=".json")
            os.close(fd)
            p = ctx.Process(target=_filho, args=(g, s, caminho))
            p.start()
            ativos[p] = (g, s, time.time(), caminho)
        time.sleep(1)
        for p, (g, s, t0, caminho) in list(ativos.items()):
            if p.is_alive() and not (limite and time.time() - t0 > limite):
                continue
            if p.is_alive():  # passou do limite
                p.kill()
                p.join()
                r = {"gamma": g, "seed": s, "M": ESTADO["M"], "allow_isolation": ESTADO["isolamento"],
                     "status": "tempo_esgotado", "f1": None, "segundos_deteccao": time.time() - t0,
                     "limite_s": limite, "quando": time.strftime("%Y-%m-%d %H:%M:%S")}
                rc.log(f"γ={g:.6g} s{s}: TEMPO ESGOTADO ({limite / 60:.1f} min), registrado sem F1")
            else:
                p.join()
                try:
                    with open(caminho) as fh:
                        r = json.load(fh)
                    r["status"] = "ok"
                    rc.log(f"γ={r['gamma']:.6g} s{r['seed']}: F1={r['f1']:.4f}, {r['comunidades']:,} comunidades, "
                           f"{r['pertinencias_media']:.2f} pert./vértice, detecção {r['segundos_deteccao']:.0f} s")
                except (OSError, ValueError):
                    r = {"gamma": g, "seed": s, "M": ESTADO["M"], "allow_isolation": ESTADO["isolamento"],
                         "status": f"falhou (código {p.exitcode})", "f1": None, "segundos_deteccao": time.time() - t0,
                         "quando": time.strftime("%Y-%m-%d %H:%M:%S")}
                    rc.log(f"γ={g:.6g} s{s}: FALHOU (código de saída {p.exitcode})")
            reg.add(r)
            os.unlink(caminho)
            del ativos[p]


def f1_de(reg: Registro, gamma: float, seed: int = 0) -> float:
    """F1 da avaliação; -1 quando ela não terminou (tempo esgotado ou falha), para nunca ser escolhida."""
    f = reg.get(gamma, seed)["f1"]
    return -1.0 if f is None else f


def fracao_mais_simples(lo: float, hi: float) -> Fraction:
    """A fração de menor denominador em [lo, hi]: a mesma função da calibração do pacote (e do artigo)."""
    from hedonic.experiments.overlapping.calibration_search import simplest_rational
    return simplest_rational(lo, hi)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rede", required=True, choices=sorted(rc.REDES))
    ap.add_argument("--cobertura", default="all", choices=["all", "top5000"])
    ap.add_argument("--M", type=int, default=0, help="teto de pertinências; 0 = sem teto (M = n), como no artigo")
    ap.add_argument("--sem-isolamento", action="store_true")
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--pontos-refino", type=int, default=0, help="pontos por rodada de refinamento (padrão: workers, mín. 3)")
    ap.add_argument("--sementes-confirmacao", default="0,1,2,3,4")
    ap.add_argument("--limite-min", type=float, default=0, help="tempo-limite por avaliação, em minutos (0 = sem limite)")
    ap.add_argument("--saida", type=Path, default=Path.home() / "communities" / "runs" / "rede-completa")
    a = ap.parse_args()

    base = a.saida / a.rede
    base.mkdir(parents=True, exist_ok=True)
    arestas, info = rc.preparar(a.rede, rc.DADOS / rc.REDES[a.rede], base / "cache", checar_duplicadas=True)
    del arestas  # reabre por mmap: as páginas ficam no cache do sistema, compartilhadas pelos filhos
    ESTADO["arestas"] = np.load(base / "cache" / f"{a.rede}.arestas.npy", mmap_mode="r")
    n = ESTADO["n"] = info["n"]
    ESTADO["M"] = n if a.M == 0 else a.M
    ESTADO["isolamento"] = not a.sem_isolamento
    ESTADO["limite_s"] = a.limite_min * 60 if a.limite_min > 0 else None
    ids = ar.ids_originais(a.rede, base)
    para_novo = np.full(int(ids.max()) + 1, -1, dtype=np.int64)
    para_novo[ids] = np.arange(len(ids))
    t0 = time.perf_counter()
    ref = ESTADO["ref"] = pt.ler_referencia(rc.DADOS / ar.REFERENCIAS[(a.rede, a.cobertura)], para_novo,
                                            cache=base / "cache" / f"{a.rede}.ref_{a.cobertura}.npz")
    universo = np.zeros(n, dtype=bool)
    universo[ref[1]] = True
    ESTADO["universo"] = universo
    rc.log(f"referência {a.cobertura}: {len(ref[0]) - 1:,} comunidades, {int(universo.sum()):,} vértices "
           f"({time.perf_counter() - t0:.0f} s); M={'sem teto' if a.M == 0 else a.M}")
    tag = f"calibracao_{a.cobertura}_M{'n' if a.M == 0 else a.M}{'' if ESTADO['isolamento'] else '_fixo'}"
    reg = Registro(base / f"{tag}.jsonl")

    # 1. varredura
    grade = list(np.geomspace(1e-6, 0.5, 11))
    razao = grade[1] / grade[0]
    rodar_lote([(g, 0) for g in grade] + [(0.999, 0)], reg, a.workers)
    # 2. expansão
    while True:
        melhor = max(grade, key=lambda g: f1_de(reg, g))
        if melhor == grade[0] and grade[0] / razao > 1e-12:
            grade.insert(0, grade[0] / razao)
        elif melhor == grade[-1] and grade[-1] * razao < 0.999:
            grade.append(grade[-1] * razao)
        else:
            break
        rodar_lote([(grade[0], 0), (grade[-1], 0)], reg, a.workers)
    # A sonda γ = 0,999 (regime de cliques) entra como ponta direita da grade: se ela vencer o interior,
    # o refino é feito entre o último ponto da grade e 0,999. No artigo ela nunca venceu (Ap. F); no Orkut
    # inteiro venceu, e sem isto o refino ignoraria a região do melhor F1.
    sonda_venceu = f1_de(reg, 0.999) > max(f1_de(reg, g) for g in grade)
    if grade[-1] < 0.999:
        grade.append(0.999)
    melhor = max(grade, key=lambda g: f1_de(reg, g))
    # 3. refinamento em grade paralela
    i = grade.index(melhor)
    lo, hi = grade[max(i - 1, 0)], grade[min(i + 1, len(grade) - 1)]
    pontos = max(3, a.pontos_refino or a.workers)
    avaliados = set(grade)
    while hi / lo > 1.10:
        novos = [float(x) for x in np.geomspace(lo, hi, pontos + 2)[1:-1]]
        rodar_lote([(g, 0) for g in novos], reg, a.workers)
        avaliados.update(novos)
        candidatos = sorted(g for g in avaliados if lo <= g <= hi)
        melhor = max(candidatos, key=lambda g: f1_de(reg, g))
        j = candidatos.index(melhor)
        lo, hi = candidatos[max(j - 1, 0)], candidatos[min(j + 1, len(candidatos) - 1)]
    # 4. fração mais simples
    simples = fracao_mais_simples(lo, hi)
    rodar_lote([(float(simples), 0)], reg, a.workers)
    escolhido = float(simples) if f1_de(reg, float(simples)) >= f1_de(reg, melhor) - DELTA else melhor
    # 5. confirmação
    sementes = [int(s) for s in a.sementes_confirmacao.split(",")]
    rodar_lote([(escolhido, s) for s in sementes], reg, a.workers)
    f1s = [f for f in (f1_de(reg, escolhido, s) for s in sementes) if f >= 0] or [float("nan")]
    sem_f1 = sorted(f"{g:.4g}/s{s}" for (gs, s, _, _), r in reg.dados.items() if r.get("f1") is None
                    for g in [float(gs)])
    resumo = {
        "rede": a.rede, "cobertura": a.cobertura, "M": "sem teto" if a.M == 0 else a.M,
        "allow_isolation": ESTADO["isolamento"], "n": n, "m": info["m"],
        "limite_min_por_avaliacao": a.limite_min or None, "avaliacoes_sem_f1": sem_f1,
        "gamma_escolhido": escolhido, "fracao_simples": str(simples), "intervalo_final": [lo, hi],
        "f1_semente0": f1_de(reg, escolhido), "f1_mediana": float(np.median(f1s)),
        "f1_desvio": float(np.std(f1s)), "f1_amplitude": float(max(f1s) - min(f1s)),
        "amplitude_acima_de_5delta": bool(max(f1s) - min(f1s) > 5 * DELTA),
        "melhor_da_varredura": {f"{g:.4g}": round(f1_de(reg, g), 4) for g in sorted(grade)},
        "sonda_0999_venceu_a_grade": sonda_venceu,
        "avaliacoes": len(reg.dados), "quando": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    (base / f"{tag}_resumo.json").write_text(json.dumps(resumo, indent=2))
    rc.log("RESUMO " + json.dumps(resumo))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
