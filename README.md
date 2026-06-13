# Futebol Proj — Previsões Premier League (EPL)

**[Português](#futebol-proj--previsões-premier-league-epl)** · **[English](#futebol-proj--premier-league-epl-predictions)**

Ferramenta de **previsão estatística** para futebol: ingestão de histórico, features dinâmicas, modelos de machine learning (XGBoost em produção) e **frontend Next.js** com a próxima rodada e níveis de confiança para o apostador.

Foco atual: **Premier League (EPL)** via dados públicos (mirror GitHub / football-data) + calendário real (Fixture Download).

---

## O que o projeto faz

| Etapa | Descrição |
|-------|-----------|
| **Ingestão** | Histórico de jogos com placar, escanteios (HC/AC), chutes e chutes no gol (HST/AST) |
| **Lineups** | Sinais de escalação (força do XI, desfalques) via ESPN + proxy offline |
| **Odds** | Odds 1X2 e O/U 2,5 do football-data.co.uk (cache em `data/raw/europe/odds_site/`) |
| **Features** | Forma recente (MMP-5), médias por mando, odds, lineup e stats por time |
| **Modelos** | Gols, escanteios, cartões e chutes no gol → λ → Over/Under (+ 1X2 derivado) |
| **Avaliação** | Temporada **2023/24** reservada para teste (nunca entra no treino) |
| **Produção** | Busca da **próxima rodada real** na web + exportação JSON/CSV + UI |

---

## Requisitos

- Python 3.11+
- Node.js 18+ (frontend)
- Ambiente virtual Python (`.venv`)

```powershell
cd c:\dev\futebol_proj
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Copie `.env.example` para `.env` e ajuste se necessário.

---

## Configuração (`.env`)

```env
DATABASE_URL=sqlite:///data/brasileirao.db
COMPETICAO=EPL
FOOTBALL_DATA_SOURCE=github

# Temporada só para MÉTRICAS (hold-out) — não use para exibir rodada atual
SOFASCORE_TEMPORADA_TESTE=2023

# Temporada ativa (25/26 = ano início 2025)
EPL_TEMPORADA_ATIVA=2025

# Modelos de produção (XGBoost em todos os mercados)
ML_ALGORITMO_GOLS=xgboost
ML_ALGORITMO_ESCANTEIOS=xgboost
ML_ALGORITMO_CARTOES=xgboost
ML_ALGORITMO_FINALIZACOES_NO_GOL=xgboost
ML_CALIBRAR_ESCANTEIOS=true
```

---

## Pipeline inicial (primeira vez)

```powershell
python main.py init-db
python main.py ingest-europa --liga EPL --fonte github --temporadas 2015,2016,2017,2018,2019,2020,2021,2022,2023,2024,2025
python main.py gerar-lineups-epl --modo hibrido --temporadas 2015,2016,2017,2018,2019,2020,2021,2022,2023,2024,2025
python main.py features
python main.py train
python main.py avaliar-2026
python main.py info-treino
```

---

## Uso rápido — rodada atual

Execute **na raiz do projeto**, um comando por vez:

```powershell
# 1) Calendário real (próximos jogos sem placar)
python main.py buscar-fixtures --temporada 2025

# 2) Atualizar sinais de escalação (recomendado antes de retreinar)
python main.py gerar-lineups-epl --modo hibrido --temporadas 2015,2016,2017,2018,2019,2020,2021,2022,2023,2024,2025

# 3) Recalcular features
python main.py features

# 4) Treinar modelos (se ainda não treinou após mudança de dados)
python main.py train

# 5) Exportar previsões para o frontend
python main.py exportar-rodada --temporada 2025
```

### Frontend

```powershell
cd frontend
npm install
npm run dev
```

Abra **http://localhost:3000**

A página mostra um **guia em tópicos** (como interpretar λ, O/U, 1X2) e **badges de confiança** em cada jogo.

API: `GET http://localhost:3000/api/rodada?temporada=2025`

---

## Treino vs teste (importante)

| Papel | Temporada (ano início) | Uso |
|-------|------------------------|-----|
| **Treino** | 2015–2022, 2024, 2025 (encerrados) | ~3.790+ jogos |
| **Teste** | **2023** (23/24) | 383 jogos — só avaliação |

A temporada **2023** tem dados completos no mirror e **não vaza** para o treino.

```powershell
python main.py info-treino
python main.py avaliar-2026
python scripts/analise_confianca.py
```

Métricas no teste 2023 (XGBoost + lineup híbrido ESPN+proxy, 383 jogos):

| Mercado | Acerto modelo | Baseline “sempre Under” |
|---------|--------------:|------------------------:|
| O/U 2,5 gols | **~60%** | ~35% |
| O/U 10,5 escanteios | ~52,5% | ~47,5% |
| O/U 4,5 cartões | ~53% | ~54% |
| O/U 8,5 chutes no gol | **~58%** | ~38% |
| 1X2 | ~50% | ~33% (aleatório) |

Cobertura de `lineup_forca_time` no treino: **~93%** (modo híbrido).

Com filtro de confiança alta (gols O/U 2,5): **~64%** quando prob ≥ 58% — ver `scripts/analise_confianca.py`.

---

## Comandos principais (`main.py`)

| Comando | Função |
|---------|--------|
| `init-db` | Cria schema SQLite |
| `ingest-europa --liga EPL --fonte github --temporadas 2015,...,2025` | Histórico football-data (mirror GitHub) |
| `gerar-lineups-epl --modo hibrido --temporadas ...` | Sinais de escalação (`espn` / `proxy` / `hibrido` / `auto`) |
| `buscar-fixtures --temporada 2025` | **Próxima rodada real** (web) |
| `importar-fixtures` | CSV manual de jogos futuros |
| `features` | Calcula features (inclui odds + lineup do CSV) |
| `train` | Treina gols, escanteios, cartões e chutes no gol |
| `predict --temporada-predicao 2025` | Predições em CSV |
| `exportar-rodada --temporada 2025` | JSON/CSV para UI |
| `avaliar-2026` | Assertividade na temporada de teste |
| `benchmark-ml` | Compara Poisson / XGBoost / NB |
| `info-treino` | Resumo treino vs teste (+ cobertura lineup) |
| `pipeline-ml` | features + train + avaliar |

### Modos de lineup (`gerar-lineups-epl --modo`)

| Modo | Fonte | Quando usar |
|------|-------|-------------|
| `hibrido` | ESPN + proxy | **Produção** — máxima cobertura (~93% no treino) |
| `espn` | ESPN via soccerdata | Escalações reais (2016–2023); scraping lento |
| `proxy` | Banco local (offline) | Fallback sem web; infere força/desfalque por forma |
| `auto` | ESPN → FBref → proxy | Primeira opção disponível |
| `fbref` | FBref | Geralmente bloqueado (CAPTCHA) |

Saída: `data/raw/europe/lineups_signals_epl.csv` (backup ESPN: `lineups_signals_epl_espn.csv`).

Documentação extra: `docs/SPLIT_TREINO_TESTE.md`, `docs/ETAPAS_EPL.md`, `docs/PIVOT_EUROPA.md`

---

## Como interpretar as previsões (apostador)

### λ (lambda)

Média esperada de **gols totais** ou **escanteios totais** no jogo (soma dos dois times). Não é placar exato.

### Over/Under 2,5 gols

- **Over** = 3 ou mais gols no jogo  
- **Under** = 0, 1 ou 2 gols  
- A **%** é a confiança do modelo no palpite exibido (Over ou Under)

### Over/Under 10,5 escanteios

- **Over** = 11+ escanteios no total  
- Mercado ainda **experimental** no backtest (~52% acerto; sem edge claro vs baseline)

### Over/Under 4,5 cartões / 8,5 chutes no gol

- Cartões: **Over** = 5+ cartões no jogo (~53% acerto no teste 2023)
- Chutes no gol: **Over** = 9+ finalizações no gol (~58% acerto no teste 2023)

### 1X2

- **1** = vitória mandante · **X** = empate · **2** = vitória visitante  
- Derivado de λ de gols dividido entre casa/fora (Poisson)

### Quando considerar apostar?

Não existe % mágica universal. Regras práticas do **nosso histórico 2023**:

| Mercado | Sugestão |
|---------|----------|
| **Gols O/U 2,5** | Filtrar jogos com badge **Alta confiança** (≥ 58%) e cruzar com a **odd** da casa |
| **Chutes no gol O/U 8,5** | Mercado secundário promissor (~58%); validar odd |
| **Escanteios / cartões** | Tratar como apoio; ~52–53% acerto |
| **1X2** | Cautela; ~50% acerto global |

**Break-even** com odd 1,90 ≈ **53%** de acerto necessário.  
% alta sem odd boa **não** garante lucro.

```powershell
python scripts/analise_confianca.py
```

---

## Estrutura do repositório

```
futebol_proj/
├── main.py                 # CLI principal
├── src/
│   ├── ingestion/          # Europa, fixtures web, CSV
│   ├── features/           # Pipeline de features
│   ├── models/             # Treino e predição
│   ├── evaluation/         # Assertividade e benchmark
│   └── export/             # Exportação rodada
├── data/
│   ├── brasileirao.db      # SQLite (EPL + legado BRA)
│   ├── raw/europe/         # CSVs football-data, lineups, odds
│   └── cache/rodada/       # rodada_2025.json (frontend)
├── frontend/               # Next.js + React
├── scripts/                # Utilitários (ex.: analise_confianca.py)
└── docs/
```

---

## O que já foi implementado

- Pivot Europa (EPL) com mirror GitHub (evita 403 do football-data.co.uk)
- Features: gols, escanteios, cartões, finalizações, chutes no gol; filtro de colunas vazias (xG/posse)
- **Odds** 1X2 e O/U 2,5 integradas no loader (~96% cobertura 1X2 no histórico)
- **Lineups**: ESPN (escalação real) + proxy offline + modo **híbrido** (~93% cobertura no treino)
- Modelos: **XGBoost** em 4 mercados (gols, escanteios, cartões, chutes no gol) + calibração λ (escanteios)
- Avaliação honesta vs baselines (“sempre Under”) na temporada 2023
- `buscar-fixtures` — calendário real sem placar
- Frontend Next.js com guia do apostador e badges de confiança
- CLI `gerar-lineups-epl`, `exportar-rodada`, `benchmark-ml`, `info-treino`

---

## Roadmap para melhorar assertividade

Plano focado em **subir métricas no teste 2023** (383 jogos, hold-out). Após cada mudança, rode o ciclo de validação abaixo.

### Onde estamos hoje (baseline — híbrido ESPN+proxy)

| Mercado | Acerto atual | Baseline | Prioridade de melhoria |
|---------|-------------:|---------:|------------------------|
| O/U 2,5 gols | ~60% | ~35% | Média — filtrar por confiança já ajuda (~64% com prob ≥58%) |
| O/U 8,5 chutes no gol | ~58% | ~38% | Média |
| O/U 4,5 cartões | ~53% | ~54% | Baixa (sem edge vs baseline) |
| O/U 10,5 escanteios | ~52,5% | ~47,5% | **Alta** — maior ganho potencial de modelagem |
| 1X2 | ~50% | ~33% | Baixa (mercado difícil) |

### Ciclo de validação (sempre que mudar dados ou modelo)

```powershell
# 1) Regenerar sinais, se mexeu em lineup/ingestão
python main.py gerar-lineups-epl --modo hibrido --temporadas 2015,2016,2017,2018,2019,2020,2021,2022,2023,2024,2025

# 2) Recalcular features e retreinar
python main.py features
python main.py train

# 3) Comparar assertividade e tamanho do treino
python main.py info-treino
python main.py avaliar-2026

# 4) Comparar algoritmos (Poisson vs XGBoost vs NB)
python main.py benchmark-ml

# 5) Acerto por faixa de confiança (gols O/U 2,5)
python scripts/analise_confianca.py
```

**Métricas a observar:** tabela de `avaliar-2026`, cobertura de `lineup_forca_time` em `info-treino`, `data/cache/benchmark_2023.csv`.

### Prioridades (ordem sugerida)

#### P1 — Lineups pré-jogo da rodada ativa (maior impacto operacional)

| | |
|---|---|
| **Problema** | Lineups históricos (~93% no treino) não cobrem a temporada 2025 com escalação real confirmada |
| **Ação** | Integrar fonte ao vivo (API paga ou scraping estável) para os 11 titulares antes do kickoff |
| **Comandos** | `gerar-lineups-epl --modo espn --temporadas 2025` (ou nova fonte) → `features` → `train` |
| **Métrica alvo** | O/U 2,5 gols e chutes no gol; comparar `avaliar-2026` após incluir 2025 no treino com cuidado (não misturar com hold-out 2023) |

#### P2 — Escanteios: modelo e calibração

| | |
|---|---|
| **Problema** | ~52,5% acerto; modelo tende a Over sistemático (100% picks Over vs 52,5% real) |
| **Ação** | Testar Negative Binomial no `benchmark-ml`; ligar `ML_CALIBRAR_ESCANTEIOS=true`; explorar features de estilo |
| **Comandos** | Ajustar `.env` → `train` → `benchmark-ml` → `avaliar-2026` |
| **Métrica alvo** | O/U 10,5 escanteios **e** taxa prevista Over vs real (alinhar calibração) |

#### P3 — Odds e valor esperado (edge)

| | |
|---|---|
| **Problema** | Odds históricas já são feature; falta usar odds para **decidir** se vale apostar |
| **Ação** | Calcular edge = P(modelo) − P(implied pela odd); exibir no frontend; filtrar só edge > 0 |
| **Comandos** | Após implementar: `features` → `train` → `analise_confianca.py` cruzando com odds |
| **Métrica alvo** | ROI simulado / % acerto só em jogos com edge positivo (não só acerto global) |

#### P4 — Calibração e filtros de confiança

| | |
|---|---|
| **Problema** | Alta confiança em gols já melhora (~64%), mas limiares são fixos no frontend |
| **Ação** | Curva de confiabilidade por mercado; atualizar badges após cada `avaliar-2026` |
| **Comandos** | `avaliar-2026` → `analise_confianca.py` → ajustar limiares no frontend |
| **Métrica alvo** | Acerto condicional por faixa (58%, 60%, 65%…) em `analise_confianca.py` |

#### P5 — Features e algoritmos (experimentação)

| | |
|---|---|
| **Ação** | `benchmark-ml` para escolher Poisson / XGBoost / NB por mercado; testar novas colunas no loader |
| **Comandos** | `benchmark-ml` → escolher vencedor → fixar em `.env` (`ML_ALGORITMO_*`) → `train` |
| **Métrica alvo** | Linha `config=nb_calibrado` ou `xgboost` em `data/cache/benchmark_2023.csv` |

### O que já foi feito neste roadmap

- [x] Odds históricas 1X2 e O/U 2,5 como feature
- [x] Lineups híbridos ESPN+proxy (~93% cobertura no treino)
- [x] Quatro mercados XGBoost (gols, escanteios, cartões, chutes no gol)
- [x] Hold-out 2023 e baselines honestos
- [ ] Lineups ao vivo da rodada 2025
- [ ] Edge vs odds no frontend
- [ ] Calibração automática de limiares de confiança

---

## O que pode melhorar o projeto

Prioridade sugerida para tornar a ferramenta **mais assertiva e útil**:

### 1. Lineups em produção (rodada atual)

- Escalações históricas já entram no modelo (ESPN 2016–2023 + proxy para lacunas)
- Falta: lineup **pré-jogo** da rodada ativa (2025) com fonte estável ao vivo
- Flag no frontend: “sem escalação confirmada — confiança reduzida”

### 2. Escanteios

- Negative Binomial ou modelo dedicado só para escanteios
- Features de estilo (cruzamentos, posse, finalizações no gol já ingeridas — explorar mais)
- Reavaliar calibração (taxa de Over ainda desalinhada em alguns cenários)

### 3. Odds de mercado (valor esperado)

- Odds históricas 1X2 e O/U 2,5 já entram como feature (~62% cobertura O/U 2,5)
- Falta: mostrar no frontend **edge** = P(modelo) − P(implied pela odd)
- Falta: odds ao vivo da rodada atual (API paga ou scraping)

### 4. Mais ligas

- La Liga, Bundesliga, Serie A, Ligue 1 (mirror já mapeado em `ingest-europa --liga LL|BL|SA|L1`)
- Um `COMPETICAO` por vez no `.env`

### 5. Calibração e confiança

- Gráfico de calibração (reliability curve) por mercado
- Atualizar limiares do frontend automaticamente após cada `avaliar-2026`
- Opção “só exibir jogos com confiança alta” no UI

### 6. Automação

- Script único `atualizar-rodada.ps1`: buscar-fixtures → features → exportar-rodada
- Cron / Task Scheduler para atualizar JSON antes da rodada

### 7. Brasileirão (legado)

- SofaScore/RapidAPI instável (403); retomar só com fonte confiável
- Código BRA permanece no banco mas fora do fluxo EPL

### 8. Frontend

- Filtros (só alta confiança gols)
- Página de assertividade histórica
- Dark/light, mobile refinado
- Deploy Vercel lendo JSON via API ou Blob

---

## Fontes de dados

| Fonte | Conteúdo | Limitação |
|-------|----------|-----------|
| [datasets/football-datasets](https://github.com/datasets/football-datasets) | Histórico com placar, stats e odds | Só jogos **encerrados** |
| [fixturedownload.com](https://fixturedownload.com) | Calendário + resultados futuros | JSON público; nomes normalizados |
| ESPN / soccerdata | Escalações reais (starters) | Scraping lento; 502 ocasional |
| Proxy (banco local) | Força XI e desfalques inferidos | Não é escalação real |
| FBref / soccerdata | xG, posse, lineups | Bloqueio frequente (CAPTCHA) |
| SofaScore / API-Football | Lineups ao vivo | Instável (403) no ambiente atual |

---

## Licença e uso responsável

Projeto educacional / analítico. Apostas envolvem risco financeiro. As previsões **não** garantem lucro. Use probabilidades como apoio à decisão, nunca como certeza.

---

## Suporte rápido

| Problema | Solução |
|----------|---------|
| Frontend vazio | Rode `exportar-rodada` e confira `data/cache/rodada/rodada_2025.json` |
| `cd` errado no PowerShell | `cd frontend` (já dentro de `futebol_proj`) ou `cd C:\dev\futebol_proj\frontend` |
| Nenhum agendado | `python main.py buscar-fixtures --temporada 2025` |
| Retreinar após mudanças | `gerar-lineups-epl` → `features` → `train` |
| Disco cheio no Windows | Liberar espaço (~3 GB+) antes de `features` / scraping ESPN |

---

# Futebol Proj — Premier League (EPL) Predictions

Statistical **football prediction** toolkit: historical data ingestion, dynamic features, machine learning models (XGBoost in production), and a **Next.js frontend** with the upcoming matchday and confidence levels for decision support.

Current focus: **Premier League (EPL)** using public data (GitHub mirror / football-data) + real fixtures (Fixture Download).

---

## What this project does

| Stage | Description |
|-------|-------------|
| **Ingestion** | Match history with score, corners (HC/AC), shots and shots on target (HST/AST) |
| **Lineups** | Lineup signals (XI strength, key absences) via ESPN + offline proxy |
| **Odds** | 1X2 and O/U 2.5 odds from football-data.co.uk (cache in `data/raw/europe/odds_site/`) |
| **Features** | Recent form (WMA-5), home/away averages, odds, lineup and per-team stats |
| **Models** | Goals, corners, cards and shots on target → λ → Over/Under (+ derived 1X2) |
| **Evaluation** | **2023/24** season held out for testing (never used in training) |
| **Production** | Fetches the **real upcoming round** from the web + JSON/CSV export + UI |

---

## Requirements

- Python 3.11+
- Node.js 18+ (frontend)
- Python virtual environment (`.venv`)

```powershell
cd c:\dev\futebol_proj
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Copy `.env.example` to `.env` and adjust as needed.

---

## Configuration (`.env`)

```env
DATABASE_URL=sqlite:///data/brasileirao.db
COMPETICAO=EPL
FOOTBALL_DATA_SOURCE=github

# Season for METRICS only (hold-out) — do not use for the current matchday UI
SOFASCORE_TEMPORADA_TESTE=2023

# Active season (25/26 = start year 2025)
EPL_TEMPORADA_ATIVA=2025

# Production models (XGBoost on all markets)
ML_ALGORITMO_GOLS=xgboost
ML_ALGORITMO_ESCANTEIOS=xgboost
ML_ALGORITMO_CARTOES=xgboost
ML_ALGORITMO_FINALIZACOES_NO_GOL=xgboost
ML_CALIBRAR_ESCANTEIOS=true
```

---

## Initial pipeline (first run)

```powershell
python main.py init-db
python main.py ingest-europa --liga EPL --fonte github --temporadas 2015,2016,2017,2018,2019,2020,2021,2022,2023,2024,2025
python main.py gerar-lineups-epl --modo hibrido --temporadas 2015,2016,2017,2018,2019,2020,2021,2022,2023,2024,2025
python main.py features
python main.py train
python main.py avaliar-2026
python main.py info-treino
```

---

## Quick start — current matchday

Run **from the project root**, one command at a time:

```powershell
# 1) Real calendar (upcoming fixtures without scores)
python main.py buscar-fixtures --temporada 2025

# 2) Refresh lineup signals (recommended before retraining)
python main.py gerar-lineups-epl --modo hibrido --temporadas 2015,2016,2017,2018,2019,2020,2021,2022,2023,2024,2025

# 3) Recompute features
python main.py features

# 4) Train models (if data changed)
python main.py train

# 5) Export predictions for the frontend
python main.py exportar-rodada --temporada 2025
```

### Frontend

```powershell
cd frontend
npm install
npm run dev
```

Open **http://localhost:3000**

The page includes a **betting guide** (how to read λ, O/U, 1X2) and **confidence badges** per fixture.

API: `GET http://localhost:3000/api/rodada?temporada=2025`

---

## Train vs test (important)

| Role | Season (start year) | Use |
|------|-------------------|-----|
| **Train** | 2015–2022, 2024, 2025 (finished) | ~3,790+ matches |
| **Test** | **2023** (23/24) | 383 matches — evaluation only |

The **2023** season has complete mirror data and **does not leak** into training.

```powershell
python main.py info-treino
python main.py avaliar-2026
python scripts/analise_confianca.py
```

Metrics on the 2023 test set (XGBoost + hybrid ESPN+proxy lineups, 383 matches):

| Market | Model accuracy | “Always Under” baseline |
|--------|---------------:|------------------------:|
| O/U 2.5 goals | **~60%** | ~35% |
| O/U 10.5 corners | ~52.5% | ~47.5% |
| O/U 4.5 cards | ~53% | ~54% |
| O/U 8.5 shots on target | **~58%** | ~38% |
| 1X2 | ~50% | ~33% (random) |

`lineup_forca_time` coverage in training: **~93%** (hybrid mode).

With high-confidence filter (goals O/U 2.5): **~64%** when prob ≥ 58% — see `scripts/analise_confianca.py`.

---

## Main commands (`main.py`)

| Command | Purpose |
|---------|---------|
| `init-db` | Create SQLite schema |
| `ingest-europa --liga EPL --fonte github --temporadas 2015,...,2025` | football-data history (GitHub mirror) |
| `gerar-lineups-epl --modo hibrido --temporadas ...` | Lineup signals (`espn` / `proxy` / `hibrido` / `auto`) |
| `buscar-fixtures --temporada 2025` | **Real upcoming fixtures** (web) |
| `importar-fixtures` | Manual CSV for future games |
| `features` | Compute features (includes odds + lineup from CSV) |
| `train` | Train goals, corners, cards and shots on target |
| `predict --temporada-predicao 2025` | Predictions to CSV |
| `exportar-rodada --temporada 2025` | JSON/CSV for the UI |
| `avaliar-2026` | Accuracy on the test season |
| `benchmark-ml` | Compare Poisson / XGBoost / NB |
| `info-treino` | Train vs test summary (+ lineup coverage) |
| `pipeline-ml` | features + train + evaluate |

### Lineup modes (`gerar-lineups-epl --modo`)

| Mode | Source | When to use |
|------|--------|-------------|
| `hibrido` | ESPN + proxy | **Production** — highest coverage (~93% in training) |
| `espn` | ESPN via soccerdata | Real lineups (2016–2023); slow scraping |
| `proxy` | Local DB (offline) | Web-free fallback; infers strength/absences from form |
| `auto` | ESPN → FBref → proxy | First available source |
| `fbref` | FBref | Usually blocked (CAPTCHA) |

Output: `data/raw/europe/lineups_signals_epl.csv` (ESPN backup: `lineups_signals_epl_espn.csv`).

Extra docs: `docs/SPLIT_TREINO_TESTE.md`, `docs/ETAPAS_EPL.md`, `docs/PIVOT_EUROPA.md`

---

## How to read predictions

### λ (lambda)

Expected average of **total goals** or **total corners** in the match (both teams combined). Not an exact scoreline.

### Over/Under 2.5 goals

- **Over** = 3 or more goals in the match  
- **Under** = 0, 1 or 2 goals  
- The **%** is the model’s confidence in the displayed pick (Over or Under)

### Over/Under 10.5 corners

- **Over** = 11+ corners in total  
- Still **experimental** in backtests (~52% accuracy; no clear edge vs baseline)

### Over/Under 4.5 cards / 8.5 shots on target

- Cards: **Over** = 5+ cards in the match (~53% on 2023 test)
- Shots on target: **Over** = 9+ shots on target (~58% on 2023 test)

### 1X2

- **1** = home win · **X** = draw · **2** = away win  
- Derived from goal λ split between home/away (Poisson)

### When to act on a prediction?

There is no universal magic %. Practical rules from **our 2023 history**:

| Market | Suggestion |
|--------|------------|
| **Goals O/U 2.5** | Filter **High confidence** badges (≥ 58%) and cross-check with **market odds** |
| **Shots on target O/U 8.5** | Promising secondary market (~58%); validate odds |
| **Corners / cards** | Support only; ~52–53% accuracy |
| **1X2** | Use with caution; ~50% overall |

**Break-even** at odds 1.90 ≈ **53%** accuracy required.  
High % without good odds **does not** guarantee profit.

```powershell
python scripts/analise_confianca.py
```

---

## Repository structure

```
futebol_proj/
├── main.py                 # Main CLI
├── src/
│   ├── ingestion/          # Europe, web fixtures, CSV
│   ├── features/           # Feature pipeline
│   ├── models/             # Training and inference
│   ├── evaluation/         # Accuracy and benchmark
│   └── export/             # Matchday export
├── data/
│   ├── brasileirao.db      # SQLite (EPL + legacy BRA)
│   ├── raw/europe/         # football-data CSVs, lineups, odds
│   └── cache/rodada/       # rodada_2025.json (frontend)
├── frontend/               # Next.js + React
├── scripts/                # Utilities (e.g. analise_confianca.py)
└── docs/
```

---

## What is already implemented

- Europe pivot (EPL) with GitHub mirror (avoids football-data.co.uk 403)
- Features: goals, corners, cards, shots, shots on target; dead column filter (xG/possession)
- **Odds** 1X2 and O/U 2.5 in the loader (~96% 1X2 coverage historically)
- **Lineups**: ESPN (real squads) + offline proxy + **hybrid** mode (~93% training coverage)
- Models: **XGBoost** on 4 markets (goals, corners, cards, shots on target) + λ calibration (corners)
- Honest evaluation vs baselines (“always Under”) on the 2023 season
- `buscar-fixtures` — real calendar without scores
- Next.js frontend with betting guide and confidence badges
- CLI `gerar-lineups-epl`, `exportar-rodada`, `benchmark-ml`, `info-treino`

---

## Roadmap to improve accuracy

Action plan focused on **raising metrics on the 2023 test set** (383 matches, hold-out). After each change, run the validation cycle below.

### Where we stand today (baseline — hybrid ESPN+proxy)

| Market | Current accuracy | Baseline | Improvement priority |
|--------|-----------------:|---------:|------------------------|
| O/U 2.5 goals | ~60% | ~35% | Medium — confidence filter already helps (~64% at prob ≥58%) |
| O/U 8.5 shots on target | ~58% | ~38% | Medium |
| O/U 4.5 cards | ~53% | ~54% | Low (no edge vs baseline) |
| O/U 10.5 corners | ~52.5% | ~47.5% | **High** — largest modeling upside |
| 1X2 | ~50% | ~33% | Low (hard market) |

### Validation cycle (whenever data or models change)

```powershell
# 1) Regenerate signals if lineups/ingestion changed
python main.py gerar-lineups-epl --modo hibrido --temporadas 2015,2016,2017,2018,2019,2020,2021,2022,2023,2024,2025

# 2) Recompute features and retrain
python main.py features
python main.py train

# 3) Compare accuracy and training size
python main.py info-treino
python main.py avaliar-2026

# 4) Compare algorithms (Poisson vs XGBoost vs NB)
python main.py benchmark-ml

# 5) Accuracy by confidence band (goals O/U 2.5)
python scripts/analise_confianca.py
```

**Metrics to watch:** `avaliar-2026` summary table, `lineup_forca_time` coverage in `info-treino`, `data/cache/benchmark_2023.csv`.

### Priorities (suggested order)

#### P1 — Pre-kickoff lineups for the active round (highest operational impact)

| | |
|---|---|
| **Problem** | Historical lineups (~93% in training) do not cover 2025 with confirmed real squads |
| **Action** | Integrate a live source (paid API or stable scraping) for starting XIs before kickoff |
| **Commands** | `gerar-lineups-epl --modo espn --temporadas 2025` (or new source) → `features` → `train` |
| **Target metric** | O/U 2.5 goals and shots on target; compare `avaliar-2026` after adding 2025 to training carefully (do not mix with 2023 hold-out) |

#### P2 — Corners: model and calibration

| | |
|---|---|
| **Problem** | ~52.5% accuracy; model skews to systematic Over (100% Over picks vs 52.5% actual) |
| **Action** | Test Negative Binomial via `benchmark-ml`; enable `ML_CALIBRAR_ESCANTEIOS=true`; explore style features |
| **Commands** | Adjust `.env` → `train` → `benchmark-ml` → `avaliar-2026` |
| **Target metric** | O/U 10.5 corners **and** predicted vs actual Over rate (calibration alignment) |

#### P3 — Odds and expected value (edge)

| | |
|---|---|
| **Problem** | Historical odds are already a feature; missing odds-driven **bet/no-bet** decisions |
| **Action** | Compute edge = P(model) − P(implied by odds); show in frontend; filter edge > 0 only |
| **Commands** | After implementation: `features` → `train` → `analise_confianca.py` crossed with odds |
| **Target metric** | Simulated ROI / accuracy only on positive-edge picks (not global accuracy alone) |

#### P4 — Calibration and confidence filters

| | |
|---|---|
| **Problem** | High confidence on goals already helps (~64%), but frontend thresholds are fixed |
| **Action** | Reliability curve per market; refresh badges after each `avaliar-2026` |
| **Commands** | `avaliar-2026` → `analise_confianca.py` → adjust frontend thresholds |
| **Target metric** | Conditional accuracy by band (58%, 60%, 65%…) in `analise_confianca.py` |

#### P5 — Features and algorithms (experimentation)

| | |
|---|---|
| **Action** | `benchmark-ml` to pick Poisson / XGBoost / NB per market; test new loader columns |
| **Commands** | `benchmark-ml` → pick winner → set `.env` (`ML_ALGORITMO_*`) → `train` |
| **Target metric** | `config=nb_calibrado` or `xgboost` row in `data/cache/benchmark_2023.csv` |

### Already done in this roadmap

- [x] Historical 1X2 and O/U 2.5 odds as features
- [x] Hybrid ESPN+proxy lineups (~93% training coverage)
- [x] Four XGBoost markets (goals, corners, cards, shots on target)
- [x] 2023 hold-out and honest baselines
- [ ] Live lineups for the 2025 matchday
- [ ] Edge vs odds in the frontend
- [ ] Automatic confidence threshold calibration

---

## What could be improved

Suggested priorities to make the tool **more accurate and useful**:

### 1. Live lineups (current matchday)

- Historical lineups already feed the model (ESPN 2016–2023 + proxy for gaps)
- Missing: **pre-kickoff** lineups for the active season (2025) from a stable live source
- Frontend flag: “lineup not confirmed — reduced confidence”

### 2. Corners

- Negative Binomial or a dedicated corners model
- Style features (crosses, possession, shots on target already ingested — explore further)
- Revisit calibration (Over rate still misaligned in some scenarios)

### 3. Market odds (expected value)

- Historical 1X2 and O/U 2.5 odds already used as features (~62% O/U 2.5 coverage)
- Missing: frontend **edge** = P(model) − P(implied by odds)
- Missing: live odds for the current round (paid API or scraping)

### 4. More leagues

- La Liga, Bundesliga, Serie A, Ligue 1 (mirror mapped via `ingest-europa --liga LL|BL|SA|L1`)
- One `COMPETICAO` at a time in `.env`

### 5. Calibration and confidence

- Reliability curve per market
- Auto-update frontend thresholds after each `avaliar-2026`
- UI filter: “high confidence only”

### 6. Automation

- Single script `atualizar-rodada.ps1`: buscar-fixtures → features → exportar-rodada
- Cron / Task Scheduler to refresh JSON before each round

### 7. Brasileirão (legacy)

- SofaScore/RapidAPI unstable (403); resume only with a reliable source
- BRA code remains in the DB but outside the EPL flow

### 8. Frontend

- Filters (high-confidence goals only)
- Historical accuracy page
- Dark/light, refined mobile
- Vercel deploy reading JSON via API or Blob

---

## Data sources

| Source | Content | Limitation |
|--------|---------|------------|
| [datasets/football-datasets](https://github.com/datasets/football-datasets) | History with scores, stats and odds | **Finished** matches only |
| [fixturedownload.com](https://fixturedownload.com) | Calendar + future results | Public JSON; normalized names |
| ESPN / soccerdata | Real lineups (starters) | Slow scraping; occasional 502 |
| Proxy (local DB) | Inferred XI strength and absences | Not a real lineup |
| FBref / soccerdata | xG, possession, lineups | Frequent blocks (CAPTCHA) |
| SofaScore / API-Football | Live lineups | Unstable (403) in current setup |

---

## License and responsible use

Educational / analytical project. Betting involves financial risk. Predictions **do not** guarantee profit. Use probabilities as decision support, never as certainty.

---

## Quick troubleshooting

| Issue | Fix |
|-------|-----|
| Empty frontend | Run `exportar-rodada` and check `data/cache/rodada/rodada_2025.json` |
| Wrong `cd` in PowerShell | `cd frontend` (already inside `futebol_proj`) or `cd C:\dev\futebol_proj\frontend` |
| No scheduled fixtures | `python main.py buscar-fixtures --temporada 2025` |
| Retrain after changes | `gerar-lineups-epl` → `features` → `train` |
| Disk full on Windows | Free space (~3 GB+) before `features` / ESPN scraping |

