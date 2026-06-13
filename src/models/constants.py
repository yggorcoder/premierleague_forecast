"""
Definição de mercados de volume e linhas padrão para probabilidades.
"""

from __future__ import annotations

from enum import Enum

# Mínimo recomendado de partidas encerradas para treino estável
MIN_PARTIDAS_TREINO: int = 5

import os

# Temporada reservada para avaliação (fora do treino por padrão; lê .env)
TEMPORADA_TESTE_PADRAO: int = int(os.getenv("SOFASCORE_TEMPORADA_TESTE", "2026"))

# Diretório padrão de artefatos serializados (joblib)
DIR_MODELOS_PADRAO = "data/models"


class MercadoVolume(str, Enum):
    """Mercados suportados na Fase 1 do motor probabilístico."""

    GOLS_TOTAL = "gols_total"
    ESCANTEIOS_TOTAL = "escanteios_total"
    CARTOES_TOTAL = "cartoes_total"
    FINALIZACOES_NO_GOL_TOTAL = "finalizacoes_no_gol_total"


class AlgoritmoModelo(str, Enum):
    """Algoritmos disponíveis para regressão de contagem."""

    POISSON = "poisson"  # sklearn PoissonRegressor (baseline interpretável)
    XGBOOST = "xgboost"  # XGBRegressor com loss de contagem
    NEGATIVE_BINOMIAL = "negative_binomial"  # Tweedie (variância > média; escanteios)


# Linhas Over/Under comuns no mercado brasileiro
LINHAS_GOLS_PADRAO: tuple[float, ...] = (0.5, 1.5, 2.5, 3.5)
LINHAS_ESCANTEIOS_PADRAO: tuple[float, ...] = (8.5, 9.5, 10.5, 11.5)
LINHAS_CARTOES_PADRAO: tuple[float, ...] = (3.5, 4.5, 5.5, 6.5)
LINHAS_FINALIZACOES_NO_GOL_PADRAO: tuple[float, ...] = (7.5, 8.5, 9.5, 10.5)

# Coluna alvo por mercado no dataset de partida
COL_ALVO: dict[MercadoVolume, str] = {
    MercadoVolume.GOLS_TOTAL: "total_gols",
    MercadoVolume.ESCANTEIOS_TOTAL: "total_escanteios",
    MercadoVolume.CARTOES_TOTAL: "total_cartoes",
    MercadoVolume.FINALIZACOES_NO_GOL_TOTAL: "total_finalizacoes_no_gol",
}


def _ler_algoritmo_env(var: str, padrao: str) -> AlgoritmoModelo:
    valor = os.getenv(var, padrao).strip().lower()
    return AlgoritmoModelo(valor)


def algoritmo_producao_gols() -> AlgoritmoModelo:
    """Padrão produção: xgboost (melhor O/U 2.5 no benchmark 2023)."""
    return _ler_algoritmo_env("ML_ALGORITMO_GOLS", AlgoritmoModelo.XGBOOST.value)


def algoritmo_producao_escanteios() -> AlgoritmoModelo:
    """Padrão produção: xgboost + calibração de λ."""
    return _ler_algoritmo_env("ML_ALGORITMO_ESCANTEIOS", AlgoritmoModelo.XGBOOST.value)


def calibrar_escanteios_producao() -> bool:
    """Liga/desliga calibração de λ em escanteios (padrão atual: desligado)."""
    return os.getenv("ML_CALIBRAR_ESCANTEIOS", "false").lower() in ("1", "true", "yes")


def algoritmo_producao_cartoes() -> AlgoritmoModelo:
    """Padrão produção para cartões: xgboost."""
    return _ler_algoritmo_env("ML_ALGORITMO_CARTOES", AlgoritmoModelo.XGBOOST.value)


def algoritmo_producao_finalizacoes_no_gol() -> AlgoritmoModelo:
    """Padrão produção para chutes no gol: xgboost."""
    return _ler_algoritmo_env("ML_ALGORITMO_FINALIZACOES_NO_GOL", AlgoritmoModelo.XGBOOST.value)
