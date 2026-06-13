"""
Sinais de escalação proxy (grátis, offline) a partir do histórico no banco.

Quando FBref bloqueia scraping, usamos desempenho recente do time como proxy de
força do XI e queda vs baseline como proxy de desfalques.
"""

from __future__ import annotations

from pathlib import Path
from typing import Iterable

import numpy as np
import pandas as pd
from sqlalchemy import text
from sqlalchemy.orm import Session

from src.database.connection import get_session_factory
from src.ingestion.soccerdata_ingest import _normalizar_nome_time

_JANELA = 5

_QUERY_PARTIDAS_EPL = text(
    """
    SELECT
        p.temporada,
        p.data_jogo,
        tc.nome AS mandante_nome,
        tv.nome AS visitante_nome,
        p.status,
        ec.finalizacoes_no_gol AS casa_fng,
        ev.finalizacoes_no_gol AS visitante_fng,
        p.gols_casa,
        p.gols_visitante,
        ec.escanteios AS casa_esc,
        ev.escanteios AS visitante_esc
    FROM partidas p
    JOIN times tc ON tc.id = p.id_time_casa
    JOIN times tv ON tv.id = p.id_time_visitante
    LEFT JOIN estatisticas_partida ec
        ON ec.id_partida = p.id_partida AND ec.id_time = p.id_time_casa
    LEFT JOIN estatisticas_partida ev
        ON ev.id_partida = p.id_partida AND ev.id_time = p.id_time_visitante
    WHERE p.competicao = 'EPL'
    ORDER BY p.data_jogo, p.temporada
    """
)


def _forma_mmp5(serie: pd.Series) -> pd.Series:
    return (
        serie.shift(1)
        .rolling(_JANELA, min_periods=1)
        .apply(lambda x: np.average(x, weights=np.arange(1, len(x) + 1)), raw=True)
    )


def _normalizar_0_1(serie: pd.Series) -> pd.Series:
    min_v = serie.min()
    max_v = serie.max()
    if pd.isna(min_v) or pd.isna(max_v) or max_v <= min_v:
        return pd.Series(0.5, index=serie.index, dtype=float)
    return (serie - min_v) / (max_v - min_v)


def _calcular_sinais_time(df_time: pd.DataFrame) -> pd.DataFrame:
    df = df_time.sort_values("data_jogo").copy()
    df["forma_gols"] = _forma_mmp5(df["gols"].astype(float))
    df["forma_fng"] = _forma_mmp5(df["fng"].astype(float))
    df["forma_esc"] = _forma_mmp5(df["esc"].astype(float))

    for col in ("forma_gols", "forma_fng", "forma_esc"):
        df[f"{col}_norm"] = _normalizar_0_1(df[col])

    df["forca_proxy"] = df[["forma_gols_norm", "forma_fng_norm", "forma_esc_norm"]].mean(axis=1)

    baseline = df[["forma_gols", "forma_fng", "forma_esc"]].median()
    quedas = (
        (df["forma_gols"] < baseline["forma_gols"] * 0.85).astype(int)
        + (df["forma_fng"] < baseline["forma_fng"] * 0.85).astype(int)
        + (df["forma_esc"] < baseline["forma_esc"] * 0.85).astype(int)
    )
    df["desfalques_proxy"] = quedas.clip(0, 3)

    return df


def _calcular_sinais_grupo(g: pd.DataFrame) -> pd.DataFrame:
    temporada, team_nome = g.name
    return _calcular_sinais_time(g).assign(temporada=temporada, team_nome=team_nome)


def _carregar_partidas_epl(session: Session, temporadas: Iterable[int]) -> pd.DataFrame:
    df = pd.read_sql(_QUERY_PARTIDAS_EPL, session.bind)
    anos = sorted({int(x) for x in temporadas})
    df = df[df["temporada"].isin(anos)].copy()
    df["data_jogo"] = pd.to_datetime(df["data_jogo"]).dt.normalize()
    return df


def gerar_sinais_lineup_proxy(
    temporadas: Iterable[int],
    destino_csv: Path | None = None,
) -> pd.DataFrame:
    seasons = sorted({int(x) for x in temporadas})
    if not seasons:
        raise ValueError("Informe ao menos uma temporada.")

    session = get_session_factory()()
    try:
        partidas = _carregar_partidas_epl(session, seasons)
    finally:
        session.close()

    if partidas.empty:
        raise ValueError("Nenhuma partida EPL encontrada para as temporadas informadas.")

    casa_rows = pd.DataFrame(
        {
            "temporada": partidas["temporada"],
            "data_jogo": partidas["data_jogo"],
            "mandante_nome": partidas["mandante_nome"],
            "visitante_nome": partidas["visitante_nome"],
            "team_nome": partidas["mandante_nome"],
            "mando": "casa",
            "gols": partidas["gols_casa"],
            "fng": partidas["casa_fng"],
            "esc": partidas["casa_esc"],
        }
    )
    fora_rows = pd.DataFrame(
        {
            "temporada": partidas["temporada"],
            "data_jogo": partidas["data_jogo"],
            "mandante_nome": partidas["mandante_nome"],
            "visitante_nome": partidas["visitante_nome"],
            "team_nome": partidas["visitante_nome"],
            "mando": "fora",
            "gols": partidas["gols_visitante"],
            "fng": partidas["visitante_fng"],
            "esc": partidas["visitante_esc"],
        }
    )
    long_df = pd.concat([casa_rows, fora_rows], ignore_index=True)
    long_df[["gols", "fng", "esc"]] = long_df[["gols", "fng", "esc"]].apply(
        pd.to_numeric, errors="coerce"
    )

    sinais = (
        long_df.groupby(["temporada", "team_nome"], group_keys=False)
        .apply(_calcular_sinais_grupo, include_groups=False)
        .reset_index(drop=True)
    )

    casa = sinais[sinais["mando"] == "casa"][
        [
            "temporada",
            "data_jogo",
            "mandante_nome",
            "visitante_nome",
            "forca_proxy",
            "desfalques_proxy",
        ]
    ].rename(
        columns={
            "forca_proxy": "forca_xi_casa",
            "desfalques_proxy": "desfalques_chave_casa",
        }
    )
    fora = sinais[sinais["mando"] == "fora"][
        ["temporada", "data_jogo", "mandante_nome", "visitante_nome", "forca_proxy", "desfalques_proxy"]
    ].rename(
        columns={
            "forca_proxy": "forca_xi_visitante",
            "desfalques_proxy": "desfalques_chave_visitante",
        }
    )
    final = casa.merge(
        fora,
        on=["temporada", "data_jogo", "mandante_nome", "visitante_nome"],
        how="inner",
    )
    final["mandante_nome"] = final["mandante_nome"].astype(str).map(_normalizar_nome_time)
    final["visitante_nome"] = final["visitante_nome"].astype(str).map(_normalizar_nome_time)
    final = final.round(
        {
            "forca_xi_casa": 3,
            "forca_xi_visitante": 3,
            "desfalques_chave_casa": 0,
            "desfalques_chave_visitante": 0,
        }
    ).drop_duplicates()

    if destino_csv is not None:
        destino_csv.parent.mkdir(parents=True, exist_ok=True)
        final.to_csv(destino_csv, index=False, encoding="utf-8")
    return final
