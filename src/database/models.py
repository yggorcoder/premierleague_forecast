"""
Modelos ORM do domínio de jogos (Fase 1).

Estrutura preparada para extensão futura com tabelas de jogadores
(`jogadores`, `estatisticas_jogador_partida`) no módulo de Scouting.
"""

from __future__ import annotations

import enum
from datetime import date, datetime
from typing import Optional

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    """Classe base declarativa para todos os modelos do projeto."""


class StatusPartida(str, enum.Enum):
    """Estados possíveis de uma partida no ciclo de vida dos dados."""

    AGENDADO = "agendado"
    ENCERRADO = "encerrado"
    ADIADO = "adiado"
    CANCELADO = "cancelado"


class Time(Base):
    """
    Cadastro de clubes do Brasileirão.

    O `id` externo (ex.: API-Football) é a chave primária para facilitar
    reconciliação na ingestão sem tabela de mapeamento adicional.
    """

    __tablename__ = "times"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    nome: Mapped[str] = mapped_column(String(120), nullable=False)
    sigla: Mapped[str] = mapped_column(String(10), nullable=False)
    estado: Mapped[Optional[str]] = mapped_column(String(2), nullable=True)

    partidas_casa: Mapped[list["Partida"]] = relationship(
        back_populates="time_casa",
        foreign_keys="Partida.id_time_casa",
    )
    partidas_visitante: Mapped[list["Partida"]] = relationship(
        back_populates="time_visitante",
        foreign_keys="Partida.id_time_visitante",
    )
    estatisticas: Mapped[list["EstatisticaPartida"]] = relationship(
        back_populates="time",
    )

    __table_args__ = (
        Index("ix_times_nome", "nome"),
        Index("ix_times_sigla", "sigla"),
    )

    def __repr__(self) -> str:
        return f"<Time(id={self.id}, sigla='{self.sigla}')>"


class Partida(Base):
    """
    Partidas da Série A por temporada e rodada.

    Constraint única em (temporada, rodada, id_time_casa, id_time_visitante)
    evita duplicidade lógica mesmo antes do UPSERT na camada de ingestão.
    """

    __tablename__ = "partidas"

    id_partida: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    competicao: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default="BRA",
        server_default="BRA",
    )
    temporada: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    rodada: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    id_time_casa: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("times.id", ondelete="RESTRICT"),
        nullable=False,
    )
    id_time_visitante: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("times.id", ondelete="RESTRICT"),
        nullable=False,
    )
    gols_casa: Mapped[Optional[int]] = mapped_column(SmallInteger, nullable=True)
    gols_visitante: Mapped[Optional[int]] = mapped_column(SmallInteger, nullable=True)
    status: Mapped[StatusPartida] = mapped_column(
        Enum(StatusPartida, name="status_partida", native_enum=False),
        nullable=False,
        default=StatusPartida.AGENDADO,
    )
    data_jogo: Mapped[date] = mapped_column(Date, nullable=False)
    criado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    atualizado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    time_casa: Mapped["Time"] = relationship(
        back_populates="partidas_casa",
        foreign_keys=[id_time_casa],
    )
    time_visitante: Mapped["Time"] = relationship(
        back_populates="partidas_visitante",
        foreign_keys=[id_time_visitante],
    )
    estatisticas: Mapped[list["EstatisticaPartida"]] = relationship(
        back_populates="partida",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        UniqueConstraint(
            "competicao",
            "temporada",
            "rodada",
            "id_time_casa",
            "id_time_visitante",
            name="uq_partida_competicao_temporada_rodada_times",
        ),
        Index("ix_partidas_competicao", "competicao"),
        Index("ix_partidas_competicao_temporada", "competicao", "temporada"),
        CheckConstraint("id_time_casa <> id_time_visitante", name="ck_partida_times_distintos"),
        CheckConstraint("gols_casa IS NULL OR gols_casa >= 0", name="ck_gols_casa_nao_negativo"),
        CheckConstraint(
            "gols_visitante IS NULL OR gols_visitante >= 0",
            name="ck_gols_visitante_nao_negativo",
        ),
        Index("ix_partidas_temporada", "temporada"),
        Index("ix_partidas_data_jogo", "data_jogo"),
        Index("ix_partidas_id_time_casa", "id_time_casa"),
        Index("ix_partidas_id_time_visitante", "id_time_visitante"),
        Index("ix_partidas_status", "status"),
        Index("ix_partidas_temporada_rodada", "temporada", "rodada"),
    )

    def __repr__(self) -> str:
        return (
            f"<Partida(id={self.id_partida}, "
            f"{self.id_time_casa} x {self.id_time_visitante}, "
            f"temp={self.temporada})>"
        )


class EstatisticaPartida(Base):
    """
    Métricas coletivas por time em cada partida (uma linha por time/jogo).

    Unicidade garantida por (id_partida, id_time); id_estatistica é surrogate key.
    """

    __tablename__ = "estatisticas_partida"

    id_estatistica: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    id_partida: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("partidas.id_partida", ondelete="CASCADE"),
        nullable=False,
    )
    id_time: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("times.id", ondelete="RESTRICT"),
        nullable=False,
    )
    posse_bola: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    finalizacoes: Mapped[Optional[int]] = mapped_column(SmallInteger, nullable=True)
    finalizacoes_no_gol: Mapped[Optional[int]] = mapped_column(SmallInteger, nullable=True)
    escanteios: Mapped[Optional[int]] = mapped_column(SmallInteger, nullable=True)
    faltas: Mapped[Optional[int]] = mapped_column(SmallInteger, nullable=True)
    cartoes_amarelos: Mapped[Optional[int]] = mapped_column(SmallInteger, nullable=True)
    cartoes_vermelhos: Mapped[Optional[int]] = mapped_column(SmallInteger, nullable=True)
    grandes_chances_criadas: Mapped[Optional[int]] = mapped_column(SmallInteger, nullable=True)
    xg: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    atualizado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    partida: Mapped["Partida"] = relationship(back_populates="estatisticas")
    time: Mapped["Time"] = relationship(back_populates="estatisticas")

    __table_args__ = (
        UniqueConstraint("id_partida", "id_time", name="uq_estatistica_partida_time"),
        CheckConstraint(
            "posse_bola IS NULL OR (posse_bola >= 0 AND posse_bola <= 100)",
            name="ck_posse_bola_percentual",
        ),
        CheckConstraint("xg IS NULL OR xg >= 0", name="ck_xg_nao_negativo"),
        Index("ix_estatisticas_id_partida", "id_partida"),
        Index("ix_estatisticas_id_time", "id_time"),
        Index("ix_estatisticas_partida_time", "id_partida", "id_time"),
    )

    def __repr__(self) -> str:
        return f"<EstatisticaPartida(partida={self.id_partida}, time={self.id_time})>"
