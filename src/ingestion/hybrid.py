"""
Pipeline híbrido: histórico (soccerdata placar) + estatísticas (SofaScore).

Estratégia:
  - SofaScore (API direta): 2015–2026 com placar + métricas
  - soccerdata BRA.csv: complemento apenas se SofaScore não cobrir anos antigos
"""

from __future__ import annotations

import logging
import os
from typing import Any

from src.ingestion.rapidapi_sofascore import (
    TEMPORADA_TESTE_PADRAO,
    executar_ingestao_sofascore,
)
from src.ingestion.soccerdata_ingest import executar_ingestao_soccerdata

logger = logging.getLogger(__name__)

TEMPORADA_HISTORICO_INICIO = 2016


def executar_pipeline_hibrido(
    forcar_download_soccerdata: bool = False,
    forcar_api_sofa: bool = False,
) -> dict[str, Any]:
    """Executa ingestão híbrida completa."""
    temporada_teste = int(os.getenv("SOFASCORE_TEMPORADA_TESTE", str(TEMPORADA_TESTE_PADRAO)))
    resumo: dict[str, Any] = {"temporada_teste": temporada_teste}

    logger.info("=== Etapa 1/2: SofaScore — máx. temporadas (treino + teste %s) ===", temporada_teste)
    try:
        resumo["sofascore"] = executar_ingestao_sofascore(forcar_api=forcar_api_sofa)
        temporadas_treino = resumo["sofascore"].get("temporadas_treino", [])
        inicio_soccer = TEMPORADA_HISTORICO_INICIO
        fim_soccer = min(temporadas_treino) - 1 if temporadas_treino else temporada_teste - 1
    except Exception as exc:
        logger.error("Falha na ingestão SofaScore: %s", exc)
        resumo["sofascore"] = {"erro": str(exc)}
        fim_soccer = temporada_teste - 1
        inicio_soccer = TEMPORADA_HISTORICO_INICIO

    if fim_soccer >= inicio_soccer:
        temporadas_hist = list(range(inicio_soccer, fim_soccer + 1))
        logger.info(
            "=== Etapa 2/2: Soccerdata placar %s–%s ===",
            temporadas_hist[0],
            temporadas_hist[-1],
        )
        resumo["historico_soccerdata"] = executar_ingestao_soccerdata(
            temporadas=temporadas_hist,
            forcar_download=forcar_download_soccerdata,
        )
        resumo["temporadas_soccerdata"] = temporadas_hist
    else:
        logger.info("Soccerdata omitido (SofaScore cobre o histórico alvo).")
        resumo["historico_soccerdata"] = {"pulado": True}

    return resumo
