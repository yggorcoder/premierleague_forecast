"""
Integração com API-Football (api-sports.io) — Brasileirão Série A.

Endpoints utilizados:
  - GET /fixtures?league={id}&season={ano}
  - GET /fixtures/statistics?fixture={id}

A chave de API deve estar em `.env` (variável API_FOOTBALL_KEY).
Respostas brutas são cacheadas em `data/raw/api_football/` para reexecução
sem consumir cota adicional.
"""

from __future__ import annotations

import json
import logging
import os
import re
import time
from pathlib import Path
from typing import Any, Optional

import requests
from dotenv import load_dotenv

from src.ingestion.sources.base import DataSource

logger = logging.getLogger(__name__)

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(_PROJECT_ROOT / ".env")

# Brasileirão Série A na API-Football
LIGA_SERIE_A_ID_PADRAO = 71
TEMPORADAS_PADRAO: tuple[int, ...] = (2024, 2025, 2026)

# Mapeamento status API → domínio interno
_STATUS_API_PARA_INTERNO: dict[str, str] = {
    "TBD": "agendado",
    "NS": "agendado",
    "1H": "agendado",
    "HT": "agendado",
    "2H": "agendado",
    "ET": "agendado",
    "BT": "agendado",
    "P": "agendado",
    "LIVE": "agendado",
    "FT": "encerrado",
    "AET": "encerrado",
    "PEN": "encerrado",
    "PST": "adiado",
    "SUSP": "adiado",
    "INT": "adiado",
    "CANC": "cancelado",
    "ABD": "cancelado",
    "AWD": "encerrado",
    "WO": "encerrado",
}

# Tipos de estatística retornados pela API → campos do nosso schema
_TIPO_ESTATISTICA_PARA_CAMPO: dict[str, str] = {
    "Ball Possession": "posse_bola",
    "Total Shots": "finalizacoes",
    "Shots on Goal": "finalizacoes_no_gol",
    "Shots off Goal": "finalizacoes_fora",  # ignorado no load, útil para debug
    "Corner Kicks": "escanteios",
    "Fouls": "faltas",
    "Yellow Cards": "cartoes_amarelos",
    "Red Cards": "cartoes_vermelhos",
    "Goalkeeper Saves": "defesas_goleiro",
    "expected_goals": "xg",
    "expected goals": "xg",
    "Expected Goals": "xg",
}


class ApiFootballConfigError(Exception):
    """Erro de configuração (chave ausente, parâmetros inválidos)."""


class ApiFootballRateLimitError(Exception):
    """Limite de requisições da API excedido após tentativas de retry."""


class ApiFootballClient:
    """
    Cliente HTTP de baixo nível com cache em disco e controle de taxa.

    Trava de segurança: recusa inicializar sem `API_FOOTBALL_KEY` definida.
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        league_id: Optional[int] = None,
        cache_dir: Optional[Path] = None,
        rate_limit_seconds: Optional[float] = None,
        timeout_seconds: Optional[int] = None,
        max_retries: int = 3,
    ) -> None:
        self.api_key = api_key or os.getenv("API_FOOTBALL_KEY", "").strip()
        if not self.api_key:
            raise ApiFootballConfigError(
                "API_FOOTBALL_KEY não configurada. "
                "Crie um arquivo .env na raiz do projeto com sua chave da API-Football."
            )

        self.base_url = (base_url or os.getenv(
            "API_FOOTBALL_BASE_URL",
            "https://v3.football.api-sports.io",
        )).rstrip("/")
        self.league_id = int(league_id or os.getenv("API_FOOTBALL_LEAGUE_ID", LIGA_SERIE_A_ID_PADRAO))
        self.cache_dir = Path(cache_dir or os.getenv(
            "API_FOOTBALL_CACHE_DIR",
            _PROJECT_ROOT / "data" / "raw" / "api_football",
        ))
        self.rate_limit_seconds = float(
            rate_limit_seconds
            if rate_limit_seconds is not None
            else os.getenv("API_FOOTBALL_RATE_LIMIT_SECONDS", "0.65")
        )
        self.timeout_seconds = int(timeout_seconds or os.getenv("API_FOOTBALL_TIMEOUT_SECONDS", "30"))
        self.max_retries = max_retries
        self._ultima_requisicao_em: float = 0.0

        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._session = requests.Session()
        self._session.headers.update(
            {
                "x-apisports-key": self.api_key,
                "Accept": "application/json",
            }
        )

    def _aguardar_rate_limit(self) -> None:
        """Respeita intervalo mínimo entre chamadas para evitar HTTP 429."""
        agora = time.monotonic()
        decorrido = agora - self._ultima_requisicao_em
        if decorrido < self.rate_limit_seconds:
            time.sleep(self.rate_limit_seconds - decorrido)
        self._ultima_requisicao_em = time.monotonic()

    def _caminho_cache(self, nome: str) -> Path:
        return self.cache_dir / nome

    def _ler_cache(self, nome: str) -> Optional[dict[str, Any]]:
        caminho = self._caminho_cache(nome)
        if not caminho.exists():
            return None
        try:
            with caminho.open(encoding="utf-8") as handle:
                return json.load(handle)
        except (json.JSONDecodeError, OSError) as exc:
            logger.warning("Cache inválido %s: %s — será refeito.", caminho, exc)
            return None

    def _gravar_cache(self, nome: str, payload: dict[str, Any]) -> None:
        caminho = self._caminho_cache(nome)
        with caminho.open("w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)

    def _request(
        self,
        endpoint: str,
        params: dict[str, Any],
        cache_name: Optional[str] = None,
        usar_cache: bool = True,
    ) -> dict[str, Any]:
        """
        Executa GET com retry exponencial e cache opcional.

        Args:
            endpoint: Caminho relativo (ex.: '/fixtures').
            params: Query string.
            cache_name: Nome do arquivo JSON em cache_dir.
            usar_cache: Se False, força nova chamada à API.
        """
        if usar_cache and cache_name:
            em_cache = self._ler_cache(cache_name)
            if em_cache is not None:
                logger.debug("Cache hit: %s", cache_name)
                return em_cache

        url = f"{self.base_url}{endpoint}"
        ultimo_erro: Optional[Exception] = None

        for tentativa in range(1, self.max_retries + 1):
            self._aguardar_rate_limit()
            try:
                resposta = self._session.get(
                    url,
                    params=params,
                    timeout=self.timeout_seconds,
                )

                if resposta.status_code == 429:
                    espera = min(60, 2 ** tentativa)
                    logger.warning(
                        "Rate limit API-Football (429). Aguardando %ds (tentativa %d/%d)...",
                        espera,
                        tentativa,
                        self.max_retries,
                    )
                    time.sleep(espera)
                    continue

                resposta.raise_for_status()
                payload = resposta.json()

                erros_api = payload.get("errors")
                if erros_api:
                    raise ApiFootballConfigError(f"API-Football retornou erros: {erros_api}")

                if cache_name:
                    self._gravar_cache(cache_name, payload)

                return payload

            except requests.RequestException as exc:
                ultimo_erro = exc
                espera = 2 ** tentativa
                logger.warning(
                    "Falha na requisição %s (tentativa %d/%d): %s",
                    endpoint,
                    tentativa,
                    self.max_retries,
                    exc,
                )
                if tentativa < self.max_retries:
                    time.sleep(espera)

        raise ApiFootballRateLimitError(
            f"Não foi possível concluir {endpoint} após {self.max_retries} tentativas."
        ) from ultimo_erro

    def buscar_fixtures_temporada(self, temporada: int, forcar_api: bool = False) -> list[dict[str, Any]]:
        """Lista todos os jogos da Série A em uma temporada."""
        params = {"league": self.league_id, "season": temporada}
        cache_name = f"fixtures_{self.league_id}_{temporada}.json"
        payload = self._request(
            "/fixtures",
            params=params,
            cache_name=cache_name,
            usar_cache=not forcar_api,
        )
        return payload.get("response", [])

    def buscar_estatisticas_partida(
        self,
        fixture_id: int,
        forcar_api: bool = False,
    ) -> list[dict[str, Any]]:
        """Estatísticas coletivas por time para um fixture."""
        params = {"fixture": fixture_id}
        cache_name = f"statistics_{fixture_id}.json"
        payload = self._request(
            "/fixtures/statistics",
            params=params,
            cache_name=cache_name,
            usar_cache=not forcar_api,
        )
        return payload.get("response", [])


def _extrair_rodada(round_label: Optional[str]) -> int:
    """Converte 'Regular Season - 12' ou similar em número de rodada."""
    if not round_label:
        return 0
    match = re.search(r"(\d+)\s*$", str(round_label).strip())
    return int(match.group(1)) if match else 0


def _mapear_status(short_code: Optional[str], fallback_long: Optional[str] = None) -> str:
    codigo = (short_code or "").upper().strip()
    if codigo in _STATUS_API_PARA_INTERNO:
        return _STATUS_API_PARA_INTERNO[codigo]
    longo = (fallback_long or "").lower()
    if "finished" in longo or "match finished" in longo:
        return "encerrado"
    if "postponed" in longo:
        return "adiado"
    if "cancel" in longo:
        return "cancelado"
    return "agendado"


def _parse_valor_estatistica(valor: Any) -> Any:
    """Normaliza valores da API ('62%', None, inteiros)."""
    if valor is None:
        return None
    if isinstance(valor, str):
        limpo = valor.strip().replace("%", "")
        if limpo in {"", "-"}:
            return None
        try:
            if "." in limpo:
                return float(limpo)
            return int(limpo)
        except ValueError:
            return None
    return valor


def fixture_para_partida(item: dict[str, Any]) -> dict[str, Any]:
    """Converte um item `response[]` de /fixtures para o schema de ingestão."""
    fixture = item.get("fixture", {})
    league = item.get("league", {})
    teams = item.get("teams", {})
    goals = item.get("goals", {}) or {}

    status_info = fixture.get("status", {})
    data_iso = fixture.get("date", "")

    return {
        "id_partida": fixture.get("id"),
        "temporada": league.get("season"),
        "rodada": _extrair_rodada(league.get("round")),
        "id_time_casa": (teams.get("home") or {}).get("id"),
        "id_time_visitante": (teams.get("away") or {}).get("id"),
        "gols_casa": goals.get("home"),
        "gols_visitante": goals.get("away"),
        "status": _mapear_status(status_info.get("short"), status_info.get("long")),
        "data_jogo": data_iso[:10] if data_iso else None,
    }


def fixture_para_times(item: dict[str, Any]) -> list[dict[str, Any]]:
    """Extrai registros de mandante e visitante a partir de um fixture."""
    teams = item.get("teams", {})
    registros: list[dict[str, Any]] = []

    for lado in ("home", "away"):
        team = teams.get(lado) or {}
        team_id = team.get("id")
        if team_id is None:
            continue
        nome = team.get("name") or f"Time {team_id}"
        sigla = team.get("code") or nome[:3].upper()
        registros.append(
            {
                "id": team_id,
                "nome": nome,
                "sigla": str(sigla).upper()[:10],
                "estado": None,
            }
        )
    return registros


def statistics_para_registros(
    fixture_id: int,
    response: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Converte resposta de /fixtures/statistics em linhas por time."""
    registros: list[dict[str, Any]] = []

    for bloco in response:
        team = bloco.get("team", {})
        team_id = team.get("id")
        if team_id is None:
            continue

        linha: dict[str, Any] = {
            "id_partida": fixture_id,
            "id_time": team_id,
        }

        for stat in bloco.get("statistics", []):
            tipo = stat.get("type")
            campo = _TIPO_ESTATISTICA_PARA_CAMPO.get(tipo or "")
            if not campo or campo.startswith("finalizacoes_fora") or campo == "defesas_goleiro":
                continue
            if campo in linha:
                continue
            linha[campo] = _parse_valor_estatistica(stat.get("value"))

        if len(linha) > 2:
            registros.append(linha)

    return registros


class ApiFootballSource(DataSource):
    """
    Fonte de dados API-Football compatível com `IngestionPipeline`.

    Por padrão carrega temporadas 2024, 2025 e 2026 do Brasileirão.
    """

    def __init__(
        self,
        temporadas: Optional[list[int]] = None,
        client: Optional[ApiFootballClient] = None,
        apenas_estatisticas_encerradas: Optional[bool] = None,
        forcar_api: bool = False,
    ) -> None:
        self.client = client or ApiFootballClient()
        self.temporadas = temporadas or _parse_temporadas_env()
        self.forcar_api = forcar_api
        self.apenas_estatisticas_encerradas = (
            apenas_estatisticas_encerradas
            if apenas_estatisticas_encerradas is not None
            else os.getenv("API_FOOTBALL_ONLY_FINISHED_STATS", "true").lower() == "true"
        )

        self._fixtures_raw: list[dict[str, Any]] = []
        self._times_por_id: dict[int, dict[str, Any]] = {}
        self._partidas: list[dict[str, Any]] = []
        self._estatisticas: list[dict[str, Any]] = []
        self._temporadas_carregadas: set[int] = set()
        self._estatisticas_temporadas_completas: set[Optional[int]] = set()

    def _temporadas_filtradas(self, temporada: Optional[int]) -> list[int]:
        if temporada is None:
            return list(self.temporadas)
        return [temporada] if temporada in self.temporadas else [temporada]

    def _garantir_fixtures_carregados(self, temporada: Optional[int] = None) -> None:
        """Baixa e normaliza fixtures das temporadas solicitadas (uma vez por instância)."""
        temporadas = self._temporadas_filtradas(temporada)

        for temp in temporadas:
            if temp in self._temporadas_carregadas:
                continue

            logger.info(
                "Buscando fixtures — liga=%s, temporada=%s",
                self.client.league_id,
                temp,
            )
            itens = self.client.buscar_fixtures_temporada(temp, forcar_api=self.forcar_api)
            self._fixtures_raw.extend(itens)

            for item in itens:
                for time_dict in fixture_para_times(item):
                    self._times_por_id[int(time_dict["id"])] = time_dict

                partida = fixture_para_partida(item)
                if partida.get("id_partida") is None:
                    continue
                self._partidas.append(partida)

            self._temporadas_carregadas.add(temp)

        logger.info(
            "Fixtures carregados: %d partidas, %d times únicos.",
            len(self._partidas),
            len(self._times_por_id),
        )

    def _carregar_estatisticas(self, temporada: Optional[int] = None) -> None:
        """Busca estatísticas por fixture (com cache e rate limit)."""
        if temporada in self._estatisticas_temporadas_completas:
            return

        self._garantir_fixtures_carregados(temporada)

        partidas = self.extrair_partidas(temporada=temporada)
        ids_ja_coletados = {(e["id_partida"], e["id_time"]) for e in self._estatisticas}

        partidas_stats = [
            p
            for p in partidas
            if not (self.apenas_estatisticas_encerradas and p.get("status") != "encerrado")
        ]
        total = len(partidas_stats)
        interrompido = False
        for idx, partida in enumerate(partidas_stats, start=1):
            fixture_id = int(partida["id_partida"])
            logger.info(
                "Estatísticas fixture %s (%d/%d)...",
                fixture_id,
                idx,
                total,
            )

            try:
                response = self.client.buscar_estatisticas_partida(
                    fixture_id,
                    forcar_api=self.forcar_api,
                )
            except ApiFootballRateLimitError:
                logger.warning(
                    "Rate limit na fixture %s — %d estatísticas em cache. "
                    "Reexecute `ingest-api` para continuar (usa cache local).",
                    fixture_id,
                    len(self._estatisticas),
                )
                interrompido = True
                break

            if not response:
                logger.debug("Sem estatísticas para fixture %s.", fixture_id)
                continue

            for registro in statistics_para_registros(fixture_id, response):
                chave = (registro["id_partida"], registro["id_time"])
                if chave in ids_ja_coletados:
                    continue
                self._estatisticas.append(registro)
                ids_ja_coletados.add(chave)

        if not interrompido and idx == total:
            self._estatisticas_temporadas_completas.add(temporada)
            logger.info("Estatísticas da temporada %s concluídas (%d partidas).", temporada, total)

    def extrair_tudo(self, temporada: int | None = None) -> dict[str, list[dict[str, Any]]]:
        """Carrega fixtures apenas das temporadas filtradas antes de extrair times."""
        self._garantir_fixtures_carregados(temporada)
        return {
            "times": self.extrair_times(),
            "partidas": self.extrair_partidas(temporada=temporada),
            "estatisticas": self.extrair_estatisticas(temporada=temporada),
        }

    def extrair_times(self) -> list[dict[str, Any]]:
        return list(self._times_por_id.values())

    def extrair_partidas(self, temporada: int | None = None) -> list[dict[str, Any]]:
        self._garantir_fixtures_carregados(temporada)
        if temporada is None:
            return list(self._partidas)
        return [p for p in self._partidas if int(p.get("temporada", 0)) == temporada]

    def extrair_estatisticas(self, temporada: int | None = None) -> list[dict[str, Any]]:
        self._carregar_estatisticas(temporada)
        if temporada is None:
            return list(self._estatisticas)

        ids_partidas_temporada = {
            int(p["id_partida"]) for p in self.extrair_partidas(temporada=temporada)
        }
        return [e for e in self._estatisticas if int(e["id_partida"]) in ids_partidas_temporada]


def _parse_temporadas_env() -> list[int]:
    raw = os.getenv("API_FOOTBALL_TEMPORADAS", ",".join(str(t) for t in TEMPORADAS_PADRAO))
    temporadas: list[int] = []
    for parte in raw.split(","):
        parte = parte.strip()
        if parte.isdigit():
            temporadas.append(int(parte))
    return temporadas or list(TEMPORADAS_PADRAO)


def executar_ingestao_api(
    temporada: Optional[int] = None,
    forcar_api: bool = False,
) -> dict[str, Any]:
    """
    Atalho: extrai da API-Football e persiste via IngestionPipeline.

    Uso standalone:
        python -m src.ingestion.api_football
    """
    from src.ingestion.pipeline import IngestionPipeline

    temporadas_api = [temporada] if temporada is not None else None
    fonte = ApiFootballSource(temporadas=temporadas_api, forcar_api=forcar_api)
    pipeline = IngestionPipeline()
    return pipeline.executar(fonte, temporada=temporada)


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )
    import argparse

    parser_cli = argparse.ArgumentParser(description="Ingestão API-Football — Brasileirão")
    parser_cli.add_argument("--temporada", type=int, default=None)
    parser_cli.add_argument(
        "--forcar-api",
        action="store_true",
        help="Ignora cache local e refaz todas as chamadas",
    )
    args_cli = parser_cli.parse_args()

    resultado = executar_ingestao_api(temporada=args_cli.temporada, forcar_api=args_cli.forcar_api)
    print(json.dumps(resultado, indent=2, ensure_ascii=False, default=str))
