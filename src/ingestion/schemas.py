"""
Contratos de dados (DTOs) da camada de ingestão.

Desacopla o formato retornado por APIs externas (API-Football, Soccerdata, etc.)
dos modelos ORM, facilitando testes unitários e troca de provedores.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any, Optional


@dataclass(frozen=True, slots=True)
class TimeDTO:
    """Representação normalizada de um clube."""

    id: int
    nome: str
    sigla: str
    estado: Optional[str] = None


@dataclass(frozen=True, slots=True)
class PartidaDTO:
    """Representação normalizada de uma partida."""

    id_partida: int
    temporada: int
    rodada: int
    id_time_casa: int
    id_time_visitante: int
    data_jogo: date
    status: str
    gols_casa: Optional[int] = None
    gols_visitante: Optional[int] = None
    competicao: str = "BRA"


@dataclass(frozen=True, slots=True)
class EstatisticaPartidaDTO:
    """Métricas coletivas de um time em uma partida."""

    id_partida: int
    id_time: int
    posse_bola: Optional[float] = None
    finalizacoes: Optional[int] = None
    finalizacoes_no_gol: Optional[int] = None
    escanteios: Optional[int] = None
    faltas: Optional[int] = None
    cartoes_amarelos: Optional[int] = None
    cartoes_vermelhos: Optional[int] = None
    grandes_chances_criadas: Optional[int] = None
    xg: Optional[float] = None


@dataclass
class PacoteIngestaoDTO:
    """
    Pacote completo para uma execução de ETL.

    Permite carregar times, partidas e estatísticas em uma única transação.
    """

    times: list[TimeDTO] = field(default_factory=list)
    partidas: list[PartidaDTO] = field(default_factory=list)
    estatisticas: list[EstatisticaPartidaDTO] = field(default_factory=list)
    metadados: dict[str, Any] = field(default_factory=dict)
