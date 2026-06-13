"""Imprime tabela de avaliação 2026."""
import pandas as pd

df = pd.read_csv("data/cache/avaliacao_2026.csv", parse_dates=["data_jogo"])
df["placar"] = (
    df["casa_gols_marcados"].astype(int).astype(str)
    + " x "
    + df["visitante_gols_marcados"].astype(int).astype(str)
)
df["o25"] = df["over25_acerto"].map({True: "OK", False: "X"})


def fmt_1x2(r):
    p = r["resultado_pred"] if pd.notna(r["resultado_pred"]) else "-"
    ok = " OK" if r["acerto_1x2"] else ""
    return f"{p}/{r['resultado_real']}{ok}"


df["1x2"] = df.apply(fmt_1x2, axis=1)
df["data_jogo"] = df["data_jogo"].dt.strftime("%d/%m/%Y")

print(
    "R | Data       | Mandante           | Visitante          | Placar | G | Lg  | O25 | Esc | Le   | Prev/Real 1X2"
)
print("-" * 110)
for _, r in df.iterrows():
    print(
        f"{int(r['rodada']):2d}|{r['data_jogo']}|{r['casa'][:20]:20}|{r['visitante'][:20]:20}|"
        f"{r['placar']:7}|{int(r['gols_real'])}|{r['lambda_gols_total']:4.2f}|{r['o25']:3}|"
        f"{int(r['esc_real']):3}|{r['lambda_escanteios_total']:5.2f}|{r['1x2']}"
    )
print(f"\nTOTAL: {len(df)} jogos")
