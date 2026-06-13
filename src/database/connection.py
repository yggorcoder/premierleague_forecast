"""
Gerenciamento de conexão com o banco de dados.

Suporta SQLite (desenvolvimento) e PostgreSQL (produção) via DATABASE_URL,
mantendo tipagem estrita nos modelos para migração transparente entre SGBDs.
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from src.database.models import Base

# Carrega variáveis do arquivo .env na raiz do projeto (se existir)
_PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(_PROJECT_ROOT / ".env")

DEFAULT_SQLITE_PATH = _PROJECT_ROOT / "data" / "brasileirao.db"
DEFAULT_DATABASE_URL = f"sqlite:///{DEFAULT_SQLITE_PATH.as_posix()}"


def _resolve_database_url() -> str:
    """Retorna a URL de conexão a partir do ambiente ou usa SQLite local."""
    return os.getenv("DATABASE_URL", DEFAULT_DATABASE_URL)


def _ensure_sqlite_parent_dir(database_url: str) -> None:
    """Garante que o diretório do arquivo SQLite exista antes da conexão."""
    if database_url.startswith("sqlite:///"):
        db_path = Path(database_url.replace("sqlite:///", ""))
        db_path.parent.mkdir(parents=True, exist_ok=True)


@lru_cache(maxsize=1)
def get_engine(echo: bool = False) -> Engine:
    """
    Retorna um Engine SQLAlchemy singleton (cacheado).

    Para SQLite, habilita foreign keys e usa check_same_thread=False
    para compatibilidade com scripts e notebooks.
    """
    database_url = _resolve_database_url()
    _ensure_sqlite_parent_dir(database_url)

    connect_args: dict = {}
    if database_url.startswith("sqlite"):
        connect_args["check_same_thread"] = False

    engine = create_engine(
        database_url,
        echo=echo,
        future=True,
        connect_args=connect_args,
    )

    if database_url.startswith("sqlite"):

        @event.listens_for(engine, "connect")
        def _set_sqlite_pragma(dbapi_connection, _connection_record) -> None:
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    return engine


def get_session_factory() -> sessionmaker[Session]:
    """Factory de sessões vinculada ao engine global."""
    return sessionmaker(bind=get_engine(), autoflush=False, autocommit=False)


def _aplicar_migracoes_leves(engine) -> None:
    """Migrações incrementais para bancos SQLite já existentes."""
    if not str(engine.url).startswith("sqlite"):
        return
    with engine.begin() as conn:
        colunas = {row[1] for row in conn.execute(text("PRAGMA table_info(partidas)"))}
        if "competicao" not in colunas:
            conn.execute(
                text(
                    "ALTER TABLE partidas ADD COLUMN competicao VARCHAR(16) "
                    "NOT NULL DEFAULT 'BRA'"
                )
            )


def init_database(drop_existing: bool = False) -> None:
    """
    Cria todas as tabelas definidas nos modelos ORM.

    Args:
        drop_existing: Se True, remove todas as tabelas antes de recriar
                       (uso apenas em desenvolvimento).
    """
    engine = get_engine()
    if drop_existing:
        Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    _aplicar_migracoes_leves(engine)
