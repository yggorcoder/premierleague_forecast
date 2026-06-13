"""
Importação de jogos futuros (sem placar) via CSV para predição da próxima rodada.

O mirror football-data só traz jogos encerrados; este módulo complementa com calendário.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Optional

import pandas as pd

from src.ingestion.competicao import resolver_liga
from src.ingestion.football_data_europe import (
    gerar_id_partida,
    gerar_id_time,
)
from src.ingestion.pipeline import IngestionPipeline
from src.ingestion.soccerdata_ingest import _normalizar_nome_time
from src.ingestion.transformers import registros_para_pacote

logger = logging.getLogger(__name__)

_COLUNAS_DATA = ("data", "data_jogo", "date")
_COLUNAS_CASA = ("mandante", "home", "hometeam", "casa")
_COLUNAS_FORA = ("visitante", "away", "awayteam", "fora")
_COLUNAS_RODADA = ("rodada", "round", "rodada_num")
_COLUNAS_TEMPORADA = ("temporada", "season")


def _primeira_coluna(df: pd.DataFrame, opcoes: tuple[str, ...]) -> Optional[str]:
    lower = {c.lower(): c for c in df.columns}
    for nome in opcoes:
        if nome in lower:
            return lower[nome]
    return None


def _inferir_temporada_europeia(data: pd.Timestamp) -> int:
    """Ano de início da temporada (ex.: ago/2025 → 2025)."""
    if data.month >= 7:
        return int(data.year)
    return int(data.year) - 1


def carregar_fixtures_csv(caminho: Path) -> pd.DataFrame:
    """Lê CSV de fixtures; aceita cabeçalhos em PT ou EN (football-data)."""
    df = pd.read_csv(caminho, encoding="utf-8-sig")
    df.columns = [str(c).strip() for c in df.columns]

    col_data = _primeira_coluna(df, _COLUNAS_DATA)
    col_casa = _primeira_coluna(df, _COLUNAS_CASA)
    col_fora = _primeira_coluna(df, _COLUNAS_FORA)
    if not col_data or not col_casa or not col_fora:
        raise ValueError(
            f"CSV precisa de data + mandante + visitante. Colunas: {list(df.columns)}"
        )

    col_rodada = _primeira_coluna(df, _COLUNAS_RODADA)
    col_temp = _primeira_coluna(df, _COLUNAS_TEMPORADA)

    out = pd.DataFrame()
    serie_data = df[col_data].astype(str)
    dayfirst = serie_data.str.match(r"^\d{1,2}/").any()
    out["data_jogo"] = pd.to_datetime(serie_data, errors="coerce", dayfirst=dayfirst)
    out["mandante"] = df[col_casa].astype(str).map(_normalizar_nome_time)
    out["visitante"] = df[col_fora].astype(str).map(_normalizar_nome_time)
    out["rodada"] = df[col_rodada].astype(int) if col_rodada else None
    out["temporada"] = df[col_temp].astype(int) if col_temp else None
    out = out.dropna(subset=["data_jogo", "mandante", "visitante"])
    return out


def fixtures_para_registros(
    df: pd.DataFrame,
    liga_codigo: str,
    temporada_padrao: Optional[int] = None,
) -> dict[str, list[dict[str, Any]]]:
    """Converte fixtures em pacote times + partidas (status agendado, sem gols)."""
    liga = resolver_liga(liga_codigo)
    times: dict[int, dict[str, Any]] = {}
    partidas: list[dict[str, Any]] = []

    for i, row in enumerate(df.itertuples(index=False)):
        temp = (
            int(row.temporada)
            if getattr(row, "temporada", None) is not None and pd.notna(row.temporada)
            else temporada_padrao or _inferir_temporada_europeia(row.data_jogo)
        )
        rodada = (
            int(row.rodada)
            if getattr(row, "rodada", None) is not None and pd.notna(row.rodada)
            else i + 1
        )
        id_casa = gerar_id_time(row.mandante, liga)
        id_fora = gerar_id_time(row.visitante, liga)
        sigla = lambda n: ("".join(p[0] for p in n.split() if p)[:3].upper() or "T")[:10]

        times[id_casa] = {"id": id_casa, "nome": row.mandante, "sigla": sigla(row.mandante), "estado": None}
        times[id_fora] = {"id": id_fora, "nome": row.visitante, "sigla": sigla(row.visitante), "estado": None}

        data_str = row.data_jogo.strftime("%Y-%m-%d")
        id_partida = gerar_id_partida(liga, temp, data_str, id_casa, id_fora)
        partidas.append(
            {
                "id_partida": id_partida,
                "temporada": temp,
                "rodada": rodada,
                "id_time_casa": id_casa,
                "id_time_visitante": id_fora,
                "gols_casa": None,
                "gols_visitante": None,
                "status": "agendado",
                "data_jogo": data_str,
                "competicao": liga.codigo,
            }
        )

    return {"times": list(times.values()), "partidas": partidas, "estatisticas": []}


def executar_importacao_fixtures(
    caminho: Path,
    liga: str = "EPL",
    temporada: Optional[int] = None,
) -> dict[str, Any]:
    """Carrega CSV e persiste partidas agendadas no banco."""
    df = carregar_fixtures_csv(caminho)
    if df.empty:
        raise ValueError(f"Nenhuma fixture válida em {caminho}")

    pacote = fixtures_para_registros(df, liga, temporada_padrao=temporada)
    dto = registros_para_pacote(
        times=pacote["times"],
        partidas=pacote["partidas"],
        estatisticas=pacote["estatisticas"],
    )
    resultado = IngestionPipeline().executar_pacote(dto)
    contadores = resultado["contadores"]

    logger.info(
        "Fixtures importadas: %d partidas agendadas (liga=%s, arquivo=%s)",
        contadores["partidas"],
        liga.upper(),
        caminho.name,
    )
    return {"contadores": contadores, "partidas": pacote["partidas"]}
