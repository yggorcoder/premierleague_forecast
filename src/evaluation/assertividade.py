"""
Compara previsões do modelo com resultados reais e baselines ingênuos.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd

from src.models.constants import TEMPORADA_TESTE_PADRAO
from src.models.dataset import preparar_dataset_partidas, separar_treino_predicao
from src.models.pipeline import ModelPipeline

logger = logging.getLogger(__name__)

LINHA_GOLS = 2.5
LINHA_ESC = 10.5
LINHA_CARTOES = 4.5
LINHA_FNG = 8.5


def _pick_over(p: float) -> str:
    return "Over" if p >= 0.5 else "Under"


def _pick_1x2(row: pd.Series) -> str | None:
    cols = ["prob_mandante", "prob_empate", "prob_visitante"]
    if row[cols].isna().all():
        return None
    idx = row[cols].astype(float).idxmax()
    return {"prob_mandante": "1", "prob_empate": "X", "prob_visitante": "2"}[idx]


def gerar_predicoes_avaliacao(
    features: pd.DataFrame,
    temporada_teste: int = TEMPORADA_TESTE_PADRAO,
    diretorio_modelos: Path | str | None = None,
) -> pd.DataFrame:
    """Predições para todos os jogos da temporada de teste (inclui encerrados)."""
    pipeline = ModelPipeline(diretorio_modelos=diretorio_modelos or "data/models")
    df_part = preparar_dataset_partidas(features)
    _, df_pred = separar_treino_predicao(df_part, temporada_teste=temporada_teste)
    if df_pred.empty:
        return df_pred

    pred = pipeline.prever(features, apenas_agendadas=False, temporada_teste=temporada_teste)
    alvos = df_part[
        [
            "id_partida",
            "total_gols",
            "total_escanteios",
            "total_cartoes",
            "total_finalizacoes_no_gol",
            "status",
            "casa_gols_marcados",
            "visitante_gols_marcados",
        ]
    ].drop_duplicates("id_partida")
    merged = pred.merge(alvos, on="id_partida", how="left", suffixes=("", "_alvo"))
    if "status_alvo" in merged.columns:
        merged["status"] = merged["status_alvo"].fillna(merged.get("status"))
        merged = merged.drop(columns=["status_alvo"], errors="ignore")
    return merged


def montar_previsao_vs_real(df: pd.DataFrame, times_nomes: dict[int, str]) -> pd.DataFrame:
    """Tabela lado a lado: previsão vs real."""
    enc = df[df["status"].str.lower() == "encerrado"].copy()
    out = pd.DataFrame()
    out["rodada"] = enc["rodada"]
    out["data"] = pd.to_datetime(enc["data_jogo"]).dt.strftime("%d/%m/%Y")
    out["mandante"] = enc["casa_id_time"].map(times_nomes)
    out["visitante"] = enc["visitante_id_time"].map(times_nomes)
    out["placar_real"] = (
        enc["casa_gols_marcados"].astype(int).astype(str)
        + " x "
        + enc["visitante_gols_marcados"].astype(int).astype(str)
    )
    out["prev_lambda_gols"] = enc["lambda_gols_total"].round(2)
    out["prev_over25"] = enc["over_2_5"].apply(_pick_over)
    out["prev_1x2"] = enc.apply(_pick_1x2, axis=1)
    out["real_gols_total"] = enc["total_gols"].astype(int)
    out["real_over25"] = (enc["total_gols"] > LINHA_GOLS).map({True: "Over", False: "Under"})
    out["real_1x2"] = enc.apply(
        lambda r: "1"
        if r["casa_gols_marcados"] > r["visitante_gols_marcados"]
        else ("2" if r["casa_gols_marcados"] < r["visitante_gols_marcados"] else "X"),
        axis=1,
    )
    out["acerto_over25"] = out["prev_over25"] == out["real_over25"]
    out["acerto_1x2"] = out["prev_1x2"] == out["real_1x2"]
    out["prev_lambda_esc"] = enc["lambda_escanteios_total"].round(2)
    out["prev_over105"] = enc["over_10_5"].apply(_pick_over)
    out["real_escanteios"] = enc["total_escanteios"].astype(int)
    out["real_over105"] = (enc["total_escanteios"] > LINHA_ESC).map({True: "Over", False: "Under"})
    out["acerto_over105"] = out["prev_over105"] == out["real_over105"]
    if "lambda_cartoes_total" in enc.columns and "cartoes_over_4_5" in enc.columns and enc["total_cartoes"].notna().any():
        out["prev_lambda_cartoes"] = enc["lambda_cartoes_total"].round(2)
        out["prev_over45_cartoes"] = enc["cartoes_over_4_5"].apply(_pick_over)
        out["real_cartoes"] = pd.to_numeric(enc["total_cartoes"], errors="coerce").round(0).astype("Int64")
        out["real_over45_cartoes"] = pd.Series(pd.NA, index=out.index, dtype="object")
        mask_valid = out["real_cartoes"].notna()
        out.loc[mask_valid, "real_over45_cartoes"] = np.where(
            out.loc[mask_valid, "real_cartoes"] > LINHA_CARTOES,
            "Over",
            "Under",
        )
        out["acerto_over45_cartoes"] = out["prev_over45_cartoes"] == out["real_over45_cartoes"]
    if {
        "lambda_finalizacoes_no_gol_total",
        "fng_over_8_5",
        "total_finalizacoes_no_gol",
    }.issubset(enc.columns):
        out["prev_lambda_fng"] = enc["lambda_finalizacoes_no_gol_total"].round(2)
        out["prev_over85_fng"] = enc["fng_over_8_5"].apply(_pick_over)
        out["real_fng"] = pd.to_numeric(enc["total_finalizacoes_no_gol"], errors="coerce").round(0).astype("Int64")
        out["real_over85_fng"] = pd.Series(pd.NA, index=out.index, dtype="object")
        mask_fng = out["real_fng"].notna()
        out.loc[mask_fng, "real_over85_fng"] = np.where(out.loc[mask_fng, "real_fng"] > LINHA_FNG, "Over", "Under")
        out["acerto_over85_fng"] = out["prev_over85_fng"] == out["real_over85_fng"]
    return out


def calcular_resumo_assertividade(tabela: pd.DataFrame) -> pd.DataFrame:
    """Métricas com baseline ingênuo (sempre Under)."""
    n = len(tabela)
    if n == 0:
        return pd.DataFrame()

    baseline_u25 = (tabela["real_over25"] == "Under").mean()
    baseline_u105 = (tabela["real_over105"] == "Under").mean()
    mask_1x2 = tabela["prev_1x2"].notna()
    n_1x2 = int(mask_1x2.sum())
    ac_1x2 = int(tabela.loc[mask_1x2, "acerto_1x2"].sum()) if n_1x2 else 0

    rows = [
        {
            "mercado": "Gols - MAE |lambda - real|",
            "modelo": round((tabela["prev_lambda_gols"] - tabela["real_gols_total"]).abs().mean(), 3),
            "baseline": None,
        },
        {
            "mercado": f"Over/Under {LINHA_GOLS} gols",
            "modelo": f"{tabela['acerto_over25'].mean() * 100:.1f}% ({int(tabela['acerto_over25'].sum())}/{n})",
            "baseline": f"sempre Under: {baseline_u25 * 100:.1f}%",
        },
        {
            "mercado": "1X2",
            "modelo": f"{ac_1x2 / n_1x2 * 100:.1f}% ({ac_1x2}/{n_1x2})" if n_1x2 else "N/A",
            "baseline": "chute aleatório ~33%",
        },
        {
            "mercado": "Escanteios - MAE |lambda - real|",
            "modelo": round((tabela["prev_lambda_esc"] - tabela["real_escanteios"]).abs().mean(), 3),
            "baseline": None,
        },
        {
            "mercado": f"Over/Under {LINHA_ESC} escanteios",
            "modelo": f"{tabela['acerto_over105'].mean() * 100:.1f}% ({int(tabela['acerto_over105'].sum())}/{n})",
            "baseline": f"sempre Under: {baseline_u105 * 100:.1f}%",
        },
        {
            "mercado": "Taxa prevista Over 10.5",
            "modelo": f"{(tabela['prev_over105'] == 'Over').mean() * 100:.1f}%",
            "baseline": f"real Over: {(tabela['real_over105'] == 'Over').mean() * 100:.1f}%",
        },
    ]
    if {"prev_lambda_cartoes", "real_cartoes", "acerto_over45_cartoes", "prev_over45_cartoes", "real_over45_cartoes"}.issubset(
        tabela.columns
    ):
        baseline_u45 = (tabela["real_over45_cartoes"] == "Under").mean()
        rows.extend(
            [
                {
                    "mercado": "Cartões - MAE |lambda - real|",
                    "modelo": round((tabela["prev_lambda_cartoes"] - tabela["real_cartoes"]).abs().mean(), 3),
                    "baseline": None,
                },
                {
                    "mercado": f"Over/Under {LINHA_CARTOES} cartões",
                    "modelo": (
                        f"{tabela['acerto_over45_cartoes'].mean() * 100:.1f}% "
                        f"({int(tabela['acerto_over45_cartoes'].sum())}/{n})"
                    ),
                    "baseline": f"sempre Under: {baseline_u45 * 100:.1f}%",
                },
                {
                    "mercado": "Taxa prevista Over 4.5 cartões",
                    "modelo": f"{(tabela['prev_over45_cartoes'] == 'Over').mean() * 100:.1f}%",
                    "baseline": f"real Over: {(tabela['real_over45_cartoes'] == 'Over').mean() * 100:.1f}%",
                },
            ]
        )
    if {"prev_lambda_fng", "real_fng", "acerto_over85_fng", "prev_over85_fng", "real_over85_fng"}.issubset(tabela.columns):
        baseline_u85 = (tabela["real_over85_fng"] == "Under").mean()
        rows.extend(
            [
                {
                    "mercado": "Chutes no gol - MAE |lambda - real|",
                    "modelo": round((tabela["prev_lambda_fng"] - tabela["real_fng"]).abs().mean(), 3),
                    "baseline": None,
                },
                {
                    "mercado": f"Over/Under {LINHA_FNG} chutes no gol",
                    "modelo": (
                        f"{tabela['acerto_over85_fng'].mean() * 100:.1f}% "
                        f"({int(tabela['acerto_over85_fng'].sum())}/{n})"
                    ),
                    "baseline": f"sempre Under: {baseline_u85 * 100:.1f}%",
                },
                {
                    "mercado": "Taxa prevista Over 8.5 chutes no gol",
                    "modelo": f"{(tabela['prev_over85_fng'] == 'Over').mean() * 100:.1f}%",
                    "baseline": f"real Over: {(tabela['real_over85_fng'] == 'Over').mean() * 100:.1f}%",
                },
            ]
        )
    return pd.DataFrame(rows)


def executar_avaliacao_temporada_teste(
    caminho_features: Path,
    temporada_teste: int = TEMPORADA_TESTE_PADRAO,
    diretorio_saida: Path | None = None,
    diretorio_modelos: Path | str | None = None,
) -> dict[str, pd.DataFrame]:
    """
    Gera previsão vs real e resumo de assertividade para jogos encerrados.

    Returns:
        Dict com chaves `previsao_vs_real`, `resumo`, `predicoes_completas`.
    """
    from sqlalchemy import text
    from src.database.connection import get_session_factory

    diretorio_saida = diretorio_saida or Path("data/cache")
    diretorio_saida.mkdir(parents=True, exist_ok=True)

    features = pd.read_csv(caminho_features, parse_dates=["data_jogo"])
    pred = gerar_predicoes_avaliacao(
        features,
        temporada_teste=temporada_teste,
        diretorio_modelos=diretorio_modelos,
    )

    session = get_session_factory()()
    try:
        times = pd.read_sql(text("SELECT id, nome FROM times"), session.bind)
    finally:
        session.close()
    nomes = dict(zip(times["id"], times["nome"]))

    tabela = montar_previsao_vs_real(pred, nomes)
    resumo = calcular_resumo_assertividade(tabela)

    path_detalhe = diretorio_saida / f"previsao_vs_real_{temporada_teste}.csv"
    path_resumo = diretorio_saida / f"assertividade_{temporada_teste}.csv"
    tabela.to_csv(path_detalhe, index=False, encoding="utf-8")
    resumo.to_csv(path_resumo, index=False, encoding="utf-8")

    logger.info("Avaliação %s: %d jogos encerrados", temporada_teste, len(tabela))
    logger.info("Detalhe: %s", path_detalhe)
    logger.info("Resumo: %s", path_resumo)

    return {
        "previsao_vs_real": tabela,
        "resumo": resumo,
        "predicoes_completas": pred,
    }
