"""
Carregamento da visão longa time × partida a partir do banco.

Uma linha por participante de cada jogo, com métricas de volume e
estatísticas avançadas (xG, posse, finalizações) quando disponíveis.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Optional

import pandas as pd
import requests
from sqlalchemy import text
from sqlalchemy.orm import Session
from src.ingestion.soccerdata_ingest import _normalizar_nome_time

_QUERY_VISTA_TIME_PARTIDA = text(
    """
    SELECT
        p.id_partida,
        p.competicao,
        p.temporada,
        p.rodada,
        p.data_jogo,
        p.status,
        p.id_time_casa AS id_time,
        'casa' AS mando,
        p.id_time_visitante AS id_adversario,
        p.gols_casa AS gols_marcados,
        p.gols_visitante AS gols_sofridos,
        tc.nome AS mandante_nome,
        tv.nome AS visitante_nome,
        e.escanteios,
        CASE
            WHEN e.cartoes_amarelos IS NULL AND e.cartoes_vermelhos IS NULL THEN NULL
            ELSE COALESCE(e.cartoes_amarelos, 0) + 2 * COALESCE(e.cartoes_vermelhos, 0)
        END AS cartoes,
        e.xg,
        e.posse_bola,
        e.finalizacoes,
        e.finalizacoes_no_gol
    FROM partidas p
    JOIN times tc ON tc.id = p.id_time_casa
    JOIN times tv ON tv.id = p.id_time_visitante
    LEFT JOIN estatisticas_partida e
        ON e.id_partida = p.id_partida AND e.id_time = p.id_time_casa
    WHERE p.competicao = :competicao

    UNION ALL

    SELECT
        p.id_partida,
        p.competicao,
        p.temporada,
        p.rodada,
        p.data_jogo,
        p.status,
        p.id_time_visitante AS id_time,
        'visitante' AS mando,
        p.id_time_casa AS id_adversario,
        p.gols_visitante AS gols_marcados,
        p.gols_casa AS gols_sofridos,
        tc.nome AS mandante_nome,
        tv.nome AS visitante_nome,
        e.escanteios,
        CASE
            WHEN e.cartoes_amarelos IS NULL AND e.cartoes_vermelhos IS NULL THEN NULL
            ELSE COALESCE(e.cartoes_amarelos, 0) + 2 * COALESCE(e.cartoes_vermelhos, 0)
        END AS cartoes,
        e.xg,
        e.posse_bola,
        e.finalizacoes,
        e.finalizacoes_no_gol
    FROM partidas p
    JOIN times tc ON tc.id = p.id_time_casa
    JOIN times tv ON tv.id = p.id_time_visitante
    LEFT JOIN estatisticas_partida e
        ON e.id_partida = p.id_partida AND e.id_time = p.id_time_visitante
    WHERE p.competicao = :competicao
    """
)

_ROOT = Path(__file__).resolve().parents[2]
_RAW_EPL = _ROOT / "data" / "raw" / "europe"
_ODDS_CACHE = _RAW_EPL / "odds_site"
_SITE_BASE = "https://www.football-data.co.uk/mmz4281"
_LINEUPS_FILE = _RAW_EPL / "lineups_signals_epl.csv"


def _temporada_para_pasta(ano_inicio: int) -> str:
    fim = (ano_inicio + 1) % 100
    return f"{ano_inicio % 100:02d}{fim:02d}"


def _carregar_odds_temporada(temporada: int) -> pd.DataFrame:
    """Carrega odds 1X2 e O/U 2.5 da EPL (fonte site, cache local)."""
    _ODDS_CACHE.mkdir(parents=True, exist_ok=True)
    local = _ODDS_CACHE / f"E0_{temporada}.csv"
    if not local.exists():
        url = f"{_SITE_BASE}/{_temporada_para_pasta(temporada)}/E0.csv"
        r = requests.get(url, timeout=40)
        r.raise_for_status()
        local.write_bytes(r.content)

    df = pd.read_csv(local, encoding="latin-1", on_bad_lines="skip")
    if "Date" not in df.columns or "HomeTeam" not in df.columns or "AwayTeam" not in df.columns:
        return pd.DataFrame()

    # Prioriza fechamento CL*, depois Bet365.
    odds_home = "CLH" if "CLH" in df.columns else ("B365H" if "B365H" in df.columns else None)
    odds_draw = "CLD" if "CLD" in df.columns else ("B365D" if "B365D" in df.columns else None)
    odds_away = "CLA" if "CLA" in df.columns else ("B365A" if "B365A" in df.columns else None)
    odds_over = "B365>2.5" if "B365>2.5" in df.columns else None
    odds_under = "B365<2.5" if "B365<2.5" in df.columns else None
    if not all([odds_home, odds_draw, odds_away]):
        return pd.DataFrame()

    out = pd.DataFrame(index=df.index)
    out["temporada"] = int(temporada)
    data_str = df["Date"].astype(str).str.strip()
    parsed = pd.to_datetime(data_str, format="%d/%m/%Y", errors="coerce")
    parsed_alt = pd.to_datetime(data_str, format="%Y-%m-%d", errors="coerce")
    out["data_jogo"] = parsed.fillna(parsed_alt).dt.normalize()
    out["mandante_nome"] = df["HomeTeam"].astype(str).map(_normalizar_nome_time)
    out["visitante_nome"] = df["AwayTeam"].astype(str).map(_normalizar_nome_time)
    out["odds_mandante"] = pd.to_numeric(df[odds_home], errors="coerce")
    out["odds_empate"] = pd.to_numeric(df[odds_draw], errors="coerce")
    out["odds_visitante"] = pd.to_numeric(df[odds_away], errors="coerce")
    if odds_over:
        out["odds_over_2_5"] = pd.to_numeric(df[odds_over], errors="coerce")
    if odds_under:
        out["odds_under_2_5"] = pd.to_numeric(df[odds_under], errors="coerce")
    return out.dropna(subset=["data_jogo", "mandante_nome", "visitante_nome"])


def _adicionar_odds_pre_jogo(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty or "temporada" not in df.columns:
        return df
    if os.getenv("COMPETICAO", "BRA").upper() != "EPL":
        return df

    temporadas = sorted(int(x) for x in df["temporada"].dropna().unique())
    odds_frames = []
    for t in temporadas:
        try:
            odds_df = _carregar_odds_temporada(t)
            if not odds_df.empty:
                odds_frames.append(odds_df)
        except Exception:
            continue
    if not odds_frames:
        return df

    colunas = sorted({c for frame in odds_frames for c in frame.columns})
    odds = pd.concat(
        [frame.reindex(columns=colunas) for frame in odds_frames],
        ignore_index=True,
        sort=False,
    )
    base = df.copy()
    base["mandante_nome"] = base["mandante_nome"].astype(str).map(_normalizar_nome_time)
    base["visitante_nome"] = base["visitante_nome"].astype(str).map(_normalizar_nome_time)
    base["data_jogo"] = pd.to_datetime(base["data_jogo"]).dt.normalize()
    merged = base.merge(
        odds,
        on=["temporada", "data_jogo", "mandante_nome", "visitante_nome"],
        how="left",
    )

    merged = _adicionar_sinais_lineup(merged)
    return merged


def _adicionar_sinais_lineup(df: pd.DataFrame) -> pd.DataFrame:
    """
    Enriquecimento opcional com sinais de escalação/desfalques.

    Formato esperado em `data/raw/europe/lineups_signals_epl.csv`:
      - temporada, data_jogo, mandante_nome, visitante_nome
      - forca_xi_casa, forca_xi_visitante
      - desfalques_chave_casa, desfalques_chave_visitante
    """
    out = df.copy()
    out["lineup_forca_time"] = pd.NA
    out["lineup_desfalques_chave"] = pd.NA

    if not _LINEUPS_FILE.exists():
        return out

    try:
        lineup = pd.read_csv(_LINEUPS_FILE, encoding="utf-8")
    except Exception:
        return out

    obrigatorias = {
        "temporada",
        "data_jogo",
        "mandante_nome",
        "visitante_nome",
        "forca_xi_casa",
        "forca_xi_visitante",
        "desfalques_chave_casa",
        "desfalques_chave_visitante",
    }
    if not obrigatorias.issubset(set(lineup.columns)):
        return out

    lineup = lineup.copy()
    lineup["temporada"] = pd.to_numeric(lineup["temporada"], errors="coerce").astype("Int64")
    lineup["data_jogo"] = pd.to_datetime(lineup["data_jogo"], errors="coerce", utc=True).dt.tz_convert(None).dt.normalize()
    lineup["mandante_nome"] = lineup["mandante_nome"].astype(str).map(_normalizar_nome_time)
    lineup["visitante_nome"] = lineup["visitante_nome"].astype(str).map(_normalizar_nome_time)
    for c in (
        "forca_xi_casa",
        "forca_xi_visitante",
        "desfalques_chave_casa",
        "desfalques_chave_visitante",
    ):
        lineup[c] = pd.to_numeric(lineup[c], errors="coerce")

    out["temporada"] = pd.to_numeric(out["temporada"], errors="coerce").astype("Int64")
    out["data_jogo"] = pd.to_datetime(out["data_jogo"], errors="coerce", utc=True).dt.tz_convert(None).dt.normalize()
    out["mandante_nome"] = out["mandante_nome"].astype(str).map(_normalizar_nome_time)
    out["visitante_nome"] = out["visitante_nome"].astype(str).map(_normalizar_nome_time)

    lineup_merge = lineup.drop(columns=["data_jogo"], errors="ignore").drop_duplicates(
        subset=["temporada", "mandante_nome", "visitante_nome"]
    )

    base = out.merge(
        lineup_merge,
        on=["temporada", "mandante_nome", "visitante_nome"],
        how="left",
    )

    mask_casa = base["mando"] == "casa"
    base.loc[mask_casa, "lineup_forca_time"] = base.loc[mask_casa, "forca_xi_casa"]
    base.loc[~mask_casa, "lineup_forca_time"] = base.loc[~mask_casa, "forca_xi_visitante"]
    base.loc[mask_casa, "lineup_desfalques_chave"] = base.loc[mask_casa, "desfalques_chave_casa"]
    base.loc[~mask_casa, "lineup_desfalques_chave"] = base.loc[
        ~mask_casa, "desfalques_chave_visitante"
    ]
    return base.drop(
        columns=[
            "forca_xi_casa",
            "forca_xi_visitante",
            "desfalques_chave_casa",
            "desfalques_chave_visitante",
        ],
        errors="ignore",
    )


def _adicionar_escanteios_sofridos(df: pd.DataFrame) -> pd.DataFrame:
    """Escanteios concedidos = escanteios do adversário no mesmo jogo."""
    if df.empty or "escanteios" not in df.columns:
        df["escanteios_sofridos"] = pd.NA
        return df

    adversario = df[["id_partida", "id_time", "escanteios"]].rename(
        columns={"id_time": "id_adversario", "escanteios": "escanteios_sofridos"}
    )
    df = df.merge(adversario, on=["id_partida", "id_adversario"], how="left")

    if "cartoes" in df.columns:
        adv_cartoes = df[["id_partida", "id_time", "cartoes"]].rename(
            columns={"id_time": "id_adversario", "cartoes": "cartoes_sofridos"}
        )
        df = df.merge(adv_cartoes, on=["id_partida", "id_adversario"], how="left")

    return df


def carregar_vista_time_partida(
    session: Session,
    temporada: Optional[int] = None,
) -> pd.DataFrame:
    """
    Retorna DataFrame com uma linha por time em cada partida.

    Args:
        session: Sessão SQLAlchemy ativa.
        temporada: Filtra competição (opcional).

    Returns:
        DataFrame ordenado cronologicamente por time.
    """
    competicao = os.getenv("COMPETICAO", "BRA").strip().upper()
    df = pd.read_sql(
        _QUERY_VISTA_TIME_PARTIDA,
        session.bind,
        params={"competicao": competicao},
    )
    df = _adicionar_escanteios_sofridos(df)
    df = _adicionar_odds_pre_jogo(df)

    if temporada is not None:
        df = df[df["temporada"] == temporada].copy()

    df["data_jogo"] = pd.to_datetime(df["data_jogo"])
    df["status"] = df["status"].astype(str).str.lower()

    df = df.sort_values(
        ["id_time", "temporada", "data_jogo", "rodada", "id_partida"],
        kind="mergesort",
    ).reset_index(drop=True)

    return df
