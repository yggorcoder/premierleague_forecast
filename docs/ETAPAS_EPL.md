# EPL — micro-etapas (evitar travamento)

Execute **um comando por vez** no PowerShell, na raiz do projeto.

## Estado atual (já concluído)

| Etapa | Comando | Status |
|-------|---------|--------|
| 1a | Ingestão HST/AST + temporadas 2015–2024 | ✅ 3800 partidas |
| 1b | `features` | ✅ cache atualizado |
| 2 | `info-treino` | ✅ **3420** jogos treino, **383** teste (2023) |
| 3 | `train` + modelos em `data/models/` | ✅ Poisson gols + NB escanteios |
| 4 | `benchmark-ml` | ✅ `data/cache/benchmark_2023.csv` |
| 5 | `avaliar-2026` | ✅ `assertividade_2023.csv` |

**Resposta sobre poucos jogos:** não é o gargalo. Treino tem **3420** partidas (~380/temporada). O teste usa só 2023 (383 jogos). Escanteios fracos vêm mais de **viés do modelo** (prevê pouco Over), não de amostra pequena.

## O que faltava (travou aqui)

- Consultas SQL / listagem de pastas no terminal (PowerShell quebrava `COUNT(*)`).
- Predições EPL futuras: temporada 2024 no mirror já está **100% encerrada** → não há `agendado` para prever.

## Reiniciar — só o pendente

### Etapa 6 — Avaliação (rápido, ~20s)

```powershell
cd c:\dev\futebol_proj
.\.venv\Scripts\python.exe main.py avaliar-2026
```

### Etapa 7 — Capturar rodada real na web (automático)

```powershell
.\.venv\Scripts\python.exe main.py buscar-fixtures --temporada 2025
.\.venv\Scripts\python.exe main.py features
.\.venv\Scripts\python.exe main.py exportar-rodada --temporada 2025
```

Fonte: [fixturedownload.com](https://fixturedownload.com) (JSON público, jogos sem placar).

### Etapa 8 — Predições manuais (CSV editado à mão)

```powershell
.\.venv\Scripts\python.exe main.py importar-fixtures --temporada 2025
```

### Etapa 8 — Temporada 2025 no mirror

```powershell
.\.venv\Scripts\python.exe main.py ingest-europa --liga EPL --fonte github --temporadas 2025
```

✅ Já executado (370 partidas). O CSV 25/26 no GitHub também vem **com placar completo** — ainda sem jogos `agendado` para prever. Predições futuras exigirão outra fonte (API ao vivo) ou CSV parcial manual.

## Benchmark (só se quiser repetir comparação)

```powershell
.\.venv\Scripts\python.exe main.py benchmark-ml
```

Resultado já salvo: melhor escanteios O/U 10.5 = **XGBoost 52,5%** (gols O/U 2.5 = XGBoost **58,7%**).
