# Frontend — Próxima rodada (Next.js)

Exibe previsões geradas pelo pipeline Python (`exportar-rodada`).

## Pré-requisitos

1. No diretório raiz do projeto (`futebol_proj`):

```powershell
python main.py importar-fixtures --temporada 2025
python main.py features
python main.py train
python main.py exportar-rodada --temporada 2025
```

Isso cria `data/cache/rodada/rodada_2025.json`.

## Interface

- Bloco **“Como ler as previsões”** (λ, O/U, 1X2, critérios de aposta)
- **Badges de confiança** por jogo (gols: alta/média/baixa; escanteios: experimental)
- Contorno colorido no card quando gols têm alta confiança

## Desenvolvimento

```powershell
cd frontend
npm install
npm run dev
```

Abra [http://localhost:3000](http://localhost:3000).

## API

`GET /api/rodada?temporada=2025` — mesmo JSON da página.

## Variáveis

| Variável | Descrição |
|----------|-----------|
| `EPL_TEMPORADA_ATIVA` | Ano início da temporada (ex. 2025) |
| `RODADA_JSON_PATH` | Caminho absoluto opcional ao JSON |
