"""
Treinamento de regressores de contagem para mercados de volume.

PoissonRegressor (sklearn): baseline estatístico alinhado à conversão de probabilidades.
XGBRegressor: captura não-linearidades quando a amostra crescer.
"""

from __future__ import annotations

import logging
from typing import Any

import numpy as np
import pandas as pd
from sklearn.linear_model import PoissonRegressor, TweedieRegressor
from sklearn.metrics import mean_absolute_error, mean_poisson_deviance
from xgboost import XGBRegressor

from src.models.constants import AlgoritmoModelo, MercadoVolume
from src.models.dataset import imputar_features
from src.models.probability import estimar_fator_calibracao_lambda
from src.models.registry import ModelArtifact

logger = logging.getLogger(__name__)


def _criar_estimador(algoritmo: AlgoritmoModelo) -> Any:
    if algoritmo == AlgoritmoModelo.POISSON:
        return PoissonRegressor(alpha=0.1, max_iter=500)
    if algoritmo == AlgoritmoModelo.XGBOOST:
        return XGBRegressor(
            objective="count:poisson",
            n_estimators=80,
            max_depth=3,
            learning_rate=0.08,
            subsample=0.9,
            colsample_bytree=0.9,
            random_state=42,
        )
    if algoritmo == AlgoritmoModelo.NEGATIVE_BINOMIAL:
        # Tweedie power∈(1,2): variância cresce mais que a média (overdispersão)
        return TweedieRegressor(power=1.5, alpha=0.1, max_iter=500)
    raise ValueError(f"Algoritmo não suportado: {algoritmo}")


def _calcular_metricas(y_true: np.ndarray, y_pred: np.ndarray) -> dict[str, float]:
    y_pred = np.clip(y_pred, 1e-6, None)
    metricas = {
        "mae": float(mean_absolute_error(y_true, y_pred)),
        "media_observada": float(np.mean(y_true)),
        "media_predita": float(np.mean(y_pred)),
    }
    try:
        metricas["poisson_deviance"] = float(mean_poisson_deviance(y_true, y_pred))
    except ValueError:
        metricas["poisson_deviance"] = float("nan")
    return metricas


class VolumeModelTrainer:
    """Treina um modelo de λ (intensidade) para um mercado de volume."""

    def __init__(
        self,
        mercado: MercadoVolume,
        algoritmo: AlgoritmoModelo = AlgoritmoModelo.POISSON,
        linhas_probabilidade: tuple[float, ...] = (0.5, 1.5, 2.5, 3.5),
        calibrar_lambda: bool = False,
        linha_calibracao: float = 10.5,
    ) -> None:
        self.mercado = mercado
        self.algoritmo = algoritmo
        self.linhas_probabilidade = list(linhas_probabilidade)
        self.calibrar_lambda = calibrar_lambda
        self.linha_calibracao = linha_calibracao
        self.artifact: ModelArtifact | None = None

    def treinar(
        self,
        df_treino: pd.DataFrame,
        colunas_feature: list[str],
        coluna_alvo: str,
    ) -> ModelArtifact:
        """
        Ajusta o regressor e empacota o artefato serializável.

        Raises:
            ValueError: Se não houver amostras ou colunas válidas.
        """
        if df_treino.empty:
            raise ValueError("Dataset de treino vazio.")

        X_raw = df_treino[colunas_feature]
        y = df_treino[coluna_alvo].astype(float).values

        X, medias = imputar_features(X_raw)
        estimador = _criar_estimador(self.algoritmo)
        estimador.fit(X.values, y)

        y_pred = np.clip(estimador.predict(X.values), 1e-6, None)
        fator_cal = 1.0
        if self.calibrar_lambda:
            fator_cal = estimar_fator_calibracao_lambda(y, y_pred, linha=self.linha_calibracao)
            y_pred = y_pred * fator_cal

        metricas = _calcular_metricas(y, y_pred)
        metricas["fator_calibracao_lambda"] = fator_cal

        self.artifact = ModelArtifact(
            mercado=self.mercado.value,
            algoritmo=self.algoritmo.value,
            colunas_feature=colunas_feature,
            modelo=estimador,
            medias_imputacao=medias.to_dict(),
            linhas_probabilidade=self.linhas_probabilidade,
            metricas_treino=metricas,
            fator_calibracao_lambda=fator_cal,
        )
        logger.info(
            "Modelo %s treinado (%s) — MAE=%.3f, λ̄_pred=%.3f",
            self.mercado.value,
            self.algoritmo.value,
            metricas["mae"],
            metricas["media_predita"],
        )
        return self.artifact

    def prever_lambda(self, df: pd.DataFrame) -> np.ndarray:
        """Retorna intensidade λ prevista para cada partida."""
        if self.artifact is None:
            raise RuntimeError("Modelo não treinado. Execute treinar() ou carregue um artefato.")

        X_raw = df[self.artifact.colunas_feature]
        medias = pd.Series(self.artifact.medias_imputacao)
        X, _ = imputar_features(X_raw, medias=medias)
        lam = np.clip(self.artifact.modelo.predict(X.values), 1e-6, None)
        return lam * float(self.artifact.fator_calibracao_lambda or 1.0)
