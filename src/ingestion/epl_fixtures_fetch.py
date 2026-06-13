"""
Captura de jogos futuros da Premier League (calendário real).

Fonte principal: JSON público do Fixture Download (atualizado com rodadas reais).
Não depende de placar no mirror GitHub — só partidas sem resultado ainda.
"""

from __future__ import annotations

import logging
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

import pandas as pd
import requests

from src.ingestion.fixtures_csv import executar_importacao_fixtures
from src.ingestion.soccerdata_ingest import _normalizar_nome_time

logger = logging.getLogger(__name__)

# Nomes do feed → football-data / nosso banco
_ALIASES_EPL: dict[str, str] = {
    "Man Utd": "Man United",
    "Manchester United": "Man United",
    "Manchester City": "Man City",
    "Spurs": "Tottenham",
    "Tottenham Hotspur": "Tottenham",
    "West Ham United": "West Ham",
    "Wolverhampton Wanderers": "Wolves",
    "Wolverhampton": "Wolves",
    "Brighton & Hove Albion": "Brighton",
    "Brighton and Hove Albion": "Brighton",
    "Nottingham Forest": "Nott'm Forest",
    "AFC Bournemouth": "Bournemouth",
    "Newcastle United": "Newcastle",
    "Leicester City": "Leicester",
    "Ipswich Town": "Ipswich",
    "Luton Town": "Luton",
    "Sheffield United": "Sheffield United",
    "Sheffield Utd": "Sheffield United",
}

_URL_POR_TEMPORADA: dict[int, str] = {
    2024: "https://fixturedownload.com/feed/json/epl-2024",
    2025: "https://fixturedownload.com/feed/json/epl-2025",
    2026: "https://fixturedownload.com/feed/json/epl-2026",
}

_HEADERS = {"User-Agent": "futebol-proj/1.0 (+fixtures; educational)"}


def temporada_epl_em_andamento(ref: Optional[datetime] = None) -> int:
    """
    Ano de início da temporada europeia em curso (ex.: jan/2026 → 2025 = 25/26).
    """
    ref = ref or datetime.now()
    if ref.month >= 8:
        return ref.year
    if ref.month <= 5:
        return ref.year - 1
    return ref.year - 1


def temporada_epl_proxima_fixtures(ref: Optional[datetime] = None) -> int:
    """
    Temporada a buscar no feed para a *próxima* rodada.
    Jun–Jul: temporada seguinte (ex.: jun/2026 → 2026 = 26/27, quando o feed existir).
    """
    ref = ref or datetime.now()
    if ref.month >= 8:
        return ref.year
    if ref.month <= 5:
        return ref.year - 1
    return ref.year


def expirar_agendados_passados(
    competicao: str = "EPL",
    temporada: Optional[int] = None,
) -> int:
    """Remove do banco partidas agendadas cuja data já passou (calendário obsoleto)."""
    from datetime import date

    from sqlalchemy import delete

    from src.database.connection import get_session_factory
    from src.database.models import Partida

    hoje = date.today()
    session = get_session_factory()()
    try:
        stmt = delete(Partida).where(
            Partida.competicao == competicao,
            Partida.status == "agendado",
            Partida.data_jogo < hoje,
        )
        if temporada is not None:
            stmt = stmt.where(Partida.temporada == temporada)
        res = session.execute(stmt)
        session.commit()
        removidos = res.rowcount or 0
        if removidos:
            logger.info(
                "Removidos %d jogos agendados com data passada (%s).",
                removidos,
                competicao,
            )
        return removidos
    finally:
        session.close()


def _limpar_agendados_temporada(competicao: str, temporada: int) -> int:
    """Remove fixtures agendadas antigas da mesma temporada antes de recarregar."""
    from sqlalchemy import delete

    from src.database.connection import get_session_factory
    from src.database.models import Partida

    session = get_session_factory()()
    try:
        stmt = delete(Partida).where(
            Partida.competicao == competicao,
            Partida.temporada == temporada,
            Partida.status == "agendado",
        )
        res = session.execute(stmt)
        session.commit()
        removidos = res.rowcount or 0
        if removidos:
            logger.info("Removidas %d partidas agendadas antigas (%s %s).", removidos, competicao, temporada)
        return removidos
    finally:
        session.close()


def normalizar_time_epl(nome: str) -> str:
    limpo = _normalizar_nome_time(nome)
    return _ALIASES_EPL.get(limpo, limpo)


def _url_feed(ano_inicio: int) -> str:
    if ano_inicio in _URL_POR_TEMPORADA:
        return _URL_POR_TEMPORADA[ano_inicio]
    return f"https://fixturedownload.com/feed/json/epl-{ano_inicio}"


def _parse_utc(iso: str) -> datetime:
    return datetime.fromisoformat(iso.replace("Z", "+00:00"))


def baixar_feed_temporada(ano_inicio: int, timeout: int = 30) -> list[dict[str, Any]]:
    url = _url_feed(ano_inicio)
    logger.info("Baixando calendário: %s", url)
    resposta = requests.get(url, headers=_HEADERS, timeout=timeout)
    resposta.raise_for_status()
    try:
        dados = resposta.json()
    except ValueError as exc:
        raise FileNotFoundError(
            f"Feed indisponível para temporada {ano_inicio} ({url}). "
            "O calendário 26/27 pode ainda não ter sido publicado (tente após agosto)."
        ) from exc
    if not isinstance(dados, list):
        raise ValueError(f"Resposta inesperada de {url}")
    return dados


def filtrar_proximas_partidas(
    feed: list[dict[str, Any]],
    rodada: Optional[int] = None,
    apenas_futuras: bool = True,
) -> list[dict[str, Any]]:
    """
    Retorna jogos sem placar (agendados). Se `rodada` for None, usa a menor rodada futura.
    """
    agora = datetime.now(timezone.utc)
    candidatas: list[dict[str, Any]] = []

    for item in feed:
        if item.get("HomeTeamScore") is not None or item.get("AwayTeamScore") is not None:
            continue
        dt = _parse_utc(item["DateUtc"])
        if apenas_futuras and dt <= agora:
            continue
        candidatas.append(item)

    if not candidatas:
        return []

    if rodada is None:
        rodada = min(int(x["RoundNumber"]) for x in candidatas)

    return [x for x in candidatas if int(x["RoundNumber"]) == rodada]


def feed_para_dataframe(
    partidas: list[dict[str, Any]],
    temporada: int,
) -> pd.DataFrame:
    linhas = []
    for p in partidas:
        dt = _parse_utc(p["DateUtc"])
        linhas.append(
            {
                "data": dt.strftime("%Y-%m-%d"),
                "rodada": int(p["RoundNumber"]),
                "mandante": normalizar_time_epl(p["HomeTeam"]),
                "visitante": normalizar_time_epl(p["AwayTeam"]),
                "temporada": temporada,
            }
        )
    return pd.DataFrame(linhas)


def salvar_csv_fixtures(df: pd.DataFrame, destino: Path) -> Path:
    destino.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(destino, index=False, encoding="utf-8")
    logger.info("CSV de fixtures salvo em %s (%d jogos)", destino, len(df))
    return destino


def executar_busca_fixtures(
    liga: str = "EPL",
    temporada: Optional[int] = None,
    rodada: Optional[int] = None,
    importar_banco: bool = True,
    caminho_csv: Optional[Path] = None,
) -> dict[str, Any]:
    """
    Busca próxima rodada real, grava CSV e opcionalmente importa como agendado.
    """
    if liga.upper() != "EPL":
        raise ValueError("Por enquanto só EPL está implementado (fixturedownload).")

    expirar_agendados_passados(liga.upper())

    env_temp = os.getenv("EPL_TEMPORADA_ATIVA")
    temp = temporada or (int(env_temp) if env_temp else temporada_epl_proxima_fixtures())

    candidatos = [temp]
    prox = temporada_epl_proxima_fixtures()
    if prox not in candidatos:
        candidatos.append(prox)
    em_andamento = temporada_epl_em_andamento()
    if em_andamento not in candidatos:
        candidatos.append(em_andamento)

    partidas: list[dict[str, Any]] = []
    temp_usada = temp
    ultimo_erro: Exception | None = None

    for ano in candidatos:
        try:
            feed = baixar_feed_temporada(ano)
            partidas = filtrar_proximas_partidas(feed, rodada=rodada)
            if partidas:
                temp_usada = ano
                break
        except (FileNotFoundError, requests.HTTPError, ValueError) as exc:
            ultimo_erro = exc
            logger.warning("Temporada %s indisponível ou sem jogos futuros: %s", ano, exc)

    if not partidas:
        msg = (
            f"Nenhum jogo futuro sem placar encontrado (tentado: {candidatos}). "
            "A temporada 25/26 já terminou (jun/2026). O feed 26/27 (epl-2026) ainda não está "
            "publicado no Fixture Download — volte a rodar após ~agosto/2026 ou importe um CSV manual."
        )
        if ultimo_erro:
            raise FileNotFoundError(msg) from ultimo_erro
        raise FileNotFoundError(msg)

    df = feed_para_dataframe(partidas, temp_usada)
    destino = caminho_csv or (
        Path(__file__).resolve().parents[2]
        / "data"
        / "raw"
        / "europe"
        / "fixtures_proxima_rodada.csv"
    )
    salvar_csv_fixtures(df, destino)

    resultado: dict[str, Any] = {
        "temporada": temp_usada,
        "rodada": int(df["rodada"].iloc[0]),
        "partidas": len(df),
        "csv": str(destino),
        "jogos": df.to_dict(orient="records"),
    }

    if importar_banco:
        os.environ["COMPETICAO"] = "EPL"
        _limpar_agendados_temporada(liga.upper(), temp_usada)
        imp = executar_importacao_fixtures(destino, liga="EPL", temporada=temp_usada)
        resultado["importacao"] = imp["contadores"]

    return resultado
