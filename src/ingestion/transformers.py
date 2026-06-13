"""
Transformação de registros brutos (dict/JSON/DataFrame) em DTOs tipados.

Ponto único de adaptação quando integrarmos API-Football ou Soccerdata:
basta implementar um parser específico que produza os mesmos DTOs.
"""

from __future__ import annotations

from typing import Any, Iterable

import pandas as pd

from src.ingestion.sanitizers import (
    coalesce_null,
    to_date,
    to_float_or_none,
    to_int_or_none,
)
from src.ingestion.schemas import (
    EstatisticaPartidaDTO,
    PacoteIngestaoDTO,
    PartidaDTO,
    TimeDTO,
)

# Mapeamento flexível de chaves externas -> campos internos (API-agnóstico)
MAPEAMENTO_TIME = {
    "id": ("id", "team_id", "id_time"),
    "nome": ("nome", "name", "team_name"),
    "sigla": ("sigla", "code", "short_name"),
    "estado": ("estado", "state", "uf"),
}

MAPEAMENTO_PARTIDA = {
    "id_partida": ("id_partida", "fixture_id", "id", "match_id"),
    "temporada": ("temporada", "season", "ano"),
    "rodada": ("rodada", "round", "rodada_numero"),
    "id_time_casa": ("id_time_casa", "home_team_id", "home_id"),
    "id_time_visitante": ("id_time_visitante", "away_team_id", "away_id"),
    "gols_casa": ("gols_casa", "home_goals", "goals_home"),
    "gols_visitante": ("gols_visitante", "away_goals", "goals_away"),
    "status": ("status", "match_status"),
    "data_jogo": ("data_jogo", "date", "fixture_date", "data"),
    "competicao": ("competicao", "league", "competition"),
}

MAPEAMENTO_ESTATISTICA = {
    "id_partida": ("id_partida", "fixture_id", "match_id"),
    "id_time": ("id_time", "team_id"),
    "posse_bola": ("posse_bola", "possession", "ball_possession"),
    "finalizacoes": ("finalizacoes", "shots_total", "total_shots"),
    "finalizacoes_no_gol": ("finalizacoes_no_gol", "shots_on_target", "shots_on_goal"),
    "escanteios": ("escanteios", "corners", "corner_kicks"),
    "faltas": ("faltas", "fouls"),
    "cartoes_amarelos": ("cartoes_amarelos", "yellow_cards"),
    "cartoes_vermelhos": ("cartoes_vermelhos", "red_cards"),
    "grandes_chances_criadas": ("grandes_chances_criadas", "big_chances", "big_chances_created"),
    "xg": ("xg", "expected_goals", "xG"),
}


def _extrair_campo(registro: dict[str, Any], aliases: tuple[str, ...]) -> Any:
    """Busca o primeiro alias presente no dicionário de origem."""
    for chave in aliases:
        if chave in registro:
            return registro[chave]
    return None


def _normalizar_registro(registro: dict[str, Any], mapeamento: dict[str, tuple[str, ...]]) -> dict[str, Any]:
    return {
        campo_interno: _extrair_campo(registro, aliases)
        for campo_interno, aliases in mapeamento.items()
    }


def registro_para_time(dados: dict[str, Any]) -> TimeDTO:
    """Converte um dict bruto em TimeDTO com validação mínima."""
    campos = _normalizar_registro(dados, MAPEAMENTO_TIME)
    time_id = to_int_or_none(campos["id"])
    nome = coalesce_null(campos["nome"])
    sigla = coalesce_null(campos["sigla"])

    if time_id is None or not nome or not sigla:
        raise ValueError(f"Registro de time inválido: {dados}")

    return TimeDTO(
        id=time_id,
        nome=str(nome),
        sigla=str(sigla),
        estado=str(campos["estado"]).upper() if campos["estado"] else None,
    )


def registro_para_partida(dados: dict[str, Any]) -> PartidaDTO:
    """Converte um dict bruto em PartidaDTO."""
    campos = _normalizar_registro(dados, MAPEAMENTO_PARTIDA)

    id_partida = to_int_or_none(campos["id_partida"])
    temporada = to_int_or_none(campos["temporada"])
    rodada = to_int_or_none(campos["rodada"])
    id_casa = to_int_or_none(campos["id_time_casa"])
    id_visitante = to_int_or_none(campos["id_time_visitante"])

    if None in (id_partida, temporada, rodada, id_casa, id_visitante):
        raise ValueError(f"Registro de partida incompleto: {dados}")

    return PartidaDTO(
        id_partida=id_partida,  # type: ignore[arg-type]
        temporada=temporada,  # type: ignore[arg-type]
        rodada=rodada,  # type: ignore[arg-type]
        id_time_casa=id_casa,  # type: ignore[arg-type]
        id_time_visitante=id_visitante,  # type: ignore[arg-type]
        data_jogo=to_date(campos["data_jogo"]),
        status=str(coalesce_null(campos["status"], "agendado")),
        gols_casa=to_int_or_none(campos["gols_casa"]),
        gols_visitante=to_int_or_none(campos["gols_visitante"]),
        competicao=str(coalesce_null(campos["competicao"], "BRA")).upper()[:16],
    )


def registro_para_estatistica(dados: dict[str, Any]) -> EstatisticaPartidaDTO:
    """Converte um dict bruto em EstatisticaPartidaDTO."""
    campos = _normalizar_registro(dados, MAPEAMENTO_ESTATISTICA)

    id_partida = to_int_or_none(campos["id_partida"])
    id_time = to_int_or_none(campos["id_time"])
    if id_partida is None or id_time is None:
        raise ValueError(f"Registro de estatística incompleto: {dados}")

    return EstatisticaPartidaDTO(
        id_partida=id_partida,
        id_time=id_time,
        posse_bola=to_float_or_none(campos["posse_bola"]),
        finalizacoes=to_int_or_none(campos["finalizacoes"]),
        finalizacoes_no_gol=to_int_or_none(campos["finalizacoes_no_gol"]),
        escanteios=to_int_or_none(campos["escanteios"]),
        faltas=to_int_or_none(campos["faltas"]),
        cartoes_amarelos=to_int_or_none(campos["cartoes_amarelos"]),
        cartoes_vermelhos=to_int_or_none(campos["cartoes_vermelhos"]),
        grandes_chances_criadas=to_int_or_none(campos["grandes_chances_criadas"]),
        xg=to_float_or_none(campos["xg"]),
    )


def registros_para_pacote(
    times: Iterable[dict[str, Any]] | None = None,
    partidas: Iterable[dict[str, Any]] | None = None,
    estatisticas: Iterable[dict[str, Any]] | None = None,
    metadados: dict[str, Any] | None = None,
) -> PacoteIngestaoDTO:
    """Monta um PacoteIngestaoDTO a partir de listas de registros brutos."""
    pacote = PacoteIngestaoDTO(metadados=metadados or {})

    erros: list[str] = []
    for lista, parser, destino in (
        (times or [], registro_para_time, "times"),
        (partidas or [], registro_para_partida, "partidas"),
        (estatisticas or [], registro_para_estatistica, "estatisticas"),
    ):
        for idx, registro in enumerate(lista):
            try:
                dto = parser(registro)
                getattr(pacote, destino).append(dto)
            except (ValueError, TypeError) as exc:
                erros.append(f"[{destino}#{idx}] {exc}")

    if erros:
        pacote.metadados["erros_parse"] = erros

    return pacote


def dataframe_para_registros(df: pd.DataFrame) -> list[dict[str, Any]]:
    """Converte DataFrame em lista de dicts, substituindo NaN por None."""
    normalizado = df.where(pd.notna(df), None)
    return normalizado.to_dict(orient="records")
