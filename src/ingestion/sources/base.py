"""
Interface abstrata para fontes de dados.

Novas integrações (API-Football, Soccerdata) devem implementar `DataSource`
e retornar estruturas brutas padronizadas para os transformers.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any


class DataSource(ABC):
    """Contrato mínimo de uma fonte de extração de dados esportivos."""

    @abstractmethod
    def extrair_times(self) -> list[dict[str, Any]]:
        """Retorna lista de registros brutos de clubes."""

    @abstractmethod
    def extrair_partidas(self, temporada: int | None = None) -> list[dict[str, Any]]:
        """Retorna lista de registros brutos de partidas."""

    @abstractmethod
    def extrair_estatisticas(self, temporada: int | None = None) -> list[dict[str, Any]]:
        """Retorna lista de registros brutos de estatísticas por time/partida."""

    def extrair_tudo(self, temporada: int | None = None) -> dict[str, list[dict[str, Any]]]:
        """Conveniência: extrai todas as entidades em um único dict."""
        return {
            "times": self.extrair_times(),
            "partidas": self.extrair_partidas(temporada=temporada),
            "estatisticas": self.extrair_estatisticas(temporada=temporada),
        }
