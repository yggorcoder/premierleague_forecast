"""
Pipeline de treinamento e inferência do motor probabilístico (Etapa D).

Fluxo: features → dataset partida → treino (Poisson/XGBoost) → λ → probabilidades Over/Under.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

import joblib
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression

from src.features.pipeline import FeaturePipeline
from src.models.constants import (
    COL_ALVO,
    LINHAS_CARTOES_PADRAO,
    LINHAS_FINALIZACOES_NO_GOL_PADRAO,
    LINHAS_ESCANTEIOS_PADRAO,
    LINHAS_GOLS_PADRAO,
    MIN_PARTIDAS_TREINO,
    TEMPORADA_TESTE_PADRAO,
    AlgoritmoModelo,
    MercadoVolume,
    algoritmo_producao_escanteios,
    algoritmo_producao_gols,
    algoritmo_producao_cartoes,
    algoritmo_producao_finalizacoes_no_gol,
    calibrar_escanteios_producao,
)
from src.models.dataset import (
    filtrar_colunas_por_competicao,
    filtrar_treino_por_mercado,
    listar_colunas_feature,
    listar_colunas_feature_ativas,
    preparar_dataset_partidas,
    resumo_amostra_treino,
    separar_treino_predicao,
)
from src.models.probability import (
    gerar_probabilidades_linhas,
    probabilidade_vitoria_mando,
)
from src.models.registry import ModelArtifact, listar_modelos
from src.models.trainers import VolumeModelTrainer

logger = logging.getLogger(__name__)


def _caminho_classificador(diretorio: Path, nome: str) -> Path:
    return diretorio / f"{nome}_clf.joblib"


def _treinar_classificador_over_under(
    df_treino: pd.DataFrame,
    colunas: list[str],
    coluna_alvo: str,
    linha: float,
) -> dict | None:
    if coluna_alvo not in df_treino.columns:
        return None
    base = df_treino[df_treino[coluna_alvo].notna()].copy()
    if base.empty:
        return None
    y = (base[coluna_alvo].astype(float) > linha).astype(int)
    if y.nunique() < 2:
        return None

    X = base[colunas].copy()
    medias = X.median(numeric_only=True).fillna(0.0)
    X = X.fillna(medias).fillna(0.0)

    clf = LogisticRegression(max_iter=2000, class_weight="balanced")
    clf.fit(X.values, y.values)
    return {"modelo": clf, "colunas": colunas, "medias": medias.to_dict(), "linha": linha}


def _prever_over_com_classificador(df: pd.DataFrame, pacote: dict) -> np.ndarray:
    X = df[pacote["colunas"]].copy()
    medias = pd.Series(pacote["medias"])
    X = X.fillna(medias).fillna(0.0)
    return np.clip(pacote["modelo"].predict_proba(X.values)[:, 1], 0.0, 1.0)


class ModelPipeline:
    """Orquestra treino, persistência e geração de probabilidades por partida."""

    def __init__(self, diretorio_modelos: Path | str | None = None) -> None:
        self.diretorio_modelos = Path(diretorio_modelos or "data/models")

    def carregar_features(
        self,
        temporada: Optional[int] = None,
        caminho_csv: Optional[Path] = None,
    ) -> pd.DataFrame:
        """Carrega features do CSV em cache ou recalcula via FeaturePipeline."""
        if caminho_csv and caminho_csv.exists():
            logger.info("Lendo features de %s", caminho_csv)
            return pd.read_csv(caminho_csv, parse_dates=["data_jogo"])

        logger.info("Recalculando features via FeaturePipeline...")
        return FeaturePipeline().executar(temporada=temporada, exportar_csv=None)

    def treinar(
        self,
        df_features: pd.DataFrame,
        algoritmo: AlgoritmoModelo | None = None,
        algoritmo_escanteios: AlgoritmoModelo | None = None,
        temporada_teste: int = TEMPORADA_TESTE_PADRAO,
        calibrar_escanteios: bool | None = None,
    ) -> dict[str, ModelArtifact]:
        """
        Treina modelos de gols totais e escanteios totais.

        Returns:
            Dicionário mercado → artefato salvo em disco.
        """
        df_partidas = preparar_dataset_partidas(df_features)
        df_treino, _ = separar_treino_predicao(
            df_partidas,
            temporada_teste=temporada_teste,
        )

        if len(df_treino) < MIN_PARTIDAS_TREINO:
            logger.warning(
                "Apenas %d partidas encerradas no treino (recomendado >= %d). "
                "Métricas podem ser instáveis — ingira mais histórico.",
                len(df_treino),
                MIN_PARTIDAS_TREINO,
            )

        if df_treino.empty:
            raise ValueError("Nenhuma partida encerrada disponível para treino.")

        resumo = resumo_amostra_treino(df_treino, temporada_teste)
        logger.info(
            "Amostra de treino: %d partidas | temporadas %s | teste reservada: %s",
            resumo["partidas_treino"],
            resumo.get("temporadas"),
            temporada_teste,
        )

        colunas = filtrar_colunas_por_competicao(listar_colunas_feature(df_partidas))
        colunas = listar_colunas_feature_ativas(df_treino, colunas)
        if not colunas:
            raise ValueError("Nenhuma coluna de feature numérica encontrada.")

        algo_gols = algoritmo or algoritmo_producao_gols()
        algo_esc = algoritmo_escanteios or algoritmo_producao_escanteios()
        algo_cartoes = algoritmo_producao_cartoes()
        algo_fng = algoritmo_producao_finalizacoes_no_gol()
        calibrar_esc = (
            calibrar_escanteios_producao()
            if calibrar_escanteios is None
            else calibrar_escanteios
        )

        logger.info(
            "Produção: gols=%s | escanteios=%s | cartoes=%s | chutes_gol=%s | calibrar_esc=%s",
            algo_gols.value,
            algo_esc.value,
            algo_cartoes.value,
            algo_fng.value,
            calibrar_esc,
        )

        configs: list[tuple[MercadoVolume, tuple[float, ...], AlgoritmoModelo, bool]] = [
            (MercadoVolume.GOLS_TOTAL, LINHAS_GOLS_PADRAO, algo_gols, False),
            (MercadoVolume.ESCANTEIOS_TOTAL, LINHAS_ESCANTEIOS_PADRAO, algo_esc, calibrar_esc),
            (MercadoVolume.CARTOES_TOTAL, LINHAS_CARTOES_PADRAO, algo_cartoes, False),
            (MercadoVolume.FINALIZACOES_NO_GOL_TOTAL, LINHAS_FINALIZACOES_NO_GOL_PADRAO, algo_fng, False),
        ]

        artefatos: dict[str, ModelArtifact] = {}
        for mercado, linhas, algo_mercado, calibrar in configs:
            col_alvo = COL_ALVO[mercado]
            df_mercado = filtrar_treino_por_mercado(df_treino, col_alvo)
            if len(df_mercado) < MIN_PARTIDAS_TREINO:
                logger.warning(
                    "Mercado %s: apenas %d partidas com alvo '%s' (mínimo %d).",
                    mercado.value,
                    len(df_mercado),
                    col_alvo,
                    MIN_PARTIDAS_TREINO,
                )
            if df_mercado.empty:
                raise ValueError(
                    f"Nenhuma partida com alvo '{col_alvo}' para treinar {mercado.value}."
                )

            trainer = VolumeModelTrainer(
                mercado=mercado,
                algoritmo=algo_mercado,
                linhas_probabilidade=linhas,
                calibrar_lambda=calibrar,
                linha_calibracao=10.5,
            )
            artifact = trainer.treinar(
                df_treino=df_mercado,
                colunas_feature=colunas,
                coluna_alvo=col_alvo,
            )
            artifact.salvar(self.diretorio_modelos)
            artefatos[mercado.value] = artifact

        # Modelo híbrido (classificador) para melhorar decisão binária de linhas fixas.
        cls_fng = _treinar_classificador_over_under(df_treino, colunas, "total_finalizacoes_no_gol", linha=8.5)
        if cls_fng is not None:
            joblib.dump(cls_fng, _caminho_classificador(self.diretorio_modelos, "fng_over_8_5"))

        logger.info("Modelos salvos em %s", self.diretorio_modelos.resolve())
        return artefatos

    def prever(
        self,
        df_features: pd.DataFrame,
        apenas_agendadas: bool = False,
        temporada_teste: int = TEMPORADA_TESTE_PADRAO,
        temporada_predicao: Optional[int] = None,
    ) -> pd.DataFrame:
        """
        Gera λ e probabilidades Over/Under para partidas futuras (ou todas).

        Requer modelos treinados em `diretorio_modelos`.
        """
        mercados_disponiveis = listar_modelos(self.diretorio_modelos)
        if not mercados_disponiveis:
            raise FileNotFoundError(
                f"Nenhum modelo em {self.diretorio_modelos}. Execute o treino antes."
            )

        df_partidas = preparar_dataset_partidas(df_features)
        _, df_pred = separar_treino_predicao(
            df_partidas,
            temporada_teste=temporada_teste,
            temporada_predicao=temporada_predicao,
        )

        if apenas_agendadas:
            alvo = df_pred[df_pred["status"] == "agendado"].copy()
        else:
            alvo = df_pred.copy()

        if alvo.empty:
            logger.warning("Nenhuma partida elegível para predição.")
            return alvo

        alvo = alvo.reset_index(drop=True)
        resultado = alvo[
            ["id_partida", "temporada", "rodada", "data_jogo", "status", "casa_id_time", "visitante_id_time"]
        ].copy().reset_index(drop=True)

        # --- Gols totais ---
        if MercadoVolume.GOLS_TOTAL.value in mercados_disponiveis:
            art_gols = ModelArtifact.carregar(self.diretorio_modelos, MercadoVolume.GOLS_TOTAL)
            trainer_gols = VolumeModelTrainer(MercadoVolume.GOLS_TOTAL)
            trainer_gols.artifact = art_gols
            lambda_gols = trainer_gols.prever_lambda(alvo)
            resultado["lambda_gols_total"] = np.round(lambda_gols, 3)

            probs_gols = pd.DataFrame(
                [gerar_probabilidades_linhas(lam, art_gols.linhas_probabilidade) for lam in lambda_gols]
            ).reset_index(drop=True)
            resultado = pd.concat([resultado, probs_gols], axis=1)

            # 1X2 derivado do rateio de λ entre mandante e visitante
            probs_1x2 = []
            for idx in range(len(alvo)):
                row = alvo.iloc[idx]
                forma_casa = row.get("casa_forma_gols_mmp5") or row.get("casa_media_gols_mando_atual") or 1.0
                forma_vis = row.get("visitante_forma_gols_mmp5") or row.get(
                    "visitante_media_gols_visitante_temp"
                ) or 1.0
                peso_casa = float(forma_casa) / (float(forma_casa) + float(forma_vis) + 1e-6)
                lam_total = float(lambda_gols[idx])
                lam_casa = lam_total * peso_casa
                lam_vis = lam_total - lam_casa
                probs_1x2.append(probabilidade_vitoria_mando(lam_casa, lam_vis))
            resultado = pd.concat(
                [resultado, pd.DataFrame(probs_1x2).reset_index(drop=True)],
                axis=1,
            )

        # --- Escanteios totais ---
        if MercadoVolume.ESCANTEIOS_TOTAL.value in mercados_disponiveis:
            art_esc = ModelArtifact.carregar(self.diretorio_modelos, MercadoVolume.ESCANTEIOS_TOTAL)
            trainer_esc = VolumeModelTrainer(MercadoVolume.ESCANTEIOS_TOTAL)
            trainer_esc.artifact = art_esc
            lambda_esc = trainer_esc.prever_lambda(alvo)
            resultado["lambda_escanteios_total"] = np.round(lambda_esc, 3)

            probs_esc = pd.DataFrame(
                [gerar_probabilidades_linhas(lam, art_esc.linhas_probabilidade) for lam in lambda_esc]
            ).reset_index(drop=True)
            resultado = pd.concat([resultado, probs_esc], axis=1)

        # --- Cartões totais ---
        if MercadoVolume.CARTOES_TOTAL.value in mercados_disponiveis:
            art_cart = ModelArtifact.carregar(self.diretorio_modelos, MercadoVolume.CARTOES_TOTAL)
            trainer_cart = VolumeModelTrainer(MercadoVolume.CARTOES_TOTAL)
            trainer_cart.artifact = art_cart
            lambda_cart = trainer_cart.prever_lambda(alvo)
            resultado["lambda_cartoes_total"] = np.round(lambda_cart, 3)

            probs_cart = pd.DataFrame(
                [gerar_probabilidades_linhas(lam, art_cart.linhas_probabilidade) for lam in lambda_cart]
            ).reset_index(drop=True)
            probs_cart = probs_cart.rename(
                columns={c: f"cartoes_{c}" for c in probs_cart.columns if c.startswith(("over_", "under_"))}
            )
            resultado = pd.concat([resultado, probs_cart], axis=1)

        # --- Chutes no gol totais ---
        if MercadoVolume.FINALIZACOES_NO_GOL_TOTAL.value in mercados_disponiveis:
            art_fng = ModelArtifact.carregar(self.diretorio_modelos, MercadoVolume.FINALIZACOES_NO_GOL_TOTAL)
            trainer_fng = VolumeModelTrainer(MercadoVolume.FINALIZACOES_NO_GOL_TOTAL)
            trainer_fng.artifact = art_fng
            lambda_fng = trainer_fng.prever_lambda(alvo)
            resultado["lambda_finalizacoes_no_gol_total"] = np.round(lambda_fng, 3)

            probs_fng = pd.DataFrame(
                [gerar_probabilidades_linhas(lam, art_fng.linhas_probabilidade) for lam in lambda_fng]
            ).reset_index(drop=True)
            path_cls_fng = _caminho_classificador(self.diretorio_modelos, "fng_over_8_5")
            if path_cls_fng.exists():
                cls_fng = joblib.load(path_cls_fng)
                p_over85 = _prever_over_com_classificador(alvo, cls_fng)
                probs_fng["over_8_5"] = np.round(p_over85, 4)
                probs_fng["under_8_5"] = np.round(1.0 - p_over85, 4)
            probs_fng = probs_fng.rename(
                columns={c: f"fng_{c}" for c in probs_fng.columns if c.startswith(("over_", "under_"))}
            )
            resultado = pd.concat([resultado, probs_fng], axis=1)

        return resultado

    def executar_treino_e_predicao(
        self,
        temporada: Optional[int] = None,
        caminho_features: Optional[Path] = None,
        algoritmo: Optional[AlgoritmoModelo] = None,
        exportar_predicoes: Optional[Path] = None,
    ) -> tuple[dict[str, ModelArtifact], pd.DataFrame]:
        """Atalho: carrega features → treina → prediz partidas agendadas."""
        features = self.carregar_features(temporada=temporada, caminho_csv=caminho_features)
        artefatos = self.treinar(features, algoritmo=algoritmo)
        predicoes = self.prever(features, apenas_agendadas=True)

        if exportar_predicoes is not None and not predicoes.empty:
            exportar_predicoes.parent.mkdir(parents=True, exist_ok=True)
            predicoes.to_csv(exportar_predicoes, index=False, encoding="utf-8")
            logger.info("Predições exportadas para %s", exportar_predicoes)

        return artefatos, predicoes
