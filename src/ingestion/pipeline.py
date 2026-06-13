"""
Orquestrador do pipeline ETL (Extract → Transform → Load).

Responsável por coordenar fonte de dados, transformação em DTOs,
validação de integridade referencial e persistência com UPSERT.
"""

from __future__ import annotations

import logging
from contextlib import contextmanager
from typing import Generator, Optional

from sqlalchemy.orm import Session

from src.database.connection import get_session_factory
from src.ingestion.repository import IngestionRepository
from src.ingestion.schemas import PacoteIngestaoDTO
from src.ingestion.sources.base import DataSource
from src.ingestion.transformers import registros_para_pacote

logger = logging.getLogger(__name__)


class IngestionPipeline:
    """
    Pipeline principal de ingestão.

    Exemplo:
        fonte = JsonFileSource("data/raw")
        pipeline = IngestionPipeline()
        resultado = pipeline.executar(fonte, temporada=2025)
    """

    def __init__(self, session_factory=None) -> None:
        self._session_factory = session_factory or get_session_factory()

    @contextmanager
    def _session_scope(self) -> Generator[Session, None, None]:
        """Gerencia commit/rollback automático da sessão SQLAlchemy."""
        session = self._session_factory()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            logger.exception("Falha na ingestão — transação revertida.")
            raise
        finally:
            session.close()

    def executar(
        self,
        fonte: DataSource,
        temporada: Optional[int] = None,
        validar_times_referenciados: bool = True,
    ) -> dict:
        """
        Executa o ETL completo a partir de uma fonte de dados.

        Args:
            fonte: Implementação de DataSource (JSON, API, etc.).
            temporada: Filtra partidas/estatísticas por ano da competição.
            validar_times_referenciados: Garante que times das partidas existam no pacote.

        Returns:
            Dicionário com contadores de carga e metadados de erros de parse.
        """
        logger.info("Iniciando extração da fonte %s", fonte.__class__.__name__)
        brutos = fonte.extrair_tudo(temporada=temporada)

        logger.info(
            "Registros brutos: %d times, %d partidas, %d estatísticas",
            len(brutos["times"]),
            len(brutos["partidas"]),
            len(brutos["estatisticas"]),
        )

        pacote = registros_para_pacote(
            times=brutos["times"],
            partidas=brutos["partidas"],
            estatisticas=brutos["estatisticas"],
            metadados={"temporada_filtro": temporada, "fonte": fonte.__class__.__name__},
        )

        if validar_times_referenciados:
            self._enriquecer_times_ausentes(pacote)

        erros_parse = pacote.metadados.get("erros_parse", [])
        if erros_parse:
            logger.warning("%d registros ignorados por erro de parse.", len(erros_parse))

        with self._session_scope() as session:
            repositorio = IngestionRepository(session)
            contadores = repositorio.upsert_pacote(pacote)

        resultado = {
            "contadores": contadores,
            "erros_parse": erros_parse,
            "metadados": pacote.metadados,
        }
        logger.info("Ingestão concluída: %s", contadores)
        return resultado

    def executar_pacote(self, pacote: PacoteIngestaoDTO) -> dict:
        """Carrega um PacoteIngestaoDTO já montado (útil em testes)."""
        with self._session_scope() as session:
            contadores = IngestionRepository(session).upsert_pacote(pacote)
        return {"contadores": contadores, "metadados": pacote.metadados}

    @staticmethod
    def _enriquecer_times_ausentes(pacote: PacoteIngestaoDTO) -> None:
        """
        Garante que IDs de times referenciados em partidas existam no lote de times.

        Em produção, a API de times deve ser carregada primeiro; este método
        evita violação de FK quando apenas partidas são exportadas.
        """
        ids_conhecidos = {t.id for t in pacote.times}
        ids_necessarios: set[int] = set()

        for partida in pacote.partidas:
            ids_necessarios.update([partida.id_time_casa, partida.id_time_visitante])

        faltantes = ids_necessarios - ids_conhecidos
        for time_id in faltantes:
            logger.warning(
                "Time ID %s referenciado em partida mas ausente no cadastro — "
                "será criado placeholder. Atualize via API de times.",
                time_id,
            )
            from src.ingestion.schemas import TimeDTO

            pacote.times.append(
                TimeDTO(
                    id=time_id,
                    nome=f"Time {time_id}",
                    sigla=f"T{time_id}",
                    estado=None,
                )
            )
