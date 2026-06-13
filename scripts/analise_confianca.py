"""Análise de acerto por faixa de confiança (temporada de teste)."""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from src.evaluation.assertividade import gerar_predicoes_avaliacao
from src.models.dataset import preparar_dataset_partidas


def _analise_mercado(
    df: pd.DataFrame,
    col_prob: str,
    col_total: str,
    linha: float,
    nome: str,
) -> None:
    work = df.dropna(subset=[col_prob, col_total]).copy()
    work["real_over"] = work[col_total] > linha
    work["pick_over"] = work[col_prob] >= 0.5
    work["hit"] = work["real_over"] == work["pick_over"]
    work["conf"] = work[col_prob].where(work["pick_over"], 1 - work[col_prob])

    print(f"\n=== {nome} (linha {linha}) ===")
    print(f"Jogos: {len(work)} | Acerto geral (palpite 50%): {work['hit'].mean()*100:.1f}%")

    print("\nSó apostar quando confiança >= limiar:")
    for limiar in (0.50, 0.52, 0.55, 0.58, 0.60, 0.65, 0.70):
        sub = work[work["conf"] >= limiar]
        if len(sub) < 10:
            continue
        print(
            f"  >= {limiar:.0%}: {len(sub):3d} jogos | "
            f"acerto {sub['hit'].mean()*100:.1f}% | "
            f"cobertura {len(sub)/len(work)*100:.0f}% dos jogos"
        )

    print("\nPor faixa de confiança:")
    bins = [0.50, 0.55, 0.60, 0.65, 0.70, 0.75, 1.01]
    work["faixa"] = pd.cut(work["conf"], bins=bins, right=False)
    for faixa, grp in work.groupby("faixa", observed=True):
        if len(grp) < 5:
            continue
        print(f"  {faixa}: n={len(grp):3d} acerto={grp['hit'].mean()*100:.1f}%")


def main() -> None:
    import os

    temp = int(os.getenv("SOFASCORE_TEMPORADA_TESTE", "2023"))
    path = _ROOT / "data" / "cache" / "features_partida_time.csv"
    features = pd.read_csv(path, parse_dates=["data_jogo"])
    pred = gerar_predicoes_avaliacao(features, temporada_teste=temp)
    enc = pred[pred["status"].astype(str).str.lower() == "encerrado"].copy()

    partidas = preparar_dataset_partidas(features)
    alvos = partidas[partidas["temporada"] == temp][
        ["id_partida", "total_gols", "total_escanteios", "total_cartoes", "total_finalizacoes_no_gol"]
    ]
    merged = enc.merge(alvos, on="id_partida", how="inner", suffixes=("", "_y"))
    if "total_gols_y" in merged.columns:
        merged["total_gols"] = merged["total_gols"].fillna(merged["total_gols_y"])
        merged["total_escanteios"] = merged["total_escanteios"].fillna(
            merged.get("total_escanteios_y")
        )
        merged["total_cartoes"] = merged["total_cartoes"].fillna(merged.get("total_cartoes_y"))
        merged["total_finalizacoes_no_gol"] = merged["total_finalizacoes_no_gol"].fillna(
            merged.get("total_finalizacoes_no_gol_y")
        )

    print(f"Temporada de teste: {temp} ({len(merged)} jogos)")
    _analise_mercado(merged, "over_2_5", "total_gols", 2.5, "Over/Under gols")
    _analise_mercado(merged, "over_10_5", "total_escanteios", 10.5, "Over/Under escanteios")
    if "cartoes_over_4_5" in merged.columns:
        _analise_mercado(merged, "cartoes_over_4_5", "total_cartoes", 4.5, "Over/Under cartões")
    if "fng_over_8_5" in merged.columns:
        _analise_mercado(
            merged,
            "fng_over_8_5",
            "total_finalizacoes_no_gol",
            8.5,
            "Over/Under chutes no gol",
        )

    print(
        "\nNota: 'confiança' = probabilidade do palpite escolhido (Over ou Under). "
        "Apostar só com % alto só vale se a taxa de acerto na faixa for > break-even "
        "(ex. ~52.4% se odd 1.91). Compare sempre com a odd da casa."
    )


if __name__ == "__main__":
    main()
