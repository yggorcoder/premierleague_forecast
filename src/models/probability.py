"""
Conversão de intensidade Poisson (λ) em probabilidades de mercado Over/Under.

Padrão da indústria para mercados de volume (gols e escanteios):
modelamos a contagem esperada e derivamos P(Total > linha) via distribuição de Poisson.
"""

from __future__ import annotations

from math import exp, factorial
from typing import Iterable

import numpy as np


def _poisson_pmf(k: int, lambda_: float) -> float:
    if lambda_ <= 0:
        return 1.0 if k == 0 else 0.0
    return (lambda_ ** k) * exp(-lambda_) / factorial(k)


def probabilidade_over(lambda_: float, linha: float, max_gols: int = 15) -> float:
    """
    P(Total > linha) para variável de contagem com parâmetro λ (Poisson).

    Para linhas asiáticas .5 (ex.: 2.5), Over significa total >= ceil(linha).
    """
    lambda_ = max(float(lambda_), 1e-6)
    limite = int(np.floor(linha))
    # P(X > linha) = 1 - P(X <= floor(linha))
    prob_under_igual = sum(_poisson_pmf(k, lambda_) for k in range(0, limite + 1))
    # Correção numérica para cauda longa
    if limite + 1 < max_gols:
        prob_under_igual = min(1.0, prob_under_igual)
    return float(max(0.0, min(1.0, 1.0 - prob_under_igual)))


def probabilidade_under(lambda_: float, linha: float) -> float:
    """P(Total < linha) = 1 - P(Over)."""
    return 1.0 - probabilidade_over(lambda_, linha)


def estimar_fator_calibracao_lambda(
    y_true: np.ndarray,
    lambda_pred: np.ndarray,
    linha: float = 10.5,
) -> float:
    """
    Escala λ para alinhar taxa prevista de Over com a frequência real no treino.

    Útil quando Poisson/NB subestima Over sistematicamente (ex.: escanteios EPL).
    """
    y = np.asarray(y_true, dtype=float)
    lam = np.clip(np.asarray(lambda_pred, dtype=float), 1e-6, None)
    if len(y) < 20:
        return 1.0

    taxa_real = float(np.mean(y > linha))
    if taxa_real <= 0.02 or taxa_real >= 0.98:
        return 1.0

    taxa_modelo = float(np.mean([probabilidade_over(l, linha) for l in lam]))
    if taxa_modelo <= 1e-4:
        return float(np.clip(np.mean(y) / np.mean(lam), 0.7, 1.5))

    # Busca binária em escala de λ
    lo, hi = 0.5, 2.0
    for _ in range(28):
        mid = (lo + hi) / 2.0
        taxa_mid = float(np.mean([probabilidade_over(l * mid, linha) for l in lam]))
        if taxa_mid < taxa_real:
            lo = mid
        else:
            hi = mid
    return float((lo + hi) / 2.0)


def gerar_probabilidades_linhas(
    lambda_: float,
    linhas: Iterable[float],
) -> dict[str, float]:
    """
    Gera dicionário {over_2_5: 0.62, under_2_5: 0.38, ...} para exportação.
    """
    resultado: dict[str, float] = {}
    for linha in linhas:
        chave_base = str(linha).replace(".", "_")
        p_over = probabilidade_over(lambda_, linha)
        resultado[f"over_{chave_base}"] = round(p_over, 4)
        resultado[f"under_{chave_base}"] = round(1.0 - p_over, 4)
    return resultado


def probabilidade_vitoria_mando(
    lambda_mandante: float,
    lambda_visitante: float,
    max_gols: int = 10,
) -> dict[str, float]:
    """
    Probabilidades 1X2 via matriz de scores independentes (Poisson bivariado).

    Aproximação padrão quando não há modelo copula: gols casa e fora ~ Poisson independentes.
    """
    lambda_mandante = max(float(lambda_mandante), 1e-6)
    lambda_visitante = max(float(lambda_visitante), 1e-6)

    prob_mandante = 0.0
    prob_empate = 0.0
    prob_visitante = 0.0

    for gols_casa in range(max_gols + 1):
        p_casa = _poisson_pmf(gols_casa, lambda_mandante)
        for gols_fora in range(max_gols + 1):
            p_fora = _poisson_pmf(gols_fora, lambda_visitante)
            p = p_casa * p_fora
            if gols_casa > gols_fora:
                prob_mandante += p
            elif gols_casa == gols_fora:
                prob_empate += p
            else:
                prob_visitante += p

    total = prob_mandante + prob_empate + prob_visitante
    if total > 0:
        prob_mandante /= total
        prob_empate /= total
        prob_visitante /= total

    return {
        "prob_mandante": round(prob_mandante, 4),
        "prob_empate": round(prob_empate, 4),
        "prob_visitante": round(prob_visitante, 4),
    }
