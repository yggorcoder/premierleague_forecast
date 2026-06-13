"""
Repositório de persistência com lógica UPSERT.

Garante idempotência na reexecução do pipeline: inserir se não existir,
atualizar campos mutáveis se o registro já estiver no banco.
"""

from __future__ import annotations

import logging
from typing import Any, Sequence

from sqlalchemy import inspect, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from src.database.models import EstatisticaPartida, Partida, Time
from src.ingestion.sanitizers import clamp_posse_bola, normalize_status
from src.ingestion.schemas import EstatisticaPartidaDTO, PartidaDTO, PacoteIngestaoDTO, TimeDTO

logger = logging.getLogger(__name__)


class IngestionRepository:
    """Operações de escrita idempotentes sobre o schema de jogos."""

    def __init__(self, session: Session) -> None:
        self._session = session

    # ------------------------------------------------------------------ #
    # API pública
    # ------------------------------------------------------------------ #

    def upsert_pacote(self, pacote: PacoteIngestaoDTO) -> dict[str, int]:
        """
        Executa UPSERT em lote na ordem correta de dependências FK.

        Returns:
            Contadores de registros processados por entidade.
        """
        contadores = {"times": 0, "partidas": 0, "estatisticas": 0}

        for time_dto in pacote.times:
            self.upsert_time(time_dto)
            contadores["times"] += 1

        for partida_dto in pacote.partidas:
            self.upsert_partida(partida_dto)
            contadores["partidas"] += 1

        for estatistica_dto in pacote.estatisticas:
            self.upsert_estatistica(estatistica_dto)
            contadores["estatisticas"] += 1

        return contadores

    def upsert_time(self, dto: TimeDTO) -> Time:
        """Insere ou atualiza um clube pelo ID externo."""
        valores = {
            "id": dto.id,
            "nome": dto.nome.strip(),
            "sigla": dto.sigla.strip().upper(),
            "estado": dto.estado.strip().upper() if dto.estado else None,
        }
        self._executar_upsert(
            modelo=Time,
            valores=valores,
            chaves_conflito=["id"],
            colunas_atualizaveis=["nome", "sigla", "estado"],
        )
        return self._session.get(Time, dto.id)  # type: ignore[return-value]

    def upsert_partida(self, dto: PartidaDTO) -> Partida:
        """Insere ou atualiza uma partida pelo ID da partida."""
        valores = {
            "id_partida": dto.id_partida,
            "competicao": dto.competicao,
            "temporada": dto.temporada,
            "rodada": dto.rodada,
            "id_time_casa": dto.id_time_casa,
            "id_time_visitante": dto.id_time_visitante,
            "gols_casa": dto.gols_casa,
            "gols_visitante": dto.gols_visitante,
            "status": normalize_status(dto.status),
            "data_jogo": dto.data_jogo,
        }
        self._executar_upsert(
            modelo=Partida,
            valores=valores,
            chaves_conflito=["id_partida"],
            colunas_atualizaveis=[
                "competicao",
                "temporada",
                "rodada",
                "id_time_casa",
                "id_time_visitante",
                "gols_casa",
                "gols_visitante",
                "status",
                "data_jogo",
            ],
        )
        return self._session.get(Partida, dto.id_partida)  # type: ignore[return-value]

    def upsert_estatistica(self, dto: EstatisticaPartidaDTO) -> EstatisticaPartida:
        """
        Insere ou atualiza estatísticas por par (id_partida, id_time).

        A chave surrogate `id_estatistica` é gerada no insert; em updates
        localizamos o registro existente pela constraint única composta.
        """
        valores = {
            "id_partida": dto.id_partida,
            "id_time": dto.id_time,
            "posse_bola": clamp_posse_bola(dto.posse_bola),
            "finalizacoes": dto.finalizacoes,
            "finalizacoes_no_gol": dto.finalizacoes_no_gol,
            "escanteios": dto.escanteios,
            "faltas": dto.faltas,
            "cartoes_amarelos": dto.cartoes_amarelos,
            "cartoes_vermelhos": dto.cartoes_vermelhos,
            "grandes_chances_criadas": dto.grandes_chances_criadas,
            "xg": dto.xg,
        }

        existente = self._session.execute(
            select(EstatisticaPartida).where(
                EstatisticaPartida.id_partida == dto.id_partida,
                EstatisticaPartida.id_time == dto.id_time,
            )
        ).scalar_one_or_none()

        if existente is None:
            registro = EstatisticaPartida(**valores)
            self._session.add(registro)
            self._session.flush()
            return registro

        for campo, valor in valores.items():
            if campo in {"id_partida", "id_time"}:
                continue
            setattr(existente, campo, valor)
        self._session.flush()
        return existente

    # ------------------------------------------------------------------ #
    # Mecanismo genérico de UPSERT (SQLite / PostgreSQL)
    # ------------------------------------------------------------------ #

    def _executar_upsert(
        self,
        modelo: type,
        valores: dict[str, Any],
        chaves_conflito: Sequence[str],
        colunas_atualizaveis: Sequence[str],
    ) -> None:
        """
        Usa INSERT ... ON CONFLICT DO UPDATE compatível com SQLite e PostgreSQL.

        Para tabelas sem suporte nativo, faz fallback para merge manual.
        """
        dialect_name = self._session.get_bind().dialect.name

        if dialect_name in {"sqlite", "postgresql"}:
            insert_fn = sqlite_insert if dialect_name == "sqlite" else pg_insert
            stmt = insert_fn(modelo).values(**valores)
            update_dict = {col: stmt.excluded[col] for col in colunas_atualizaveis}
            stmt = stmt.on_conflict_do_update(
                index_elements=list(chaves_conflito),
                set_=update_dict,
            )
            self._session.execute(stmt)
            return

        # Fallback genérico (outros dialetos / testes em memória)
        filtros = {k: valores[k] for k in chaves_conflito}
        existente = self._session.execute(select(modelo).filter_by(**filtros)).scalar_one_or_none()

        if existente is None:
            self._session.add(modelo(**valores))
        else:
            for col in colunas_atualizaveis:
                setattr(existente, col, valores[col])
        self._session.flush()
