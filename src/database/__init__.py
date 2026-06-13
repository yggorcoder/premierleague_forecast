"""Camada de persistência: conexão, modelos ORM e inicialização do schema."""

from src.database.connection import get_engine, get_session_factory, init_database
from src.database.models import Base, EstatisticaPartida, Partida, StatusPartida, Time

__all__ = [
    "Base",
    "Time",
    "Partida",
    "EstatisticaPartida",
    "StatusPartida",
    "get_engine",
    "get_session_factory",
    "init_database",
]
