"""
Orquestrador da engenharia de features (Etapa C).

Fluxo: carregar visão time×partida → forma recente → mando de campo → exportar.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

import pandas as pd
from sqlalchemy.orm import Session

from src.database.connection import get_session_factory
from src.features.forma_recente import aplicar_forma_recente
from src.features.loader import carregar_vista_time_partida
from src.features.mando_campo import aplicar_mando_campo
from src.features.metricas import METRICAS_LOADER
from src.features.schemas import COLUNAS_FEATURES

logger = logging.getLogger(__name__)

_COLUNAS_SAIDA_BASE: tuple[str, ...] = (
    "id_partida",
    "id_time",
    "temporada",
    "rodada",
    "data_jogo",
    "mando",
    "id_adversario",
    "status",
    *METRICAS_LOADER,
)


class FeaturePipeline:
    """Pipeline de cálculo e persistência de features dinâmicas."""

    def __init__(self, session_factory=None) -> None:
        self._session_factory = session_factory or get_session_factory()

    def executar(
        self,
        temporada: Optional[int] = None,
        exportar_csv: Optional[Path] = None,
    ) -> pd.DataFrame:
        """
        Calcula features point-in-time para todos os jogos no banco.

        Args:
            temporada: Filtra ano da competição.
            exportar_csv: Caminho opcional para salvar resultado em cache.

        Returns:
            DataFrame com features por (id_partida, id_time).
        """
        session: Session = self._session_factory()
        try:
            logger.info("Carregando visão time×partida (temporada=%s)...", temporada)
            base = carregar_vista_time_partida(session, temporada=temporada)

            if base.empty:
                logger.warning("Nenhum registro encontrado para gerar features.")
                return base

            logger.info("Calculando forma recente (MMP-%d)...", 5)
            com_forma = aplicar_forma_recente(base)

            logger.info("Calculando médias por mando de campo...")
            features = aplicar_mando_campo(com_forma)

            if exportar_csv:
                exportar_csv.parent.mkdir(parents=True, exist_ok=True)
                features.to_csv(exportar_csv, index=False, encoding="utf-8")
                logger.info("Features exportadas para %s", exportar_csv)

            logger.info("Features calculadas para %d linhas.", len(features))
            return self._selecionar_colunas_saida(features)
        finally:
            session.close()

    @staticmethod
    def _selecionar_colunas_saida(df: pd.DataFrame) -> pd.DataFrame:
        """Retorna apenas colunas relevantes para modelagem e auditoria."""
        colunas = [c for c in (*_COLUNAS_SAIDA_BASE, *COLUNAS_FEATURES) if c in df.columns]
        return df[colunas].copy()
