"""
Mirror público dos CSVs football-data hospedado no GitHub.

O site football-data.co.uk costuma retornar 403; este repositório replica
o mesmo formato (HC/AC escanteios, HS/AS chutes).

Repositório: https://github.com/datasets/football-datasets
"""

from __future__ import annotations

import logging
from pathlib import Path

import requests

from src.ingestion.competicao import LigaConfig

logger = logging.getLogger(__name__)

_GITHUB_RAW = "https://raw.githubusercontent.com/datasets/football-datasets/master/datasets"

# Código interno → pasta no repositório
_PASTA_POR_LIGA: dict[str, str] = {
    "EPL": "premier-league",
    "LL": "la-liga",
    "SA": "serie-a",
    "BL": "bundesliga",
    "L1": "ligue-1",
}


def temporada_para_suffix(ano_inicio: int) -> str:
    """2023 → 2324 (temporada europeia 23/24)."""
    fim = (ano_inicio + 1) % 100
    return f"{ano_inicio % 100:02d}{fim:02d}"


def url_github_temporada(liga: LigaConfig, ano_inicio: int) -> str:
    pasta = _PASTA_POR_LIGA.get(liga.codigo)
    if not pasta:
        raise ValueError(f"Liga {liga.codigo} sem mirror GitHub configurado.")
    suffix = temporada_para_suffix(ano_inicio)
    return f"{_GITHUB_RAW}/{pasta}/season-{suffix}.csv"


def baixar_csv_github(
    liga: LigaConfig,
    ano_inicio: int,
    destino: Path,
    forcar: bool = False,
) -> Path:
    """Baixa temporada do mirror GitHub para cache local."""
    if destino.exists() and not forcar:
        return destino

    url = url_github_temporada(liga, ano_inicio)
    logger.info("GitHub mirror: %s", url)
    resposta = requests.get(url, timeout=120)
    if resposta.status_code == 404:
        raise FileNotFoundError(
            f"Temporada não encontrada no mirror: {url}. "
            "Verifique o ano (ex. 2023 = temporada 23/24)."
        )
    resposta.raise_for_status()
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_bytes(resposta.content)
    logger.info("Salvo %s (%d bytes)", destino, destino.stat().st_size)
    return destino
