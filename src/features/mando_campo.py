"""
Desempenho histórico por mando de campo na temporada.

Médias pré-jogo separadas para atuações como mandante e visitante.
"""

from __future__ import annotations

from typing import Optional

import pandas as pd

from src.features.constants import STATUS_HISTORICO
from src.features.metricas import (
    METRICAS_FORMA,
    coluna_media_mandante,
    coluna_media_mando_atual,
    coluna_media_visitante,
)
from src.features.schemas import COL_JOGOS_MANDANTE, COL_JOGOS_VISITANTE


def _media_lista(valores: list[float]) -> Optional[float]:
    if not valores:
        return None
    return float(sum(valores) / len(valores))


def aplicar_mando_campo(df: pd.DataFrame) -> pd.DataFrame:
    """Adiciona médias históricas da temporada por mando para cada métrica."""
    resultado = df.copy()
    metricas = [m for m in METRICAS_FORMA if m in resultado.columns]

    saidas_man: dict[str, list[Optional[float]]] = {
        coluna_media_mandante(m): [] for m in metricas
    }
    saidas_vis: dict[str, list[Optional[float]]] = {
        coluna_media_visitante(m): [] for m in metricas
    }
    lista_jm: list[int] = []
    lista_jv: list[int] = []

    for _, grupo in resultado.groupby(["id_time", "temporada"], sort=False):
        hist_casa: dict[str, list[float]] = {m: [] for m in metricas}
        hist_fora: dict[str, list[float]] = {m: [] for m in metricas}

        for _, linha in grupo.iterrows():
            for metrica in metricas:
                saidas_man[coluna_media_mandante(metrica)].append(
                    _media_lista(hist_casa[metrica])
                )
                saidas_vis[coluna_media_visitante(metrica)].append(
                    _media_lista(hist_fora[metrica])
                )
            lista_jm.append(len(hist_casa[metricas[0]]) if metricas else 0)
            lista_jv.append(len(hist_fora[metricas[0]]) if metricas else 0)

            if linha["status"] not in STATUS_HISTORICO:
                continue

            destino = hist_casa if linha["mando"] == "casa" else hist_fora
            for metrica in metricas:
                valor = linha.get(metrica)
                if pd.notna(valor):
                    destino[metrica].append(float(valor))

    for col, valores in {**saidas_man, **saidas_vis}.items():
        resultado[col] = valores
    resultado[COL_JOGOS_MANDANTE] = lista_jm
    resultado[COL_JOGOS_VISITANTE] = lista_jv

    for metrica in metricas:
        col_atual = coluna_media_mando_atual(metrica)
        col_man = coluna_media_mandante(metrica)
        col_vis = coluna_media_visitante(metrica)
        resultado[col_atual] = resultado.apply(
            lambda r, cm=col_man, cv=col_vis: r[cm] if r["mando"] == "casa" else r[cv],
            axis=1,
        )

    return resultado
