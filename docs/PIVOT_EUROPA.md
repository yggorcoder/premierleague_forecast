# Pivot: ligas europeias (ferramenta assertiva)

## Problema com football-data.co.uk

O domínio **football-data.co.uk** frequentemente retorna **403 / acesso negado** (anti-bot, região, SSL).  
**Não dependa desse site no navegador.**

## Solução: mirror GitHub (mesmos dados)

Repositório público com CSVs no **mesmo formato** (placar + **HC/AC** escanteios + **HS/AS** chutes):

**https://github.com/datasets/football-datasets**

Premier League (exemplo temporada 23/24):

**https://raw.githubusercontent.com/datasets/football-datasets/master/datasets/premier-league/season-2324.csv**

Esse link abre ou baixa normalmente na maioria das redes.

## Ligas disponíveis no mirror

| CLI `--liga` | Pasta GitHub |
|--------------|----------------|
| EPL | premier-league |
| LL | la-liga |
| SA | serie-a |
| BL | bundesliga |
| L1 | ligue-1 |

## Configuração `.env`

```env
COMPETICAO=EPL
FOOTBALL_DATA_SOURCE=github
SOFASCORE_TEMPORADA_TESTE=2023
```

(`SOFASCORE_TEMPORADA_TESTE` = ano de **início** da temporada europeia reservada para teste.)

## Fluxo completo

```powershell
python main.py ingest-europa --liga EPL --fonte github --temporadas 2017,2018,2019,2020,2021,2022,2023
python main.py pipeline-ml
python main.py avaliar-2026 --temporada-teste 2023
```

## Outras fontes (referência)

| Fonte | Uso |
|-------|-----|
| [futbol_corners_forecast](https://github.com/danielsaed/futbol_corners_forecast) | Ideias de features + XGBoost |
| [Corner-Challenge-Project](https://github.com/leond558/Corner-Challenge-Project) | Negative Binomial |
| [mezzala](https://github.com/Torvaney/mezzala) | Dixon–Coles (gols) |

Brasileirão / SofaScore: **não usar** para desenvolvimento até haver fonte estável.
