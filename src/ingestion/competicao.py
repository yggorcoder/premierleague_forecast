"""
Identificadores de competição e faixas de ID por liga.

Permite Brasileirão + ligas europeias no mesmo banco sem colisão de times/partidas.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class LigaConfig:
    codigo: str  # EPL, LL, SA, BL, L1
    football_data_code: str  # E0, SP1, I1, D1, F1
    nome: str
    id_time_base: int
    id_partida_base: int


LIGAS_FOOTBALL_DATA: dict[str, LigaConfig] = {
    "EPL": LigaConfig("EPL", "E0", "Premier League", 600_000_000, 850_000_000),
    "LL": LigaConfig("LL", "SP1", "La Liga", 601_000_000, 851_000_000),
    "SA": LigaConfig("SA", "I1", "Serie A", 602_000_000, 852_000_000),
    "BL": LigaConfig("BL", "D1", "Bundesliga", 603_000_000, 853_000_000),
    "L1": LigaConfig("L1", "F1", "Ligue 1", 604_000_000, 854_000_000),
}

COMPETICAO_BRASIL = "BRA"
ID_TIME_BASE_BRASIL = 700_000_000
ID_PARTIDA_BASE_BRASIL = 800_000_000


def resolver_liga(codigo: str) -> LigaConfig:
    chave = codigo.strip().upper()
    if chave not in LIGAS_FOOTBALL_DATA:
        opcoes = ", ".join(LIGAS_FOOTBALL_DATA)
        raise ValueError(f"Liga '{codigo}' inválida. Opções: {opcoes}")
    return LIGAS_FOOTBALL_DATA[chave]
