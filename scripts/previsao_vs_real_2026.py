"""Gera tabela previsão vs resultado real (2026 encerrados)."""
from pathlib import Path

import pandas as pd

df = pd.read_csv("data/cache/avaliacao_2026.csv", parse_dates=["data_jogo"])


def pick_over(p_over: float) -> str:
    return "Over" if p_over >= 0.5 else "Under"


def pick_1x2(row: pd.Series) -> str | None:
    cols = {"prob_mandante": "1", "prob_empate": "X", "prob_visitante": "2"}
    probs = row[["prob_mandante", "prob_empate", "prob_visitante"]]
    if probs.isna().all():
        return None
    idx = probs.astype(float).idxmax()
    return cols[idx]


out = pd.DataFrame()
out["rodada"] = df["rodada"]
out["data"] = df["data_jogo"].dt.strftime("%d/%m/%Y")
out["mandante"] = df["casa"]
out["visitante"] = df["visitante"]
out["placar_real"] = (
    df["casa_gols_marcados"].astype(int).astype(str)
    + " x "
    + df["visitante_gols_marcados"].astype(int).astype(str)
)

out["prev_lambda_gols"] = df["lambda_gols_total"].round(2)
out["prev_over25"] = df["over_2_5"].apply(pick_over)
out["prev_1x2"] = df.apply(pick_1x2, axis=1)

out["real_gols_total"] = df["gols_real"].astype(int)
out["real_over25"] = (df["gols_real"] > 2.5).map({True: "Over", False: "Under"})
out["real_1x2"] = df["resultado_real"]

out["acerto_over25"] = out["prev_over25"] == out["real_over25"]
out["acerto_1x2"] = out["prev_1x2"] == out["real_1x2"]
out["erro_lambda_gols"] = (df["lambda_gols_total"] - df["gols_real"]).round(2)

out["prev_lambda_esc"] = df["lambda_escanteios_total"].round(2)
out["prev_over105"] = df["over_10_5"].apply(pick_over)
out["real_escanteios"] = df["esc_real"].astype(int)
out["real_over105"] = (df["esc_real"] > 10.5).map({True: "Over", False: "Under"})
out["acerto_over105"] = out["prev_over105"] == out["real_over105"]
out["erro_lambda_esc"] = (df["lambda_escanteios_total"] - df["esc_real"]).round(2)

cache = Path("data/cache")
out.to_csv(cache / "previsao_vs_real_2026.csv", index=False, encoding="utf-8")

n = len(out)
n_1x2 = int(out["prev_1x2"].notna().sum())
ac_1x2 = int(out.loc[out["prev_1x2"].notna(), "acerto_1x2"].sum())

resumo = pd.DataFrame(
    [
        {"mercado": "Gols - MAE lambda (|prev - real|)", "valor": round(out["erro_lambda_gols"].abs().mean(), 3)},
        {
            "mercado": "Over/Under 2.5 gols (regra prob>=0.5)",
            "valor": f"{out['acerto_over25'].mean() * 100:.1f}% ({out['acerto_over25'].sum()}/{n})",
        },
        {
            "mercado": "1X2 (maior probabilidade)",
            "valor": f"{ac_1x2 / n_1x2 * 100:.1f}% ({ac_1x2}/{n_1x2})" if n_1x2 else "N/A",
        },
        {"mercado": "Escanteios - MAE lambda", "valor": round(out["erro_lambda_esc"].abs().mean(), 3)},
        {
            "mercado": "Over/Under 10.5 escanteios",
            "valor": f"{out['acerto_over105'].mean() * 100:.1f}% ({out['acerto_over105'].sum()}/{n})",
        },
    ]
)
resumo.to_csv(cache / "assertividade_2026.csv", index=False, encoding="utf-8")

print("=== ASSERTIVIDADE 2026 (155 jogos encerrados) ===")
print(resumo.to_string(index=False))
print(f"\nSalvo: {cache / 'previsao_vs_real_2026.csv'}")
