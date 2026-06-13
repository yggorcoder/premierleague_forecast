"""
Montagem do dataset em nível de partida para modelagem de volume.

Agrega features dos dois times (mandante e visitante) em uma única linha por jogo,
com alvos de volume para partidas encerradas.
"""

from __future__ import annotations

import logging
import os
from typing import Optional

import numpy as np
import pandas as pd

from src.features.metricas import listar_colunas_features_modelo
from src.features.schemas import COLUNAS_FEATURES
from src.models.constants import TEMPORADA_TESTE_PADRAO

logger = logging.getLogger(__name__)

# Features numéricas usadas pelo modelo (prefixadas por mando no merge)
_FEATURES_BASE: tuple[str, ...] = tuple(
    dict.fromkeys((*COLUNAS_FEATURES, *listar_colunas_features_modelo()))
)

_COLUNAS_CHAVE_PARTIDA: tuple[str, ...] = (
    "id_partida",
    "temporada",
    "rodada",
    "data_jogo",
    "status",
)


def _prefixar_colunas(df: pd.DataFrame, prefixo: str, colunas: tuple[str, ...]) -> pd.DataFrame:
    renomear = {c: f"{prefixo}_{c}" for c in colunas if c in df.columns}
    return df.rename(columns=renomear)


def _adicionar_features_mercado(partidas: pd.DataFrame) -> pd.DataFrame:
    """Features derivadas para mercados de volume (escanteios/chutes/cartões)."""
    p = partidas.copy()

    def _soma(a: str, b: str, out: str) -> None:
        if a in p.columns and b in p.columns:
            p[out] = p[a].astype(float) + p[b].astype(float)

    def _diff(a: str, b: str, out: str) -> None:
        if a in p.columns and b in p.columns:
            p[out] = p[a].astype(float) - p[b].astype(float)

    # Escanteios: produção própria + concessão do adversário (proxy de pressão)
    _soma("casa_forma_escanteios_mmp5", "visitante_forma_escanteios_mmp5", "sum_forma_escanteios_mmp5")
    _soma(
        "casa_forma_escanteios_sofridos_mmp5",
        "visitante_forma_escanteios_sofridos_mmp5",
        "sum_forma_escanteios_sofridos_mmp5",
    )
    _diff("casa_forma_escanteios_mmp5", "visitante_forma_escanteios_mmp5", "diff_forma_escanteios_mmp5")
    _soma(
        "casa_forma_escanteios_mmp5",
        "visitante_forma_escanteios_sofridos_mmp5",
        "pressao_escanteios_casa",
    )
    _soma(
        "visitante_forma_escanteios_mmp5",
        "casa_forma_escanteios_sofridos_mmp5",
        "pressao_escanteios_visitante",
    )
    _soma("pressao_escanteios_casa", "pressao_escanteios_visitante", "pressao_escanteios_total")
    _soma(
        "casa_media_escanteios_mando_atual",
        "visitante_media_escanteios_mando_atual",
        "sum_media_escanteios_mando_atual",
    )

    # Chutes no gol: ritmo de finalizações qualificadas
    _soma(
        "casa_forma_finalizacoes_no_gol_mmp5",
        "visitante_forma_finalizacoes_no_gol_mmp5",
        "sum_forma_finalizacoes_no_gol_mmp5",
    )
    _soma(
        "casa_media_finalizacoes_no_gol_mando_atual",
        "visitante_media_finalizacoes_no_gol_mando_atual",
        "sum_media_finalizacoes_no_gol_mando_atual",
    )

    # Cartões: intensidade disciplinar recente combinada
    _soma("casa_forma_cartoes_mmp5", "visitante_forma_cartoes_mmp5", "sum_forma_cartoes_mmp5")
    _soma(
        "casa_forma_cartoes_sofridos_mmp5",
        "visitante_forma_cartoes_sofridos_mmp5",
        "sum_forma_cartoes_sofridos_mmp5",
    )
    _soma("sum_forma_cartoes_mmp5", "sum_forma_cartoes_sofridos_mmp5", "intensidade_cartoes_mmp5")

    return p


def preparar_dataset_partidas(df_features: pd.DataFrame) -> pd.DataFrame:
    """
    Converte visão time×partida em visão partida (1 linha por jogo).

    Args:
        df_features: Saída do FeaturePipeline ou CSV equivalente.

    Returns:
        DataFrame com features casa/visitante e totais observados.
    """
    if df_features.empty:
        return pd.DataFrame()

    df = df_features.copy()
    df["data_jogo"] = pd.to_datetime(df["data_jogo"])
    df["status"] = df["status"].astype(str).str.lower()

    casa = df[df["mando"] == "casa"].copy()
    visitante = df[df["mando"] == "visitante"].copy()

    if casa.empty or visitante.empty:
        logger.warning("Dataset incompleto: faltam linhas de mandante ou visitante.")
        return pd.DataFrame()

    cols_casa = [
        "id_time",
        "id_adversario",
        "gols_marcados",
        "escanteios",
        "cartoes",
        "finalizacoes_no_gol",
        "odds_mandante",
        "odds_empate",
        "odds_visitante",
        "odds_over_2_5",
        "odds_under_2_5",
        "lineup_forca_time",
        "lineup_desfalques_chave",
        *_FEATURES_BASE,
    ]
    cols_visitante = [
        "id_time",
        "id_adversario",
        "gols_marcados",
        "escanteios",
        "cartoes",
        "finalizacoes_no_gol",
        "odds_mandante",
        "odds_empate",
        "odds_visitante",
        "odds_over_2_5",
        "odds_under_2_5",
        "lineup_forca_time",
        "lineup_desfalques_chave",
        *_FEATURES_BASE,
    ]

    casa = _prefixar_colunas(casa, "casa", tuple(c for c in cols_casa if c not in _COLUNAS_CHAVE_PARTIDA))
    visitante = _prefixar_colunas(
        visitante,
        "visitante",
        tuple(c for c in cols_visitante if c not in _COLUNAS_CHAVE_PARTIDA),
    )

    partidas = casa.merge(
        visitante,
        on=list(_COLUNAS_CHAVE_PARTIDA),
        how="inner",
        validate="one_to_one",
    )

    partidas["total_gols"] = partidas["casa_gols_marcados"].astype(float) + partidas[
        "visitante_gols_marcados"
    ].astype(float)
    partidas["total_escanteios"] = partidas["casa_escanteios"].astype(float) + partidas[
        "visitante_escanteios"
    ].astype(float)
    if "casa_cartoes" in partidas.columns and "visitante_cartoes" in partidas.columns:
        partidas["total_cartoes"] = partidas["casa_cartoes"].astype(float) + partidas[
            "visitante_cartoes"
        ].astype(float)
    else:
        partidas["total_cartoes"] = np.nan
    if "casa_finalizacoes_no_gol" in partidas.columns and "visitante_finalizacoes_no_gol" in partidas.columns:
        partidas["total_finalizacoes_no_gol"] = partidas["casa_finalizacoes_no_gol"].astype(float) + partidas[
            "visitante_finalizacoes_no_gol"
        ].astype(float)
    else:
        partidas["total_finalizacoes_no_gol"] = np.nan

    # Em jogos agendados os alvos são NaN (correto para predição)
    partidas.loc[
        partidas["status"] != "encerrado",
        ["total_gols", "total_escanteios", "total_cartoes", "total_finalizacoes_no_gol"],
    ] = np.nan

    partidas = _adicionar_features_mercado(partidas)
    partidas = partidas.sort_values(["data_jogo", "rodada", "id_partida"]).reset_index(drop=True)
    return partidas


def listar_colunas_feature(df_partidas: pd.DataFrame) -> list[str]:
    """Retorna colunas de entrada numéricas (features prefixadas casa/visitante)."""
    return [
        c
        for c in df_partidas.columns
        if (c.startswith("casa_") or c.startswith("visitante_"))
        and c
        not in {
            "casa_gols_marcados",
            "visitante_gols_marcados",
            "casa_escanteios",
            "visitante_escanteios",
            "casa_cartoes",
            "visitante_cartoes",
            "casa_finalizacoes_no_gol",
            "visitante_finalizacoes_no_gol",
        }
        and c not in {"casa_id_time", "visitante_id_time", "casa_id_adversario", "visitante_id_adversario"}
        and pd.api.types.is_numeric_dtype(df_partidas[c])
    ]


def listar_colunas_feature_ativas(
    df_treino: pd.DataFrame,
    colunas: list[str],
    min_frac_nao_zero: float = 0.01,
) -> list[str]:
    """Remove colunas sem variância (ex.: xG/posse zeradas na EPL)."""
    ativas: list[str] = []
    for c in colunas:
        if c not in df_treino.columns:
            continue
        s = df_treino[c]
        if s.notna().sum() == 0:
            continue
        if (s.fillna(0).abs() > 1e-9).mean() < min_frac_nao_zero:
            continue
        ativas.append(c)
    return ativas


def filtrar_colunas_por_competicao(colunas: list[str]) -> list[str]:
    """EPL via football-data não traz xG/posse — evita ruído."""
    comp = os.getenv("COMPETICAO", "").upper()
    if comp != "EPL":
        return colunas
    bloqueadas = ("xg", "posse_bola")
    return [c for c in colunas if not any(b in c for b in bloqueadas)]


def resumo_amostra_treino(df_treino: pd.DataFrame, temporada_teste: int) -> dict[str, object]:
    """Estatísticas de volume de treino (para diagnóstico de assertividade)."""
    if df_treino.empty or "temporada" not in df_treino.columns:
        return {"partidas_treino": 0, "temporadas": [], "temporada_teste": temporada_teste}
    temps = sorted(int(t) for t in df_treino["temporada"].dropna().unique())
    return {
        "partidas_treino": int(len(df_treino)),
        "temporadas": temps,
        "temporada_teste": temporada_teste,
        "partidas_por_temporada": df_treino.groupby("temporada").size().to_dict(),
    }


def separar_treino_predicao(
    df_partidas: pd.DataFrame,
    apenas_encerrado_treino: bool = True,
    temporada_teste: int = TEMPORADA_TESTE_PADRAO,
    excluir_temporada_teste_do_treino: bool = True,
    temporada_predicao: Optional[int] = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """
    Separa partidas para treino e predição.

  - Treino: encerradas, com placar; exclui `temporada_teste` (padrão 2026).
  - Predição: temporada `temporada_predicao` se informada; senão `temporada_teste`.
    """
    df = df_partidas.copy()
    encerrado = df["status"] == "encerrado"
    tem_gols = df["total_gols"].notna()

    treino = df[encerrado & tem_gols].copy()
    if excluir_temporada_teste_do_treino and "temporada" in treino.columns:
        treino = treino[treino["temporada"] != temporada_teste].copy()

    temp_pred = temporada_predicao if temporada_predicao is not None else temporada_teste
    if apenas_encerrado_treino:
        predicao = df[df["temporada"] == temp_pred].copy()
    else:
        predicao = df[~encerrado].copy()

    return treino, predicao


def filtrar_treino_por_mercado(
    df_treino: pd.DataFrame,
    coluna_alvo: str,
) -> pd.DataFrame:
    """Subconjunto de treino com alvo válido (ex.: escanteios só onde há stats)."""
    if df_treino.empty:
        return df_treino
    return df_treino[df_treino[coluna_alvo].notna()].copy()


def imputar_features(
    X: pd.DataFrame,
    medias: Optional[pd.Series] = None,
) -> tuple[pd.DataFrame, pd.Series]:
    """
    Preenche NaN com medianas do treino (evita perda de linhas em amostras pequenas).

    Returns:
        (X imputado, série de medianas para reutilizar na predição)
    """
    X = X.copy()
    if medias is None:
        medias = X.median(numeric_only=True)
    # Colunas 100% ausentes (ex.: xG na EPL football-data) → mediana NaN → usar 0
    medias = medias.fillna(0.0)
    X = X.fillna(medias).fillna(0.0)
    return X, medias
