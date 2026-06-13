"""
Ingestão via SofaScore no RapidAPI (sofascore6.p.rapidapi.com).

Cobertura: placar + estatísticas (escanteios, cartões, finalizações, xG, posse).

Configure no `.env`:
    RAPIDAPI_KEY=...
    SOFASCORE_TOURNAMENT_ID=325
    SOFASCORE_TEMPORADA_TESTE=2026   # reservada para avaliação (fora do treino)

Uso:
    python -m src.ingestion.rapidapi_sofascore --probe
    python main.py ingest-sofascore
    python main.py ingest-sofascore --forcar-api
"""

from __future__ import annotations

import json
import logging
import os
import re
import time
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Optional

import requests
from dotenv import load_dotenv

from src.ingestion.sources.base import DataSource

logger = logging.getLogger(__name__)

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(_PROJECT_ROOT / ".env")

DEFAULT_HOST = "sofascore6.p.rapidapi.com"
DEFAULT_BASE_PATH = "/api/sofascore/v1"
SOFASCORE_DIRECT_API = "https://api.sofascore.com/api/v1"
BRASILEIRAO_TOURNAMENT_ID_PADRAO = 325

# IDs internos (evita colisão com soccerdata 700M/800M e API-Football nativos)
ID_TIME_OFFSET = 900_000_000
ID_EVENT_OFFSET = 950_000_000

TEMPORADA_TESTE_PADRAO = 2026
TEMPORADA_HISTORICO_MIN = 2015

_CACHE_DIR = _PROJECT_ROOT / "data" / "raw" / "rapidapi_sofascore"

_STATUS_CODE_PARA_INTERNO: dict[int, str] = {
    0: "agendado",
    6: "agendado",
    7: "agendado",
    31: "agendado",
    100: "encerrado",
    110: "encerrado",
    120: "encerrado",
    60: "adiado",
    70: "cancelado",
    80: "cancelado",
    90: "cancelado",
}

# Chaves/nomes SofaScore → campo interno
_STAT_KEY_PARA_CAMPO: dict[str, str] = {
    "ballpossession": "posse_bola",
    "possession": "posse_bola",
    "totalshots": "finalizacoes",
    "shots": "finalizacoes",
    "shotsontarget": "finalizacoes_no_gol",
    "shotsongoal": "finalizacoes_no_gol",
    "corners": "escanteios",
    "cornerkicks": "escanteios",
    "fouls": "faltas",
    "yellowcards": "cartoes_amarelos",
    "redcards": "cartoes_vermelhos",
    "bigchances": "grandes_chances_criadas",
    "bigchancecreated": "grandes_chances_criadas",
    "expectedgoals": "xg",
    "expected goals": "xg",
}


class RapidApiConfigError(Exception):
    """Chave RapidAPI ausente ou inválida."""


class RapidApiRateLimitError(Exception):
    """Limite RapidAPI após tentativas."""


class SofascoreForbiddenError(Exception):
    """SofaScore retornou 403 — bloqueio anti-bot (não adianta retentar em sequência)."""


class RapidApiSofascoreClient:
    """Cliente HTTP para o wrapper SofaScore6 no RapidAPI."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        host: Optional[str] = None,
        cache_dir: Optional[Path] = None,
        rate_limit_seconds: Optional[float] = None,
        max_retries: int = 3,
    ) -> None:
        self.api_key = (api_key or os.getenv("RAPIDAPI_KEY", "")).strip()
        if not self.api_key:
            raise RapidApiConfigError(
                "RAPIDAPI_KEY não configurada. Assine sofascore6.p.rapidapi.com e "
                "copie a chave X-RapidAPI-Key para o .env."
            )

        self.host = (host or os.getenv("RAPIDAPI_SOFA_HOST", DEFAULT_HOST)).strip()
        self.base_url = f"https://{self.host}{DEFAULT_BASE_PATH}"
        self.cache_dir = Path(
            cache_dir or os.getenv("RAPIDAPI_CACHE_DIR", _CACHE_DIR)
        )
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.rate_limit_seconds = float(
            rate_limit_seconds or os.getenv("RAPIDAPI_RATE_LIMIT_SECONDS", "0.5")
        )
        self.max_retries = max_retries
        self._ultima_req = 0.0
        self._session = requests.Session()
        self._session.headers.update(
            {
                "x-rapidapi-key": self.api_key,
                "x-rapidapi-host": self.host,
                "Content-Type": "application/json",
            }
        )

    def _aguardar(self) -> None:
        delta = time.monotonic() - self._ultima_req
        if delta < self.rate_limit_seconds:
            time.sleep(self.rate_limit_seconds - delta)
        self._ultima_req = time.monotonic()

    def _cache_path(self, nome: str) -> Path:
        return self.cache_dir / nome

    def _ler_cache(self, nome: str) -> Optional[dict[str, Any]]:
        path = self._cache_path(nome)
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
        return None

    def _gravar_cache(self, nome: str, payload: dict[str, Any]) -> None:
        self._cache_path(nome).write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    @staticmethod
    def _log_rate_headers(headers: Any) -> None:
        chaves = (
            "x-ratelimit-requests-limit",
            "x-ratelimit-requests-remaining",
            "x-ratelimit-requests-reset",
        )
        info = {k: headers.get(k) for k in chaves if headers.get(k) is not None}
        if info:
            logger.info("RapidAPI rate limit: %s", info)

    def _get(
        self,
        path: str,
        params: Optional[dict[str, Any]] = None,
        cache_name: Optional[str] = None,
        usar_cache: bool = True,
    ) -> dict[str, Any]:
        if cache_name and usar_cache:
            cached = self._ler_cache(cache_name)
            if cached is not None:
                return cached

        ultimo_erro: Optional[Exception] = None
        for tentativa in range(1, self.max_retries + 1):
            self._aguardar()
            url = f"{self.base_url}{path}"
            try:
                resposta = self._session.get(url, params=params or {}, timeout=60)
                self._log_rate_headers(resposta.headers)

                if resposta.status_code == 401:
                    raise RapidApiConfigError(
                        "RapidAPI 401 — verifique RAPIDAPI_KEY e assinatura SofaScore6."
                    )
                if resposta.status_code == 429:
                    espera = min(2**tentativa, 30)
                    logger.warning("Rate limit 429 — aguardando %ds...", espera)
                    time.sleep(espera)
                    continue

                resposta.raise_for_status()
                payload = resposta.json()

                if cache_name:
                    self._gravar_cache(cache_name, payload)
                return payload

            except requests.RequestException as exc:
                ultimo_erro = exc
                logger.warning("Falha GET %s (tentativa %d): %s", path, tentativa, exc)
                time.sleep(2**tentativa)

        raise RapidApiRateLimitError(
            f"Não foi possível concluir {path} após {self.max_retries} tentativas."
        ) from ultimo_erro

    def search_unique_tournaments(self, query: str, forcar_api: bool = False) -> dict[str, Any]:
        return self._get(
            "/search/unique-tournaments",
            params={"q": query},
            cache_name=f"search_{query.lower()[:40]}.json",
            usar_cache=not forcar_api,
        )

    def list_seasons(self, tournament_id: int, forcar_api: bool = False) -> dict[str, Any]:
        return self._get(
            f"/unique-tournament/{tournament_id}/seasons",
            cache_name=f"seasons_{tournament_id}.json",
            usar_cache=not forcar_api,
        )

    def list_rounds(
        self, tournament_id: int, season_id: int, forcar_api: bool = False
    ) -> dict[str, Any]:
        return self._get(
            f"/unique-tournament/{tournament_id}/season/{season_id}/rounds",
            cache_name=f"rounds_{tournament_id}_{season_id}.json",
            usar_cache=not forcar_api,
        )

    def events_by_round(
        self,
        tournament_id: int,
        season_id: int,
        round_number: int,
        forcar_api: bool = False,
    ) -> dict[str, Any]:
        return self._get(
            f"/unique-tournament/{tournament_id}/season/{season_id}/events/round/{round_number}",
            cache_name=f"events_{tournament_id}_{season_id}_r{round_number}.json",
            usar_cache=not forcar_api,
        )

    def event_statistics(self, event_id: int, forcar_api: bool = False) -> dict[str, Any]:
        return self._get(
            f"/event/{event_id}/statistics",
            cache_name=f"statistics_{event_id}.json",
            usar_cache=not forcar_api,
        )


class SofascoreDirectClient:
    """
    API nativa SofaScore (api.sofascore.com).

    O plano BASIC do RapidAPI só expõe buscas; temporadas, jogos e estatísticas
    vêm da API direta via tls_requests (mesma técnica do soccerdata).
    """

    def __init__(
        self,
        cache_dir: Optional[Path] = None,
        rate_limit_seconds: Optional[float] = None,
        max_retries: int = 2,
    ) -> None:
        self.cache_dir = Path(cache_dir or _CACHE_DIR / "direct")
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.rate_limit_seconds = float(
            rate_limit_seconds or os.getenv("SOFASCORE_RATE_LIMIT_SECONDS", "1.0")
        )
        self.cooldown_403_seconds = int(os.getenv("SOFASCORE_COOLDOWN_SECONDS", "300"))
        self.max_retries = max_retries
        self._ultima_req = 0.0
        self._blocked_until = 0.0
        self._session = self._criar_sessao()

    @staticmethod
    def _criar_sessao() -> Any:
        try:
            import tls_requests

            return tls_requests.Client(
                headers={
                    "User-Agent": (
                        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                        "AppleWebKit/537.36 (KHTML, like Gecko) "
                        "Chrome/120.0.0.0 Safari/537.36"
                    ),
                    "Accept": "application/json",
                    "Referer": "https://www.sofascore.com/",
                }
            )
        except ImportError as exc:
            raise RapidApiConfigError(
                "tls_requests não instalado — execute: pip install tls-requests"
            ) from exc

    def _aguardar(self) -> None:
        delta = time.monotonic() - self._ultima_req
        if delta < self.rate_limit_seconds:
            time.sleep(self.rate_limit_seconds - delta)
        self._ultima_req = time.monotonic()

    def _get(
        self,
        path: str,
        cache_name: Optional[str] = None,
        usar_cache: bool = True,
    ) -> dict[str, Any]:
        if cache_name and usar_cache:
            cached_path = self.cache_dir / cache_name
            if cached_path.exists():
                return json.loads(cached_path.read_text(encoding="utf-8"))

        if time.monotonic() < self._blocked_until:
            restante = int(self._blocked_until - time.monotonic())
            logger.debug(
                "SofaScore em cooldown (%ds restantes) — pulando %s",
                restante,
                path,
            )
            return {}

        url = f"{SOFASCORE_DIRECT_API}{path}"
        ultimo_erro: Optional[Exception] = None

        for tentativa in range(1, self.max_retries + 1):
            self._aguardar()
            resposta = self._session.get(url, timeout=60)

            if resposta.status_code == 403:
                self._blocked_until = time.monotonic() + self.cooldown_403_seconds
                logger.warning(
                    "SofaScore 403 em %s — sem retry. Cooldown de %ds para novas chamadas ao vivo.",
                    path,
                    self.cooldown_403_seconds,
                )
                raise SofascoreForbiddenError(path)

            if resposta.status_code == 404:
                return {}

            try:
                resposta.raise_for_status()
            except Exception as exc:
                ultimo_erro = exc
                if tentativa < self.max_retries:
                    time.sleep(2**tentativa)
                continue

            payload = resposta.json()
            if cache_name:
                (self.cache_dir / cache_name).write_text(
                    json.dumps(payload, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )
            return payload

        raise RapidApiRateLimitError(
            f"Não foi possível concluir {path} após {self.max_retries} tentativas."
        ) from ultimo_erro

    def search_unique_tournaments(self, query: str, forcar_api: bool = False) -> Any:
        return self._get(
            f"/search/unique-tournaments?q={query}",
            cache_name=f"search_{query.lower()[:40]}.json",
            usar_cache=not forcar_api,
        )

    def list_seasons(self, tournament_id: int, forcar_api: bool = False) -> dict[str, Any]:
        return self._get(
            f"/unique-tournament/{tournament_id}/seasons",
            cache_name=f"seasons_{tournament_id}.json",
            usar_cache=not forcar_api,
        )

    def list_rounds(
        self, tournament_id: int, season_id: int, forcar_api: bool = False
    ) -> dict[str, Any]:
        return self._get(
            f"/unique-tournament/{tournament_id}/season/{season_id}/rounds",
            cache_name=f"rounds_{tournament_id}_{season_id}.json",
            usar_cache=not forcar_api,
        )

    def events_by_round(
        self,
        tournament_id: int,
        season_id: int,
        round_number: int,
        forcar_api: bool = False,
    ) -> dict[str, Any]:
        return self._get(
            f"/unique-tournament/{tournament_id}/season/{season_id}/events/round/{round_number}",
            cache_name=f"events_{tournament_id}_{season_id}_r{round_number}.json",
            usar_cache=not forcar_api,
        )

    def event_statistics(self, event_id: int, forcar_api: bool = False) -> dict[str, Any]:
        return self._get(
            f"/event/{event_id}/statistics",
            cache_name=f"statistics_{event_id}.json",
            usar_cache=not forcar_api,
        )


class SofascoreUnifiedClient:
    """Roteia: RapidAPI para busca (plano BASIC); dados completos via API direta."""

    def __init__(
        self,
        backend: Optional[str] = None,
        forcar_api: bool = False,
    ) -> None:
        self.forcar_api = forcar_api
        self.backend = (backend or os.getenv("SOFASCORE_BACKEND", "auto")).strip().lower()
        self._rapid: Optional[RapidApiSofascoreClient] = None
        self._direct = SofascoreDirectClient()

        if self.backend in ("rapidapi", "auto") and os.getenv("RAPIDAPI_KEY", "").strip():
            try:
                self._rapid = RapidApiSofascoreClient()
            except RapidApiConfigError:
                self._rapid = None

    def search_unique_tournaments(self, query: str, forcar_api: bool = False) -> Any:
        forcar = forcar_api or self.forcar_api
        if self._rapid is not None and self.backend != "direct":
            return self._rapid.search_unique_tournaments(query, forcar_api=forcar)
        return self._direct.search_unique_tournaments(query, forcar_api=forcar)

    def list_seasons(self, tournament_id: int, forcar_api: bool = False) -> dict[str, Any]:
        return self._direct.list_seasons(tournament_id, forcar_api=forcar_api or self.forcar_api)

    def list_rounds(
        self, tournament_id: int, season_id: int, forcar_api: bool = False
    ) -> dict[str, Any]:
        return self._direct.list_rounds(
            tournament_id, season_id, forcar_api=forcar_api or self.forcar_api
        )

    def events_by_round(
        self,
        tournament_id: int,
        season_id: int,
        round_number: int,
        forcar_api: bool = False,
    ) -> dict[str, Any]:
        return self._direct.events_by_round(
            tournament_id,
            season_id,
            round_number,
            forcar_api=forcar_api or self.forcar_api,
        )

    def event_statistics(self, event_id: int, forcar_api: bool = False) -> dict[str, Any]:
        return self._direct.event_statistics(event_id, forcar_api=forcar_api or self.forcar_api)


# ------------------------------------------------------------------ #
# IDs e parsing
# ------------------------------------------------------------------ #


def sofa_team_id(raw_id: int) -> int:
    return ID_TIME_OFFSET + int(raw_id)


def sofa_event_id(raw_id: int) -> int:
    return ID_EVENT_OFFSET + int(raw_id)


def _parse_temporada_ano(year_field: Any) -> int:
    """'2023/2024' → 2023; '24/25' → 2024; '2024' → 2024."""
    s = str(year_field).strip()
    if "/" in s:
        parte = s.split("/")[0].strip()
        if len(parte) == 2 and parte.isdigit():
            return 2000 + int(parte)
        return int(parte[:4])
    if len(s) == 2 and s.isdigit():
        return 2000 + int(s)
    return int(s[:4])


def _parse_valor_estatistica(valor: Any) -> Any:
    if valor is None:
        return None
    if isinstance(valor, str):
        limpo = valor.strip().replace("%", "")
        if limpo in {"", "-"}:
            return None
        try:
            return float(limpo) if "." in limpo else int(limpo)
        except ValueError:
            return None
    return valor


def _normalizar_chave_stat(item: dict[str, Any]) -> str:
    raw = str(item.get("key") or item.get("name") or "").lower()
    return re.sub(r"[^a-z0-9]", "", raw)


def _mapear_campo_stat(item: dict[str, Any]) -> Optional[str]:
    chave = _normalizar_chave_stat(item)
    if chave in _STAT_KEY_PARA_CAMPO:
        return _STAT_KEY_PARA_CAMPO[chave]
    nome = str(item.get("name") or "").lower()
    for token, campo in _STAT_KEY_PARA_CAMPO.items():
        if token in nome.replace(" ", ""):
            return campo
    return None


def _mapear_status(evento: dict[str, Any]) -> str:
    status = evento.get("status") or {}
    if status.get("isFinished") is True:
        return "encerrado"
    if status.get("isCancelled") is True:
        return "cancelado"
    if status.get("isPostponed") is True:
        return "adiado"

    code = status.get("code")
    if code is not None:
        mapeado = _STATUS_CODE_PARA_INTERNO.get(int(code))
        if mapeado:
            return mapeado

    tipo = str(status.get("type") or "").lower()
    if "finished" in tipo or "ended" in tipo:
        return "encerrado"
    if "postponed" in tipo:
        return "adiado"
    if "cancel" in tipo:
        return "cancelado"
    return "agendado"


def _extrair_gols(score: Optional[dict[str, Any]]) -> Optional[int]:
    if not score:
        return None
    atual = score.get("current")
    if atual is None:
        atual = score.get("display")
    if atual is None:
        return None
    try:
        return int(atual)
    except (TypeError, ValueError):
        return None


def _timestamp_para_data(ts: Any) -> date:
    if ts is None:
        return date.today()
    try:
        return datetime.fromtimestamp(int(ts), tz=timezone.utc).date()
    except (TypeError, ValueError, OSError):
        return date.today()


def evento_para_times(evento: dict[str, Any]) -> list[dict[str, Any]]:
    registros: list[dict[str, Any]] = []
    for lado, chave in (("home", "homeTeam"), ("away", "awayTeam")):
        team = evento.get(chave) or evento.get(lado) or {}
        raw_id = team.get("id")
        if raw_id is None:
            continue
        nome = team.get("name") or team.get("shortName") or f"Time {raw_id}"
        sigla = team.get("shortName") or team.get("nameCode") or nome[:3]
        registros.append(
            {
                "id": sofa_team_id(int(raw_id)),
                "nome": nome,
                "sigla": str(sigla).upper()[:10],
                "estado": None,
            }
        )
    return registros


def evento_para_partida(
    evento: dict[str, Any],
    temporada: int,
    rodada: Optional[int] = None,
) -> Optional[dict[str, Any]]:
    raw_event_id = evento.get("id")
    home = evento.get("homeTeam") or {}
    away = evento.get("awayTeam") or {}
    if raw_event_id is None or home.get("id") is None or away.get("id") is None:
        return None

    if rodada is None:
        rodada_info = evento.get("roundInfo") or {}
        rodada = int(rodada_info.get("round") or evento.get("round") or 0)
    else:
        rodada = int(rodada)

    return {
        "id_partida": sofa_event_id(int(raw_event_id)),
        "competicao": "BRA",
        "temporada": temporada,
        "rodada": rodada,
        "id_time_casa": sofa_team_id(int(home["id"])),
        "id_time_visitante": sofa_team_id(int(away["id"])),
        "gols_casa": _extrair_gols(evento.get("homeScore")),
        "gols_visitante": _extrair_gols(evento.get("awayScore")),
        "status": _mapear_status(evento),
        "data_jogo": _timestamp_para_data(evento.get("startTimestamp")).isoformat(),
    }


def statistics_sofa_para_registros(
    id_partida: int,
    id_time_casa: int,
    id_time_visitante: int,
    payload: dict[str, Any],
) -> list[dict[str, Any]]:
    """Converte statistics do SofaScore em duas linhas (mandante/visitante)."""
    blocos = payload.get("statistics") or []
    periodo = next((b for b in blocos if b.get("period") == "ALL"), blocos[0] if blocos else None)
    if not periodo:
        return []

    linha_casa: dict[str, Any] = {"id_partida": id_partida, "id_time": id_time_casa}
    linha_fora: dict[str, Any] = {"id_partida": id_partida, "id_time": id_time_visitante}

    for grupo in periodo.get("groups") or []:
        for item in grupo.get("statisticsItems") or []:
            campo = _mapear_campo_stat(item)
            if not campo:
                continue
            home_val = _parse_valor_estatistica(item.get("homeValue", item.get("home")))
            away_val = _parse_valor_estatistica(item.get("awayValue", item.get("away")))
            if campo not in linha_casa:
                linha_casa[campo] = home_val
            if campo not in linha_fora:
                linha_fora[campo] = away_val

    resultado: list[dict[str, Any]] = []
    if len(linha_casa) > 2:
        resultado.append(linha_casa)
    if len(linha_fora) > 2:
        resultado.append(linha_fora)
    return resultado


def _extrair_torneios_busca(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return [
            (item.get("entity") or item)
            for item in payload
            if isinstance(item, dict)
        ]
    if not isinstance(payload, dict):
        return []
    candidatos = (
        payload.get("uniqueTournaments")
        or payload.get("unique_tournaments")
        or payload.get("results")
        or payload.get("data")
        or []
    )
    if isinstance(candidatos, dict):
        candidatos = list(candidatos.values())
    return list(candidatos) if isinstance(candidatos, list) else []


def resolver_tournament_id(client: SofascoreUnifiedClient, forcar_api: bool = False) -> int:
    env_id = os.getenv("SOFASCORE_TOURNAMENT_ID", "").strip()
    if env_id.isdigit():
        return int(env_id)

    busca = client.search_unique_tournaments("Brasileirao", forcar_api=forcar_api)
    for t in _extrair_torneios_busca(busca):
        nome = (t.get("name") or "").lower()
        if "brasil" in nome or "brasileir" in nome:
            return int(t["id"])
    return BRASILEIRAO_TOURNAMENT_ID_PADRAO


def listar_temporadas_disponiveis(
    client: SofascoreUnifiedClient,
    tournament_id: int,
    forcar_api: bool = False,
) -> list[dict[str, Any]]:
    payload = client.list_seasons(tournament_id, forcar_api=forcar_api)
    return list(payload.get("seasons") or [])


def calcular_temporadas_ingestao(
    seasons_raw: list[dict[str, Any]],
    temporada_teste: int = TEMPORADA_TESTE_PADRAO,
    min_ano: int = TEMPORADA_HISTORICO_MIN,
    temporadas_explicitas: Optional[list[int]] = None,
    incluir_teste: bool = True,
) -> list[tuple[int, int]]:
    """
    Retorna lista (ano_temporada, season_id_sofa) para ingestão.

    Por padrão: todas as temporadas >= min_ano e <= temporada_teste (se incluir_teste).
  """
    pares: list[tuple[int, int, Any]] = []
    for s in seasons_raw:
        try:
            ano = _parse_temporada_ano(s.get("year"))
            sid = int(s["id"])
            pares.append((ano, sid, s))
        except (TypeError, ValueError, KeyError):
            continue

    if temporadas_explicitas:
        anos_alvo = set(temporadas_explicitas)
        if incluir_teste:
            anos_alvo.add(temporada_teste)
        selecionados = [(a, sid) for a, sid, _ in pares if a in anos_alvo]
    else:
        max_ano = temporada_teste if incluir_teste else temporada_teste - 1
        selecionados = [(a, sid) for a, sid, _ in pares if min_ano <= a <= max_ano]

    selecionados.sort(key=lambda x: x[0])
    return selecionados


def calcular_temporadas_treino(
    seasons_raw: list[dict[str, Any]],
    temporada_teste: int = TEMPORADA_TESTE_PADRAO,
    min_ano: int = TEMPORADA_HISTORICO_MIN,
) -> list[int]:
    """Anos civis usados no treino (exclui temporada de teste)."""
    ingest = calcular_temporadas_ingestao(
        seasons_raw,
        temporada_teste=temporada_teste,
        min_ano=min_ano,
        incluir_teste=True,
    )
    return [ano for ano, _ in ingest if ano < temporada_teste]


# ------------------------------------------------------------------ #
# DataSource
# ------------------------------------------------------------------ #


class SofascoreRapidSource(DataSource):
    """Fonte RapidAPI SofaScore integrada ao IngestionPipeline."""

    def __init__(
        self,
        temporadas: Optional[list[int]] = None,
        client: Optional[SofascoreUnifiedClient] = None,
        tournament_id: Optional[int] = None,
        forcar_api: bool = False,
        apenas_stats_encerradas: bool = True,
    ) -> None:
        self.client = client or SofascoreUnifiedClient(forcar_api=forcar_api)
        self.forcar_api = forcar_api
        self.apenas_stats_encerradas = apenas_stats_encerradas
        self.tournament_id = tournament_id or resolver_tournament_id(
            self.client, forcar_api=forcar_api
        )
        self.temporada_teste = int(
            os.getenv("SOFASCORE_TEMPORADA_TESTE", str(TEMPORADA_TESTE_PADRAO))
        )

        seasons_raw = listar_temporadas_disponiveis(
            self.client, self.tournament_id, forcar_api=forcar_api
        )
        self._season_pairs = calcular_temporadas_ingestao(
            seasons_raw,
            temporada_teste=self.temporada_teste,
            temporadas_explicitas=temporadas,
            incluir_teste=True,
        )
        self._temporadas_ano = [ano for ano, _ in self._season_pairs]

        self._times_por_id: dict[int, dict[str, Any]] = {}
        self._partidas: list[dict[str, Any]] = {}
        self._partidas_por_chave: dict[tuple[int, int, int, int], int] = {}
        self._estatisticas: list[dict[str, Any]] = []
        self._temporadas_carregadas: set[int] = set()
        self._stats_temporadas_ok: set[int] = set()

    def _season_id_para_ano(self, temporada: int) -> Optional[int]:
        for ano, sid in self._season_pairs:
            if ano == temporada:
                return sid
        return None

    def _carregar_temporada(self, temporada: int) -> None:
        if temporada in self._temporadas_carregadas:
            return

        season_id = self._season_id_para_ano(temporada)
        if season_id is None:
            logger.warning("Temporada %s não disponível no SofaScore.", temporada)
            self._temporadas_carregadas.add(temporada)
            return

        logger.info(
            "Carregando temporada %s (SofaScore season_id=%s)...",
            temporada,
            season_id,
        )
        try:
            rounds_payload = self.client.list_rounds(
                self.tournament_id, season_id, forcar_api=self.forcar_api
            )
        except SofascoreForbiddenError as exc:
            logger.warning(
                "Temporada %s: SofaScore bloqueou rodadas (%s). "
                "Placar/stats desta temporada ficam para a próxima execução.",
                temporada,
                exc,
            )
            self._temporadas_carregadas.add(temporada)
            raise

        rounds = rounds_payload.get("rounds") or []
        if not rounds:
            logger.warning("Sem rodadas para temporada %s.", temporada)
            self._temporadas_carregadas.add(temporada)
            return

        for rd in rounds:
            round_num = int(rd.get("round", 0))
            try:
                eventos_payload = self.client.events_by_round(
                    self.tournament_id,
                    season_id,
                    round_num,
                    forcar_api=self.forcar_api,
                )
            except SofascoreForbiddenError:
                logger.warning(
                    "Temporada %s rodada %s bloqueada — interrompendo placar desta temporada.",
                    temporada,
                    round_num,
                )
                raise
            for evento in eventos_payload.get("events") or []:
                for time_dict in evento_para_times(evento):
                    self._times_por_id[int(time_dict["id"])] = time_dict

                partida = evento_para_partida(evento, temporada=temporada, rodada=round_num)
                if not partida:
                    continue

                chave = (
                    int(partida["temporada"]),
                    int(partida["rodada"]),
                    int(partida["id_time_casa"]),
                    int(partida["id_time_visitante"]),
                )
                id_partida = int(partida["id_partida"])
                existente = self._partidas_por_chave.get(chave)
                if existente is not None and existente != id_partida:
                    logger.debug(
                        "Partida duplicada ignorada: temp=%s rod=%s %s x %s (ids %s vs %s)",
                        chave[0],
                        chave[1],
                        chave[2],
                        chave[3],
                        existente,
                        id_partida,
                    )
                    continue

                self._partidas_por_chave[chave] = id_partida
                self._partidas[id_partida] = partida

        self._temporadas_carregadas.add(temporada)
        logger.info(
            "Temporada %s: %d partidas acumuladas.",
            temporada,
            len([p for p in self._partidas.values() if p["temporada"] == temporada]),
        )

    def _carregar_estatisticas_temporada(self, temporada: int) -> None:
        if temporada in self._stats_temporadas_ok:
            return

        self._carregar_temporada(temporada)
        partidas = [p for p in self._partidas.values() if int(p["temporada"]) == temporada]
        if self.apenas_stats_encerradas:
            partidas = [p for p in partidas if p.get("status") == "encerrado"]

        ids_coletados = {(e["id_partida"], e["id_time"]) for e in self._estatisticas}
        total = len(partidas)
        interrompido = False
        bloqueios_consecutivos = 0
        max_bloqueios = int(os.getenv("SOFASCORE_MAX_403_SEGUIDOS", "5"))

        for idx, partida in enumerate(partidas, start=1):
            raw_event = int(partida["id_partida"]) - ID_EVENT_OFFSET
            id_partida = int(partida["id_partida"])
            id_casa = int(partida["id_time_casa"])
            id_fora = int(partida["id_time_visitante"])

            logger.info(
                "Stats evento %s — temp %s (%d/%d)",
                raw_event,
                temporada,
                idx,
                total,
            )

            try:
                payload = self.client.event_statistics(raw_event, forcar_api=self.forcar_api)
            except SofascoreForbiddenError:
                bloqueios_consecutivos += 1
                if bloqueios_consecutivos >= max_bloqueios:
                    logger.warning(
                        "SofaScore bloqueou %d requisições seguidas na temp %s — "
                        "parando stats desta temporada. Placar já carregado; "
                        "reexecute ingest-sofascore mais tarde (usa cache).",
                        bloqueios_consecutivos,
                        temporada,
                    )
                    interrompido = True
                    break
                continue
            except RapidApiRateLimitError:
                logger.warning(
                    "Falha de rede na temp %s — reexecute ingest-sofascore (usa cache).",
                    temporada,
                )
                interrompido = True
                break
            except Exception as exc:
                logger.debug(
                    "Sem estatísticas para evento %s (temp %s): %s",
                    raw_event,
                    temporada,
                    exc,
                )
                continue

            bloqueios_consecutivos = 0

            for registro in statistics_sofa_para_registros(
                id_partida, id_casa, id_fora, payload
            ):
                chave = (registro["id_partida"], registro["id_time"])
                if chave in ids_coletados:
                    continue
                self._estatisticas.append(registro)
                ids_coletados.add(chave)

        if not interrompido and total > 0:
            self._stats_temporadas_ok.add(temporada)

    def extrair_tudo(self, temporada: int | None = None) -> dict[str, list[dict[str, Any]]]:
        alvo = self._temporadas_ano if temporada is None else [temporada]
        for temp in alvo:
            self._carregar_temporada(temp)
            self._carregar_estatisticas_temporada(temp)
        return {
            "times": self.extrair_times(),
            "partidas": self.extrair_partidas(temporada=temporada),
            "estatisticas": self.extrair_estatisticas(temporada=temporada),
        }

    def extrair_times(self) -> list[dict[str, Any]]:
        return list(self._times_por_id.values())

    def extrair_partidas(self, temporada: int | None = None) -> list[dict[str, Any]]:
        partidas = list(self._partidas.values())
        if temporada is None:
            return partidas
        return [p for p in partidas if int(p["temporada"]) == temporada]

    def extrair_estatisticas(self, temporada: int | None = None) -> list[dict[str, Any]]:
        if temporada is None:
            return list(self._estatisticas)
        ids = {int(p["id_partida"]) for p in self.extrair_partidas(temporada=temporada)}
        return [e for e in self._estatisticas if int(e["id_partida"]) in ids]


def executar_ingestao_sofascore(
    temporadas: Optional[list[int]] = None,
    forcar_api: bool = False,
) -> dict[str, Any]:
    """Extrai do SofaScore e persiste temporada a temporada (resiliente a 403)."""
    from src.ingestion.pipeline import IngestionPipeline

    probe = SofascoreRapidSource(temporadas=temporadas, forcar_api=forcar_api)
    anos = list(probe._temporadas_ano)
    pipeline = IngestionPipeline()

    contadores = {"times": 0, "partidas": 0, "estatisticas": 0}
    por_temporada: dict[int, dict[str, int]] = {}
    falhas: list[dict[str, Any]] = []

    pausa_entre = float(os.getenv("SOFASCORE_PAUSE_BETWEEN_SEASONS", "15"))

    for idx_ano, ano in enumerate(anos):
        if idx_ano > 0 and pausa_entre > 0:
            logger.info("Pausa de %.0fs antes da temporada %s...", pausa_entre, ano)
            time.sleep(pausa_entre)

        logger.info("=== Persistindo temporada %s ===", ano)
        try:
            fonte = SofascoreRapidSource(temporadas=[ano], forcar_api=forcar_api)
            res = pipeline.executar(fonte, temporada=ano)
            c = res["contadores"]
            por_temporada[ano] = c
            for k in contadores:
                contadores[k] += c[k]
        except SofascoreForbiddenError as exc:
            logger.warning("Temporada %s pulada (bloqueio SofaScore): %s", ano, exc)
            falhas.append({"temporada": ano, "erro": str(exc), "tipo": "403"})
            continue
        except RapidApiConfigError as exc:
            logger.error("Temporada %s interrompida: %s", ano, exc)
            falhas.append({"temporada": ano, "erro": str(exc)})
            continue

    resultado: dict[str, Any] = {
        "contadores": contadores,
        "por_temporada": por_temporada,
        "temporadas_ingestidas": anos,
        "temporadas_treino": [t for t in anos if t < probe.temporada_teste],
        "temporada_teste": probe.temporada_teste,
        "falhas": falhas,
    }
    if falhas:
        logger.warning(
            "Ingestão parcial — %d temporadas OK. Reexecute ingest-sofascore (usa cache).",
            len(por_temporada),
        )
    return resultado


def executar_probe(
    query: str = "Brasileirao",
    tournament_id: Optional[int] = None,
) -> dict[str, Any]:
    """Diagnóstico: temporadas disponíveis + amostra de estatísticas."""
    client = SofascoreUnifiedClient()
    relatorio: dict[str, Any] = {"query": query, "backend": client.backend, "etapas": {}}

    tid = tournament_id or resolver_tournament_id(client)
    relatorio["tournament_id"] = tid

    temporadas = listar_temporadas_disponiveis(client, tid)
    relatorio["temporadas_disponiveis"] = [
        {"id": s.get("id"), "year": s.get("year"), "ano": _parse_temporada_ano(s.get("year"))}
        for s in temporadas
    ]
    relatorio["temporadas_ingestao"] = calcular_temporadas_ingestao(temporadas)
    relatorio["temporadas_treino"] = calcular_temporadas_treino(temporadas)

    pares = calcular_temporadas_ingestao(temporadas)
    if not pares:
        relatorio["aviso"] = "Nenhuma temporada elegível."
        return relatorio

    ano, season_id = pares[-1]
    rounds_payload = client.list_rounds(tid, season_id)
    rounds = rounds_payload.get("rounds") or []
    if not rounds:
        return relatorio

    round_num = int(rounds[-1]["round"])
    eventos = client.events_by_round(tid, season_id, round_num).get("events") or []
    relatorio["qtd_eventos_amostra"] = len(eventos)

    for evento in eventos:
        if _mapear_status(evento) != "encerrado":
            continue
        raw_id = int(evento["id"])
        partida = evento_para_partida(evento, temporada=ano)
        relatorio["partida_amostra"] = partida
        stats = client.event_statistics(raw_id)
        relatorio["statistics_sample"] = stats
        relatorio["estatisticas_parseadas"] = statistics_sofa_para_registros(
            sofa_event_id(raw_id),
            sofa_team_id(int(evento["homeTeam"]["id"])),
            sofa_team_id(int(evento["awayTeam"]["id"])),
            stats,
        )
        break

    return relatorio


if __name__ == "__main__":
    import argparse

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(message)s",
    )

    parser = argparse.ArgumentParser(description="SofaScore via RapidAPI")
    parser.add_argument("--probe", action="store_true")
    parser.add_argument("--ingest", action="store_true", help="Persiste no banco")
    parser.add_argument("--forcar-api", action="store_true")
    parser.add_argument("--q", default="Brasileirao")
    parser.add_argument("--tournament-id", type=int, default=None)
    parser.add_argument(
        "--temporadas",
        type=str,
        default=None,
        help="Anos separados por vírgula (ex: 2018,2019,2024). Padrão: máximo disponível.",
    )
    args = parser.parse_args()

    temps: Optional[list[int]] = None
    if args.temporadas:
        temps = [int(x.strip()) for x in args.temporadas.split(",") if x.strip().isdigit()]

    if args.probe:
        out = executar_probe(query=args.q, tournament_id=args.tournament_id)
        print(json.dumps(out, indent=2, ensure_ascii=False, default=str))
    elif args.ingest:
        out = executar_ingestao_sofascore(temporadas=temps, forcar_api=args.forcar_api)
        print(json.dumps(out, indent=2, ensure_ascii=False, default=str))
    else:
        parser.print_help()
