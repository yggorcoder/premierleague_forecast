"""
Forma recente: média móvel ponderada dos últimos N jogos encerrados.

Peso crescente em direção ao jogo mais recente (1 … N).
"""

from __future__ import annotations

from typing import Iterable, Optional

import numpy as np
import pandas as pd

from src.features.constants import JANELA_FORMA_RECENTE, STATUS_HISTORICO, pesos_forma_recente
from src.features.metricas import METRICAS_FORMA, coluna_forma
from src.features.schemas import COL_JOGOS_FORMA


def media_movel_ponderada(
    valores: Iterable[float],
    pesos_base: Optional[list[int]] = None,
) -> tuple[Optional[float], int]:
    serie = [float(v) for v in valores if pd.notna(v)]
    if not serie:
        return None, 0

    pesos_full = pesos_base or pesos_forma_recente()
    pesos = pesos_full[: len(serie)]
    media = float(np.average(serie, weights=pesos))
    return media, len(serie)


def aplicar_forma_recente(
    df: pd.DataFrame,
    janela: int = JANELA_FORMA_RECENTE,
) -> pd.DataFrame:
    """
    Adiciona colunas de forma recente sem vazamento de dados futuros.

    Para cada linha (time, partida), considera apenas jogos ENCERRADOS
    anteriores à partida alvo, dentro da mesma temporada.
    """
    resultado = df.copy()
    pesos = pesos_forma_recente(janela)
    metricas = [m for m in METRICAS_FORMA if m in resultado.columns]

    saidas: dict[str, list[Optional[float]]] = {coluna_forma(m): [] for m in metricas}
    lista_n: list[int] = []

    for _, grupo in resultado.groupby(["id_time", "temporada"], sort=False):
        hist: dict[str, list[float]] = {m: [] for m in metricas}

        for _, linha in grupo.iterrows():
            n_jogos = 0
            for metrica in metricas:
                col_saida = coluna_forma(metrica)
                media, n = media_movel_ponderada(hist[metrica][-janela:], pesos)
                saidas[col_saida].append(media)
                n_jogos = max(n_jogos, n)

            lista_n.append(n_jogos)

            if linha["status"] in STATUS_HISTORICO:
                for metrica in metricas:
                    valor = linha.get(metrica)
                    if pd.notna(valor):
                        hist[metrica].append(float(valor))

    for col_saida, valores in saidas.items():
        resultado[col_saida] = valores
    resultado[COL_JOGOS_FORMA] = lista_n

    return resultado
