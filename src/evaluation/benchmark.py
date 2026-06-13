"""
Compara algoritmos (Poisson, XGBoost, Negative Binomial) na temporada de teste.
"""

from __future__ import annotations

import logging
import shutil
from pathlib import Path
from typing import Optional

import pandas as pd

from src.evaluation.assertividade import executar_avaliacao_temporada_teste
from src.models.constants import TEMPORADA_TESTE_PADRAO, AlgoritmoModelo
from src.models.dataset import preparar_dataset_partidas, resumo_amostra_treino, separar_treino_predicao
from src.models.pipeline import ModelPipeline

logger = logging.getLogger(__name__)


def executar_benchmark(
    caminho_features: Path,
    temporada_teste: int = TEMPORADA_TESTE_PADRAO,
    diretorio_base: Path | None = None,
) -> pd.DataFrame:
    """
    Treina e avalia cada algoritmo em diretório isolado; retorna tabela comparativa.
    """
    base = diretorio_base or (caminho_features.parent / "benchmark_models")
    if base.exists():
        shutil.rmtree(base)
    base.mkdir(parents=True, exist_ok=True)

    features = pd.read_csv(caminho_features, parse_dates=["data_jogo"])
    df_part = preparar_dataset_partidas(features)
    df_treino, df_teste = separar_treino_predicao(df_part, temporada_teste=temporada_teste)
    resumo = resumo_amostra_treino(df_treino, temporada_teste)

    linhas: list[dict[str, object]] = []
    configs = [
        ("poisson", AlgoritmoModelo.POISSON, AlgoritmoModelo.POISSON, False),
        ("xgboost", AlgoritmoModelo.XGBOOST, AlgoritmoModelo.XGBOOST, False),
        (
            "nb_calibrado",
            AlgoritmoModelo.POISSON,
            AlgoritmoModelo.NEGATIVE_BINOMIAL,
            True,
        ),
    ]

    for nome, algo_gols, algo_esc, calibrar in configs:
        dir_modelos = base / nome
        pipeline = ModelPipeline(diretorio_modelos=dir_modelos)
        pipeline.treinar(
            features,
            algoritmo=algo_gols,
            algoritmo_escanteios=algo_esc,
            temporada_teste=temporada_teste,
            calibrar_escanteios=calibrar,
        )
        aval = executar_avaliacao_temporada_teste(
            caminho_features,
            temporada_teste=temporada_teste,
            diretorio_modelos=dir_modelos,
        )
        resumo_df = aval["resumo"]
        for _, row in resumo_df.iterrows():
            linhas.append(
                {
                    "config": nome,
                    "partidas_treino": resumo["partidas_treino"],
                    "partidas_teste": len(df_teste[df_teste["status"] == "encerrado"]),
                    "mercado": row["mercado"],
                    "modelo": row["modelo"],
                    "baseline": row.get("baseline"),
                }
            )

    resultado = pd.DataFrame(linhas)
    out = caminho_features.parent / f"benchmark_{temporada_teste}.csv"
    resultado.to_csv(out, index=False, encoding="utf-8")
    logger.info("Benchmark salvo em %s", out)
    return resultado
