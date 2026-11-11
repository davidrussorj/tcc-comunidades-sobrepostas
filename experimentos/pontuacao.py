"""F1 simétrico por melhor correspondência, em numpy/scipy, para gabaritos com milhões de comunidades.

Mesmo protocolo do artigo do grupo (Seção 2.2 e Apêndice C) e de hedonic.metrics.evaluate_cover:
referência com comunidades de pelo menos 3 vértices e sem duplicatas; cobertura detectada restrita
aos vértices da referência, sem comunidades vazias nem duplicadas (unitárias mantidas);
F1_sym = (média_i max_j F_ij + média_j max_i F_ij) / 2, com F_ij = 2|A_i ∩ B_j| / (|A_i| + |B_j|).

Uma cobertura é representada por (ptr, membros): a comunidade c tem os vértices membros[ptr[c]:ptr[c+1]].
"""

from __future__ import annotations

import gzip
import hashlib
from pathlib import Path

import numpy as np
import scipy.sparse as sp


def _sem_duplicatas(ptr: np.ndarray, membros: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Remove comunidades com o mesmo conjunto de vértices (membros já ordenados em cada uma)."""
    vistos, manter = set(), []
    for c in range(len(ptr) - 1):
        h = hashlib.blake2b(membros[ptr[c]:ptr[c + 1]].tobytes(), digest_size=16).digest()
        if h not in vistos:
            vistos.add(h)
            manter.append(c)
    if len(manter) == len(ptr) - 1:
        return ptr, membros
    manter = np.asarray(manter, dtype=np.int64)
    tam = np.diff(ptr)[manter]
    novo_ptr = np.concatenate([[0], np.cumsum(tam)])
    novos = np.concatenate([membros[ptr[c]:ptr[c + 1]] for c in manter]) if len(manter) else membros[:0]
    return novo_ptr, novos


def ler_referencia(caminho: Path, para_novo: np.ndarray, cache: Path | None = None) -> tuple[np.ndarray, np.ndarray]:
    """Comunidades do SNAP com >= 3 vértices, em ids novos (0..n-1), ordenadas e sem duplicatas."""
    if cache is not None and cache.exists():
        z = np.load(cache)
        return z["ptr"], z["membros"]
    tamanhos, blocos = [], []
    with gzip.open(caminho, "rt") as fh:
        for linha in fh:
            if linha.startswith("#") or linha.count("\t") + linha.count(" ") < 2:
                continue
            ids = np.unique(np.fromiter(map(int, linha.split()), dtype=np.int64))
            if len(ids) >= 3:
                novos = para_novo[ids]
                if (novos < 0).any():
                    raise ValueError("a referência tem vértices fora da rede")
                novos.sort()
                blocos.append(novos)
                tamanhos.append(len(novos))
    ptr = np.concatenate([[0], np.cumsum(tamanhos, dtype=np.int64)])
    membros = np.concatenate(blocos) if blocos else np.empty(0, dtype=np.int64)
    del blocos
    ptr, membros = _sem_duplicatas(ptr, membros)
    if cache is not None:
        np.savez(cache, ptr=ptr, membros=membros)
    return ptr, membros


def cobertura_de_linhas(inicio: np.ndarray, rotulos: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Converte pertinências por vértice (formato .npz de rede_completa.py) em (ptr, membros)."""
    n = len(inicio) - 1
    verts = np.repeat(np.arange(n, dtype=np.int64), np.diff(inicio))
    ordem = np.lexsort((verts, rotulos))  # por rótulo, depois por vértice
    rot = rotulos[ordem]
    membros = verts[ordem]
    _, contagem = np.unique(rot, return_counts=True)
    ptr = np.concatenate([[0], np.cumsum(contagem)])
    return ptr, membros


def restringir(ptr: np.ndarray, membros: np.ndarray, universo: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Mantém só os vértices do universo (máscara booleana); descarta vazias e duplicatas."""
    dentro = universo[membros]
    comunidade = np.repeat(np.arange(len(ptr) - 1), np.diff(ptr))[dentro]
    membros = membros[dentro]
    tam = np.bincount(comunidade, minlength=len(ptr) - 1)
    tam = tam[tam > 0]
    novo_ptr = np.concatenate([[0], np.cumsum(tam)])
    return _sem_duplicatas(novo_ptr, membros)


def _incidencia(ptr: np.ndarray, membros: np.ndarray, n: int) -> sp.csc_matrix:
    k = len(ptr) - 1
    dados = np.ones(len(membros), dtype=np.int32)
    return sp.csc_matrix((dados, membros, ptr), shape=(n, k))


def f1_simetrico(pred: tuple[np.ndarray, np.ndarray], ref: tuple[np.ndarray, np.ndarray], n: int,
                 max_pares_por_bloco: int = 50_000_000) -> dict:
    """F1 simétrico por melhor correspondência e as duas metades (detectada->referência e o contrário).

    As interseções |A_i ∩ B_j| são calculadas por blocos de comunidades detectadas, cada um com no máximo
    ~max_pares_por_bloco pares (vértice, comunidade de referência), para a memória ficar limitada mesmo com
    gabaritos de milhões de comunidades e coberturas com muitas pertinências por vértice.
    """
    P, R = _incidencia(*pred, n), _incidencia(*ref, n)
    a = np.diff(pred[0]).astype(np.float64)
    b = np.diff(ref[0]).astype(np.float64)
    kp = len(pred[0]) - 1
    k_ref_por_vertice = np.bincount(ref[1], minlength=n)
    peso = np.add.reduceat(k_ref_por_vertice[pred[1]], pred[0][:-1]) if kp else np.zeros(0, dtype=np.int64)
    melhor_pred = np.zeros(kp)
    melhor_ref = np.zeros(len(b))
    pares, i = 0, 0
    while i < kp:  # blocos [i, j) de comunidades detectadas
        acum = np.cumsum(peso[i:])
        j = i + max(1, int(np.searchsorted(acum, max_pares_por_bloco, side="right")))
        inter = (P[:, i:j].T @ R).tocsr()
        inter.sum_duplicates()
        pares += inter.nnz
        if inter.nnz:
            linhas = np.repeat(np.arange(inter.shape[0]), np.diff(inter.indptr))
            f = 2.0 * inter.data / (a[i + linhas] + b[inter.indices])
            F = sp.csr_matrix((f, inter.indices, inter.indptr), shape=inter.shape)
            melhor_pred[i:j] = np.asarray(F.max(axis=1).todense()).ravel()  # 0 quando não intersecta ninguém
            np.maximum(melhor_ref, np.asarray(F.max(axis=0).todense()).ravel(), out=melhor_ref)
        i = j
    return {
        "f1": 0.5 * (melhor_pred.mean() + melhor_ref.mean()),
        "f1_detectada_para_referencia": float(melhor_pred.mean()),
        "f1_referencia_para_detectada": float(melhor_ref.mean()),
        "pares_que_se_intersectam": int(pares),
    }
