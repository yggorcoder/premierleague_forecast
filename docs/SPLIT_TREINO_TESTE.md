# Split treino / teste / produção (EPL)

## Convenção de “temporada”

Número = **ano de início** da temporada europeia:

| Código | Temporada real |
|--------|----------------|
| 2023 | 2023/24 |
| 2024 | 2024/25 |
| 2025 | 2025/26 |

Configurado em `.env`:

- `SOFASCORE_TEMPORADA_TESTE=2023` → hold-out para métricas
- `EPL_TEMPORADA_ATIVA=2025` → próxima rodada / frontend

## Treino vs teste (assertividade)

| Papel | Temporadas | Jogos (aprox.) |
|-------|------------|----------------|
| **Treino** | 2015–2022 e 2024 (e 2025 após `features`) | ~3.420+ encerrados |
| **Teste** | **2023** somente | **383** encerrados |
| **Excluída do treino** | 2023 | nunca vaza para o modelo |

Comando: `python main.py info-treino`

A temporada **2023** tem placar e estatísticas completas no mirror — serve só para medir assertividade (`avaliar-2026`), não para treinar.

## Produção (próxima rodada)

```powershell
python main.py buscar-fixtures --temporada 2025
python main.py features
python main.py exportar-rodada --temporada 2025
```

`buscar-fixtures` baixa a rodada real (sem placar) de fixturedownload.com e substitui agendados antigos da mesma temporada.

Alternativa manual: editar `fixtures_proxima_rodada.csv` + `importar-fixtures`.

Saída para frontend: `data/cache/rodada/rodada_2025.json`

## Modelos de produção

Configurado em `.env`:

- `ML_ALGORITMO_GOLS=xgboost`
- `ML_ALGORITMO_ESCANTEIOS=xgboost`
- `ML_CALIBRAR_ESCANTEIOS=true` (alinha taxa de Over ~52%% real)

Retreinar: `python main.py train`

## Frontend (Next.js)

```powershell
cd frontend
npm install
npm run dev
```

Abre http://localhost:3000 — lê `data/cache/rodada/rodada_2025.json` após `exportar-rodada`.

API: `GET http://localhost:3000/api/rodada?temporada=2025`
