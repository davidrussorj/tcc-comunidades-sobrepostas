#!/usr/bin/env python3
"""Detecção de comunidades (hedonic 2.0) numa rede SNAP inteira, sem subgrafo.

Lê a lista de arestas do SNAP (gzip) direto para um vetor numpy int64, renumera
os vértices para 0..n-1, chama o núcleo C do hedonic sem passar pelo igraph
(hedonic._core.partition / hedonic._core.cover) e, ao final, roda o verificador
independente do pacote (hedonic._core._verify_partition / _verify_cover), que
recalcula todos os desvios de todos os vértices com limites certificados.

Uso:
  python rede_completa.py --rede orkut --M 1 2 --seed 0
  python rede_completa.py --edges caminho/com-x.ungraph.txt.gz --nome x --M 2

Saída em --saida/<nome>/: arestas renumeradas em cache (.npy), e por execução
um JSON com parâmetros, tempos, memória, estatísticas e o veredito do
verificador, mais as pertinências em .npz.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import platform
import random
import resource
import sys
import time
from pathlib import Path

import numpy as np

REDES = {
    "dblp": "DBLP/com-dblp.ungraph.txt.gz",
    "amazon": "Amazon/com-amazon.ungraph.txt.gz",
    "youtube": "Youtube/com-youtube.ungraph.txt.gz",
    "livejournal": "LiveJournal/com-lj.ungraph.txt.gz",
    "orkut": "Orkut/com-orkut.ungraph.txt.gz",
    "friendster": "Friendster/com-friendster.ungraph.txt.gz",
}
DADOS = Path(os.environ.get("HEDONIC_NETWORKS_DIR", Path.home() / "communities" / "datasets"))


def pico_rss_gb() -> float:
    """Pico de memória residente do processo até agora (Linux: ru_maxrss em KiB)."""
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024**2


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg} (pico RSS {pico_rss_gb():.2f} GB)", flush=True)


# --------------------------------------------------------------------------- leitura
def cabecalho(caminho: Path) -> tuple[int, int, int]:
    """Linhas de comentário iniciais e os totais 'Nodes:'/'Edges:' declarados pelo SNAP."""
    pular, n, m = 0, -1, -1
    with gzip.open(caminho, "rt") as fh:
        for linha in fh:
            if not linha.startswith("#"):
                break
            pular += 1
            if "Nodes:" in linha:
                partes = linha.replace(":", " ").split()
                n = int(partes[partes.index("Nodes") + 1])
                m = int(partes[partes.index("Edges") + 1])
    return pular, n, m


def ler_arestas(caminho: Path, pular: int, m_declarado: int) -> np.ndarray:
    """Arestas (m, 2) int64 com os ids originais, lidas em blocos (pyarrow, multithread)."""
    import pyarrow as pa
    import pyarrow.csv as pacsv

    leitor = pacsv.open_csv(
        pa.input_stream(str(caminho), compression="gzip"),
        read_options=pacsv.ReadOptions(skip_rows=pular, column_names=["u", "v"], block_size=1 << 26),
        parse_options=pacsv.ParseOptions(delimiter="\t"),
        convert_options=pacsv.ConvertOptions(column_types={"u": pa.int64(), "v": pa.int64()}),
    )
    capacidade = m_declarado if m_declarado > 0 else 1 << 20
    arestas = np.empty((capacidade, 2), dtype=np.int64)
    k = 0
    for lote in leitor:
        t = lote.num_rows
        if k + t > arestas.shape[0]:  # o cabeçalho subestimou: cresce
            arestas = np.resize(arestas, (max(2 * arestas.shape[0], k + t), 2))
        arestas[k:k + t, 0] = lote.column(0).to_numpy()
        arestas[k:k + t, 1] = lote.column(1).to_numpy()
        k += t
    return arestas[:k]


def preparar(nome: str, caminho: Path, cache: Path, checar_duplicadas: bool) -> tuple[np.ndarray, dict]:
    """Arestas renumeradas 0..n-1, sem laços, com um relatório da limpeza. Usa o cache se existir."""
    arq_arestas, arq_info = cache / f"{nome}.arestas.npy", cache / f"{nome}.info.json"
    if arq_arestas.exists() and arq_info.exists():
        info = json.loads(arq_info.read_text())
        log(f"cache: {arq_arestas}")
        return np.load(arq_arestas, mmap_mode="r"), info

    t0 = time.perf_counter()
    pular, n_decl, m_decl = cabecalho(caminho)
    arestas = ler_arestas(caminho, pular, m_decl)
    t_leitura = time.perf_counter() - t0
    log(f"lidas {len(arestas):,} arestas em {t_leitura:.1f} s (declaradas: {m_decl:,})")

    # renumeração: ids originais -> 0..n-1 na ordem crescente do id
    t1 = time.perf_counter()
    maior = int(arestas.max())
    presente = np.zeros(maior + 1, dtype=bool)
    presente[arestas[:, 0]] = True
    presente[arestas[:, 1]] = True
    novo_id = np.cumsum(presente, dtype=np.int64) - 1
    n = int(presente.sum())
    cache.mkdir(parents=True, exist_ok=True)
    np.save(cache / f"{nome}.ids_originais.npy", np.flatnonzero(presente))  # novo id i -> id original do SNAP
    passo = 1 << 25
    for i in range(0, len(arestas), passo):  # no lugar, em blocos: sem uma segunda cópia inteira
        arestas[i:i + passo] = novo_id[arestas[i:i + passo]]
    del presente, novo_id

    lacos = int(np.count_nonzero(arestas[:, 0] == arestas[:, 1]))
    if lacos:
        arestas = arestas[arestas[:, 0] != arestas[:, 1]]
    invertidas = int(np.count_nonzero(arestas[:, 0] > arestas[:, 1]))
    duplicadas = None
    if checar_duplicadas:  # pares não ordenados repetidos (u,v) e (v,u) ou repetidos
        chave = np.empty(len(arestas), dtype=np.int64)  # min*n + max, calculada em blocos (sem cópias inteiras)
        for i in range(0, len(arestas), passo):
            u, v = arestas[i:i + passo, 0], arestas[i:i + passo, 1]
            chave[i:i + passo] = np.minimum(u, v) * n + np.maximum(u, v)
        chave.sort()
        duplicadas = int(np.count_nonzero(chave[1:] == chave[:-1]))
        del chave
    t_limpeza = time.perf_counter() - t1
    info = {
        "arquivo": str(caminho), "sha256_arquivo": None,
        "n_declarado": n_decl, "m_declarado": m_decl, "n": n, "m": int(len(arestas)),
        "maior_id_original": maior, "lacos_removidos": lacos,
        "arestas_com_u_maior_que_v": invertidas, "pares_duplicados": duplicadas,
        "segundos_leitura": t_leitura, "segundos_renumeracao_e_checagens": t_limpeza,
    }
    log(f"n={n:,} m={len(arestas):,} lacos={lacos} duplicadas={duplicadas} ({t_limpeza:.1f} s)")
    cache.mkdir(parents=True, exist_ok=True)
    arestas = np.ascontiguousarray(arestas)
    np.save(arq_arestas, arestas)
    arq_info.write_text(json.dumps(info, indent=2))
    return arestas, info


# --------------------------------------------------------------------------- execução
def estatisticas(linhas: list[list[int]], n: int) -> dict:
    k = np.fromiter((len(r) for r in linhas), dtype=np.int64, count=n)
    rotulos = np.fromiter((c for r in linhas for c in r), dtype=np.int64, count=int(k.sum()))
    tamanhos = np.bincount(rotulos)
    tamanhos = tamanhos[tamanhos > 0]
    return {
        "comunidades": int(len(tamanhos)),
        "pertinencias_media": float(k.mean()), "pertinencias_max": int(k.max()),
        "fracao_vertices_sobrepostos": float((k > 1).mean()),
        "tamanho_mediana": float(np.median(tamanhos)), "tamanho_max": int(tamanhos.max()),
        "fracao_comunidades_unitarias": float((tamanhos == 1).mean()),
    }


def salvar_pertinencias(caminho: Path, linhas: list[list[int]]) -> None:
    k = np.fromiter((len(r) for r in linhas), dtype=np.int64, count=len(linhas))
    inicio = np.concatenate([[0], np.cumsum(k)])
    rotulos = np.fromiter((c for r in linhas for c in r), dtype=np.int64, count=int(inicio[-1]))
    np.savez_compressed(caminho, inicio=inicio, rotulos=rotulos)


def rodar(nome: str, arestas: np.ndarray, info: dict, M: int, gamma: float | None, seed: int,
          isolamento: bool, verificar: bool, saida: Path) -> dict:
    import hedonic
    import hedonic._core as core

    n, m = info["n"], info["m"]
    plano = arestas if arestas.flags["C_CONTIGUOUS"] and isinstance(arestas, np.ndarray) else np.ascontiguousarray(arestas)
    if gamma is None:  # padrão do pacote: densidade ponderada = W / (n(n-1)/2)
        gamma = m / (n * (n - 1) / 2)
    rng = random.Random(seed)
    log(f"{nome}: M={M} gamma={gamma:.6g} seed={seed} isolamento={isolamento}")
    rss0 = pico_rss_gb()
    t0 = time.perf_counter()
    if M == 1:
        pert, n_com, qualidade = core.partition(n, plano, rng, resolution=gamma, allow_isolation=isolamento)
        linhas = [[int(c)] for c in pert]
    else:
        linhas, n_com, qualidade = core.cover(n, plano, rng, max_memberships=M, resolution=gamma,
                                              allow_isolation=isolamento)
    t_det = time.perf_counter() - t0
    log(f"detecção: {t_det:.1f} s, {n_com:,} comunidades, qualidade {qualidade:.6f}")

    veredito, t_ver = None, None
    if verificar:
        t1 = time.perf_counter()
        if M == 1:
            veredito = core._verify_partition(n, plano, [r[0] for r in linhas], resolution=gamma,
                                              allow_isolation=isolamento)
        else:
            veredito = core._verify_cover(n, plano, [sorted(r) for r in linhas], M, resolution=gamma,
                                          allow_isolation=isolamento)
        t_ver = time.perf_counter() - t1
        log(f"verificador: {veredito} ({t_ver:.1f} s)")

    est = estatisticas(linhas, n)
    tag = f"{nome}_M{M}_g{gamma:.6g}_s{seed}{'_iso' if isolamento else ''}"
    salvar_pertinencias(saida / f"{tag}.npz", linhas)
    registro = {
        "rede": nome, "n": n, "m": m, "M": M, "gamma": gamma, "seed": seed, "allow_isolation": isolamento,
        "inicio": "singletons (padrao do nucleo)", "comunidades_nucleo": int(n_com), "qualidade": qualidade,
        "segundos_deteccao": t_det, "segundos_verificador": t_ver, "verificador": veredito,
        "pico_rss_gb_antes": rss0, "pico_rss_gb_depois": pico_rss_gb(), **est,
        "ambiente": {
            "hedonic": getattr(hedonic, "__version__", None) or _versao_hedonic(),
            "nucleo_sha256": _sha_nucleo(), "python": sys.version.split()[0], "numpy": np.__version__,
            "plataforma": platform.platform(), "cpu": platform.processor(), "nucleos": os.cpu_count(),
        },
        "preparacao": info,
        "quando": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    (saida / f"{tag}.json").write_text(json.dumps(registro, indent=2, default=str))
    return registro


def _versao_hedonic() -> str | None:
    try:
        from importlib.metadata import version
        return version("hedonic")
    except Exception:
        return None


def _sha_nucleo() -> str | None:
    try:
        import hedonic._core as core
        return hashlib.sha256(Path(core.__file__).read_bytes()).hexdigest()
    except Exception:
        return None


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rede", choices=sorted(REDES), help="rede SNAP pelo nome (procura em HEDONIC_NETWORKS_DIR)")
    ap.add_argument("--edges", type=Path, help="ou: caminho direto do .ungraph.txt.gz")
    ap.add_argument("--nome", help="nome da rede nos arquivos de saída (padrão: --rede)")
    ap.add_argument("--M", type=int, nargs="+", default=[1, 2], help="tetos de pertinência (1 = partição)")
    ap.add_argument("--gamma", type=float, help="resolução (padrão: densidade da rede, como no pacote)")
    ap.add_argument("--seed", type=int, nargs="+", default=[0])
    ap.add_argument("--sem-isolamento", action="store_true", help="espaço de ação fixo (o artigo usa o aberto)")
    ap.add_argument("--sem-verificador", action="store_true")
    ap.add_argument("--sem-checar-duplicadas", action="store_true")
    ap.add_argument("--saida", type=Path, default=Path.home() / "communities" / "runs" / "rede-completa")
    a = ap.parse_args()

    if not a.rede and not a.edges:
        ap.error("informe --rede ou --edges")
    nome = a.nome or a.rede or a.edges.name.split(".")[0]
    caminho = a.edges or DADOS / REDES[a.rede]
    saida = a.saida / nome
    saida.mkdir(parents=True, exist_ok=True)
    arestas, info = preparar(nome, caminho, saida / "cache", not a.sem_checar_duplicadas)
    for seed in a.seed:
        for M in a.M:
            r = rodar(nome, arestas, info, M, a.gamma, seed, not a.sem_isolamento, not a.sem_verificador, saida)
            print(json.dumps({k: r[k] for k in ("rede", "M", "gamma", "seed", "comunidades", "segundos_deteccao",
                                                "pertinencias_media", "fracao_vertices_sobrepostos",
                                                "verificador", "pico_rss_gb_depois")}, default=str), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
