"""
Nomes padronizados de colunas de features por métrica bruta.

Mantém aliases históricos (forma_gols_mmp5) e adiciona métricas avançadas.
"""

from __future__ import annotations

# Colunas carregadas da visão time×partida (estatisticas_partida + placar)
METRICAS_LOADER: tuple[str, ...] = (
    "gols_marcados",
    "gols_sofridos",
    "escanteios",
    "escanteios_sofridos",
    "cartoes",
    "cartoes_sofridos",
    "xg",
    "posse_bola",
    "finalizacoes",
    "finalizacoes_no_gol",
    "odds_mandante",
    "odds_empate",
    "odds_visitante",
    "odds_over_2_5",
    "odds_under_2_5",
    "lineup_forca_time",
    "lineup_desfalques_chave",
)

# Histórico point-in-time (forma MMP-5 + médias por mando)
METRICAS_FORMA: tuple[str, ...] = (
    "gols_marcados",
    "gols_sofridos",
    "escanteios",
    "escanteios_sofridos",
    "cartoes",
    "cartoes_sofridos",
    "xg",
    "posse_bola",
    "finalizacoes",
    "finalizacoes_no_gol",
)

_ALIASES_FORMA: dict[str, str] = {
    "gols_marcados": "forma_gols_mmp5",
    "escanteios": "forma_escanteios_mmp5",
}

_ALIASES_MEDIA_MANDANTE: dict[str, str] = {
    "gols_marcados": "media_gols_mandante_temp",
    "escanteios": "media_escanteios_mandante_temp",
}

_ALIASES_MEDIA_VISITANTE: dict[str, str] = {
    "gols_marcados": "media_gols_visitante_temp",
    "escanteios": "media_escanteios_visitante_temp",
}


def coluna_forma(metrica: str) -> str:
    return _ALIASES_FORMA.get(metrica, f"forma_{metrica}_mmp5")


def coluna_media_mandante(metrica: str) -> str:
    return _ALIASES_MEDIA_MANDANTE.get(metrica, f"media_{metrica}_mandante_temp")


def coluna_media_visitante(metrica: str) -> str:
    return _ALIASES_MEDIA_VISITANTE.get(metrica, f"media_{metrica}_visitante_temp")


def coluna_media_mando_atual(metrica: str) -> str:
    if metrica == "gols_marcados":
        return "media_gols_mando_atual"
    if metrica == "escanteios":
        return "media_escanteios_mando_atual"
    return f"media_{metrica}_mando_atual"


def listar_colunas_features_modelo() -> tuple[str, ...]:
    """Colunas numéricas exportadas para o modelo (sem IDs)."""
    cols: list[str] = [coluna_forma(m) for m in METRICAS_FORMA]
    cols.append("forma_jogos_considerados")
    for m in METRICAS_FORMA:
        cols.append(coluna_media_mandante(m))
        cols.append(coluna_media_visitante(m))
    cols.extend(["jogos_mandante_temp", "jogos_visitante_temp"])
    for m in METRICAS_FORMA:
        cols.append(coluna_media_mando_atual(m))
    return tuple(cols)
