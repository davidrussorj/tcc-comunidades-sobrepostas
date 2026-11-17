# Comparação: rascunho do artigo × `hedonic` 2.0.0 (GitHub)

Objetivo 2 do TCC (pedido do orientador em 11/11/2026): comparar o que está no Overleaf com o que está implementado em https://github.com/lucaslopes/hedonic.

- **Artigo:** "From Disjoint to Overlapping Communities with a Participation Budget in the Competitive Potts Model" (L. L. Felipe, K. Avrachenkov, R. Chiesse de Souza, H. T. Mirandola, D. S. Menasché), rascunho exportado do Overleaf em 11/11/2026 (`draft_overlap.pdf`, 32 p.).
- **Código:** `hedonic` 2.0.0, commit `1440ff8` (18/10/2026), núcleo-fonte SHA-256 `ead786fe4cede514…`, núcleo compilado `f504c82c877e…`, python-igraph 1.0.0, Python 3.12.10.
- **Data da comparação:** 11/11/2026.

## Resumo

1. **Modelo, teoria e algoritmo (Seção 3 do artigo): conferem com o código.** Fórmulas, melhor resposta por prefixo, conjunto de candidatos, movimentos certificados, critério de parada e folga são os mesmos. Conferi por leitura do código, por testes numéricos e reproduzindo no núcleo o contraexemplo da estrela do artigo.
2. **Proveniência: o artigo cita versões que não estão no GitHub.** Os resultados de precisão vêm de versões candidatas da 2.0.0 (rc4 a rc10), e os tempos foram remedidos com um `hedonic` 2.1 com **núcleo em Rust**. O GitHub só tem a 2.0.0, com **núcleo em C**. Os registros do artigo e o nosso núcleo têm o mesmo resumo-fonte (`ead786fe…`): os números de precisão e de auditoria são da mesma "classe de resultados" do código público, mas os tempos não são reproduzíveis com ele.
3. **Protocolos experimentais: a fila `hedonic run queue paper` distribuída não reproduz o protocolo descrito no artigo** em cinco pontos (Seção 4 abaixo). O mais importante é a calibração do Hedonic: o artigo busca só γ, sem teto; o código busca γ e M juntos. Isso muda γ⋆, o teto e os números do benchmark.

## 1. Modelo e teoria (Seções 3.1 a 3.5 e 3.7)

| Item | Artigo | Código (2.0.0) | Situação | Como foi conferido |
|---|---|---|---|---|
| Intensidade | f = 1/√k, ‖f‖₂ = 1 (Eq. 1) | idem (`native/README.md`, "The game") | confere | leitura + teste numérico |
| Coeficiente κ | \|σᵢ∩σⱼ\|/√(kᵢkⱼ) ∈ [0,1] (Eq. 2) | idem | confere | teste numérico |
| Potencial | Σ_c [E_c − γ/2 Q_c²]; forma por pares com constante −γ/2 ΣWᵢ² (Eqs. 4–5) | qualidade reportada = potencial/W, com a mesma expressão por comunidades | confere | teste numérico (300 coberturas aleatórias) |
| Ganho e utilidade | g = L − γWᵢRᵢ꜀; U = Σg/√\|S\| (Eqs. 6–7) | idem | confere | teste numérico |
| Potencial exato | ΔU = ΔΦ para qualquer substituição do conjunto (Eq. 8) | o núcleo depende disso para terminar; testes em aritmética exata | confere | teste numérico |
| Melhor resposta | prefixo dos ganhos ordenados (Eq. 10) | idem, com prova no README | confere | força bruta × prefixo (teste numérico) |
| Contraexemplo da estrela (Fig. 5) | arrependimento do centro = 9/(5√3) − 1 | `Game.regrets` devolve 0,03923048; a dinâmica leva o centro a {A,B,C} | **confere** | executado no núcleo |
| Barreira de entrada | (√((k+1)/k) − 1)·A (Eq. 11) | consequência do prefixo | confere | derivação |
| Candidatos esparsos | atuais + vizinhos + 1 vazia (aberta) ou a ativa de menor massa (fixa), para γ ≥ 0 | idem; para γ < 0 o código também trata (as M mais pesadas, via heap) | confere (código mais geral) | leitura |
| Resolução padrão | densidade ponderada 2W/[n(n−1)] | idem | confere | leitura |
| Redução a M = 1 | CPM disjunto (Eq. 12) | idem | confere | leitura + teste |

## 2. Algoritmo (Seção 3.6)

| Item | Artigo | Código | Situação |
|---|---|---|---|
| Início | singletons; partida a quente aceita listas ou partição plana | idem | confere |
| Ordem de visita | fila, ordem aleatória com semente | FIFO, Fisher–Yates, `random.Random(seed)` | confere |
| Após um movimento | vizinhos voltam à fila | coberturas: todos os vizinhos (`cover/visit.c:536`); partições: só os de fora da nova comunidade | confere (detalhe de partições não está no artigo) |
| Movimento certificado | só se a melhoria calculada > soma dos limites de erro | idem | confere |
| Parada | quando nenhum vértice tem carimbo anterior ao último movimento; reembaralha a cada varredura | idem | confere |
| Folga | zero em partições com pesos unitários e γ ∈ {0, ½, 1} | idem; testes em C confirmam | confere |
| Complexidade | O(dᵢM log(dᵢM+1) + M) por visita | compatível | confere |
| Espaços de ação | "aberto" (isolamento) e "fixo" | `allow_isolation=True/False`; **o padrão da API é `False` (fixo)**, enquanto todos os experimentos do artigo usam o aberto | atenção: quem usar a API direto precisa passar `allow_isolation=True` |
| Linguagem do núcleo | nota 3: "núcleo nativo em **Rust** do `hedonic` 2.1" | núcleo em **C** (`native/`), versão 2.0.0 | **diverge** |

## 3. Proveniência e versões (Seção 2.2 e Apêndice F)

- **Precisão e auditorias:** o artigo cita `hedonic` 2.0.0rc4 (calibração), rc5 (sintético) e rc6/rc10 (estado inicial). Cita também a classe de resultados `ead786fe…`, que é exatamente o núcleo-fonte da 2.0.0 pública. → **Reproduzível em princípio com o GitHub.**
- **Tempos:** os 80 tempos do Hedonic foram remedidos com a 2.1 (Rust), que não está no GitHub. → **Não reproduzível com o código público.**
- **Máquina:** o artigo usou uma de 64 GB; o CliquePerc estourou a memória no LiveJournal e no Friendster mesmo assim.

## 4. Protocolos experimentais: artigo × fila `paper` distribuída

| Estudo | Artigo | Fila distribuída (2.0.0) | Situação |
|---|---|---|---|
| **Calibração do Hedonic** (Ap. F, Tab. 13) | só γ, **sem teto** (M = n); varredura de 11 pontos em log γ sobre [10⁻⁶; 0,5], expansão, razão áurea, fração mais simples, confirmação com 5 sementes | protocolo "hedonic-calibration-v2": busca **γ e M** (M inicial 32, M ≤ 128), intervalo inicial [ρ_in/32, ρ_in] com espaçamento de fator 2 | **diverge**. O próprio artigo diz que o intervalo [ρ_in/32, ρ_in] perderia o ótimo em 4 pares |
| **Benchmark** (Seç. 6) | Hedonic **sem teto**, no γ⋆ da tabela 13 | Hedonic no (γ, M) da calibração v2 | **diverge** |
| **Estado inicial** (Seç. 5) | teto = maior multiplicidade da referência (6 a 170), sem projeção do início | (γ, teto) da calibração v2; o início é projetado quando passa do teto | **diverge** |
| **Estabilidade das referências** (Seç. 4) | 131 + γ⋆ resoluções; 11 resoluções × 2 espaços × 5 sementes; teto = maior multiplicidade | mesmos grids e mesmo teto (`gt_spectrum.py:823`); γ⋆ vem da calibração v2 | confere no desenho; γ⋆ diferente |
| **Calibração do ANGEL** (Ap. F) | 5 valores de φ em até 240 min por par | no máximo 3 valores em 60 min por par (`angel=3:60`) | **diverge** |
| **Sintético** (Ap. E) | 640 grafos × 12 resoluções × 2 tetos = 15.360 execuções | 640 execuções: só c = 1 e M = 2 (`overlap-heatmap.toml`) | **parcial**: reproduz só a metade superior da Fig. 10; não reproduz a Fig. 11 nem a Tab. 12 |
| Métricas e filtro | F1 simétrico, ONMI (LFK), Omega com 10⁵ pares, referências ≥ 3 vértices, canonicalização | idem (`hedonic.metrics`, `detect_overlap.py`) | confere |
| Demais métodos | CliquePerc por regra estrutural; FOX, BigCLAM, NEO-K-Means e ANGEL por verossimilhança de pares retidos; CoDeSEG, NcGame e Ego-Splitting fixos | idem | confere |

## 5. Comparação numérica preliminar: calibração do artigo (Tab. 13) × calibração v2 (nossa execução)

Nossos valores são o F1 da escolha (semente 0), na máquina local, em 11/11/2026. Os do artigo são a mediana de 5 sementes. Os dois são *in sample*.

| Par | Artigo: γ⋆ (sem teto) | Artigo: F1 | v2: γ | v2: M | v2: F1 |
|---|---|---|---|---|---|
| DBLP top5k | 1/13 ≈ 0,077 | 0,578 | 1,9×10⁻⁴ | 4 | 0,592 |
| Amazon top5k | 1/8249 ≈ 1,2×10⁻⁴ | 0,825 | 1,6×10⁻³ | 28 | 0,823 |
| YouTube top5k | 1/37105 ≈ 2,7×10⁻⁵ | 0,506 | 2,4×10⁻⁴ | 32 | ≈ 0,51 |
| LiveJournal top5k | 7,9×10⁻⁶ | 0,868 | 3,0×10⁻⁴ | 2 | 0,889 |
| YouTube all | 1/3 | 0,424 | 0,375 | 75 | ≈ 0,42 |
| Amazon all | 1/8 | 0,501 | (em execução) | | |
| Friendster top5k | 1/3028 ≈ 3,3×10⁻⁴ | 0,859 | (em execução) | | |
| DBLP all | 2/15 | 0,431 | (falhou: memória) | | |

Leitura: com o teto calibrado, o F1 do Hedonic sobe em DBLP top5k (0,578 → 0,592) e LiveJournal (0,868 → 0,889), e γ muda em até duas ordens de grandeza. No DBLP top5k, o artigo diz que o BigCLAM é o melhor (0,592 contra 0,578). Com a calibração v2, o Hedonic empataria, o que mudaria afirmações do resumo do artigo, como "maior F1 em dois pares".

## 6. Pontos para levar ao Lucas e ao Sadoc

1. Qual protocolo de calibração vale: o do artigo (só γ, sem teto) ou o v2 do código (γ e M)? O texto e a fila precisam ser alinhados.
2. A 2.1 com núcleo em Rust será publicada? Sem ela, os tempos do artigo não são reproduzíveis com o código público.
3. O padrão `allow_isolation=False` da API diverge do espaço de ação usado em todos os experimentos.
4. O sintético distribuído cobre só uma fatia do Apêndice E.
5. O orçamento do ANGEL difere (3 valores/60 min × 5 valores/240 min).

## 7. O que não foi verificado

- Os números das Seções 4 a 6 e do Apêndice E não foram reproduzidos: a fila local ainda está na calibração.
- O núcleo em Rust (2.1), que não está disponível.
- As Figuras 7 a 13, só lidas no texto extraído do PDF.
