"""
Backfill de estatísticas SofaScore para partidas já persistidas sem stats.

Prioriza temporadas com lacunas (ex.: 2023, 2025) sem rebaixar placares.
"""

from __future__ import annotations

import logging
import os
import time
from typing import Any, Optional

from sqlalchemy import text

from src.database.connection import get_session_factory
from src.ingestion.pipeline import IngestionPipeline
from src.ingestion.rapidapi_sofascore import (
    ID_EVENT_OFFSET,
    RapidApiConfigError,
    RapidApiRateLimitError,
    SofascoreForbiddenError,
    SofascoreUnifiedClient,
    statistics_sofa_para_registros,
)

logger = logging.getLogger(__name__)

_QUERY_LACUNAS = text(
    """
    SELECT p.temporada, p.id_partida, p.id_time_casa, p.id_time_visitante, p.status
    FROM partidas p
    WHERE p.id_partida >= :offset_event
      AND (:temporada IS NULL OR p.temporada = :temporada)
      AND NOT EXISTS (
          SELECT 1 FROM estatisticas_partida e
          WHERE e.id_partida = p.id_partida
            AND e.escanteios IS NOT NULL
      )
    ORDER BY p.temporada, p.data_jogo, p.id_partida
    """
)


def listar_partidas_sem_stats(
    temporada: Optional[int] = None,
    offset_event: int = 950_000_000,
) -> list[dict[str, Any]]:
    """Partidas SofaScore (id alto) sem escanteios preenchidos."""
    session = get_session_factory()()
    try:
        df = __import__("pandas").read_sql(
            _QUERY_LACUNAS,
            session.bind,
            params={"temporada": temporada, "offset_event": offset_event},
        )
        return df.to_dict("records")
    finally:
        session.close()


def diagnostico_lacunas() -> list[dict[str, Any]]:
    """Resumo de partidas sem stats por temporada."""
    session = get_session_factory()()
    try:
        q = text(
            """
            SELECT p.temporada,
                   COUNT(*) AS partidas,
                   SUM(CASE WHEN e.escanteios IS NULL THEN 1 ELSE 0 END) AS sem_escanteios
            FROM partidas p
            LEFT JOIN estatisticas_partida e
              ON e.id_partida = p.id_partida AND e.id_time = p.id_time_casa
            WHERE p.id_partida >= 950000000
            GROUP BY p.temporada
            ORDER BY p.temporada
            """
        )
        import pandas as pd

        return pd.read_sql(q, session.bind).to_dict("records")
    finally:
        session.close()


def executar_backfill_estatisticas(
    temporadas: Optional[list[int]] = None,
    forcar_api: bool = False,
    limite: Optional[int] = None,
) -> dict[str, Any]:
    """
    Busca stats apenas para jogos já no banco que ainda não têm escanteios.

    Respeita SOFASCORE_MAX_403_SEGUIDOS e pausa entre temporadas.
    """
    from src.ingestion.schemas import EstatisticaPartidaDTO, PacoteIngestaoDTO

    alvo = temporadas or [row["temporada"] for row in diagnostico_lacunas() if row["sem_escanteios"] > 0]
    if not alvo:
        logger.info("Nenhuma temporada com lacunas de estatísticas.")
        return {"contadores": {"estatisticas": 0}, "temporadas": []}

    try:
        client = SofascoreUnifiedClient()
    except RapidApiConfigError as exc:
        logger.error("%s", exc)
        return {"erro": str(exc), "contadores": {"estatisticas": 0}}

    pipeline = IngestionPipeline()
    contadores = {"estatisticas": 0}
    falhas: list[dict[str, Any]] = []
    max_403 = int(os.getenv("SOFASCORE_MAX_403_SEGUIDOS", "5"))
    pausa_entre = float(os.getenv("SOFASCORE_PAUSE_BETWEEN_SEASONS", "15"))

    for idx, temporada in enumerate(sorted(set(alvo))):
        if idx > 0 and pausa_entre > 0:
            time.sleep(pausa_entre)

        pendentes = listar_partidas_sem_stats(temporada=temporada)
        if limite:
            pendentes = pendentes[:limite]
        if not pendentes:
            continue

        logger.info(
            "Backfill temp %s: %d partidas sem stats",
            temporada,
            len(pendentes),
        )
        bloqueios = 0
        dto_list: list[EstatisticaPartidaDTO] = []

        for i, row in enumerate(pendentes, start=1):
            raw_event = int(row["id_partida"]) - ID_EVENT_OFFSET
            id_partida = int(row["id_partida"])
            id_casa = int(row["id_time_casa"])
            id_fora = int(row["id_time_visitante"])

            if i % 20 == 1:
                logger.info("Backfill %s (%d/%d) evento %s", temporada, i, len(pendentes), raw_event)

            try:
                payload = client.event_statistics(raw_event, forcar_api=forcar_api)
            except SofascoreForbiddenError:
                bloqueios += 1
                if bloqueios >= max_403:
                    logger.warning("Backfill temp %s interrompido por 403.", temporada)
                    falhas.append({"temporada": temporada, "tipo": "403"})
                    break
                continue
            except RapidApiRateLimitError as exc:
                falhas.append({"temporada": temporada, "tipo": "rate_limit", "erro": str(exc)})
                break
            except Exception as exc:
                logger.debug("Sem stats evento %s: %s", raw_event, exc)
                continue

            bloqueios = 0
            for reg in statistics_sofa_para_registros(id_partida, id_casa, id_fora, payload):
                dto_list.append(EstatisticaPartidaDTO(**reg))

            if len(dto_list) >= 40:
                pacote = PacoteIngestaoDTO(estatisticas=dto_list)
                res = pipeline.executar_pacote(pacote)
                contadores["estatisticas"] += res["contadores"]["estatisticas"]
                dto_list.clear()

        if dto_list:
            pacote = PacoteIngestaoDTO(estatisticas=dto_list)
            res = pipeline.executar_pacote(pacote)
            contadores["estatisticas"] += res["contadores"]["estatisticas"]

    return {"contadores": contadores, "temporadas": alvo, "falhas": falhas}
