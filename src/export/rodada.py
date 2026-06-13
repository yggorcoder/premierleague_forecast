"""
Exportação da próxima rodada para consumo por frontend (JSON + CSV legível).
"""

from __future__ import annotations

import json
import logging
from datetime import date, timedelta
from pathlib import Path
from typing import Literal, Optional

import pandas as pd
from sqlalchemy import text

from src.database.connection import get_session_factory
from src.ingestion.epl_fixtures_fetch import baixar_feed_temporada, normalizar_time_epl
from src.models.dataset import preparar_dataset_partidas
from src.models.pipeline import ModelPipeline

logger = logging.getLogger(__name__)

ModoDemo = Literal["ultima-rodada", "rodada-1"]


def _formatar_tabela_export(pred: pd.DataFrame, nomes: dict[int, str]) -> pd.DataFrame:
    out = pred.copy()
    out["mandante"] = out["casa_id_time"].map(nomes)
    out["visitante"] = out["visitante_id_time"].map(nomes)
    out["prev_over25"] = out["over_2_5"].apply(lambda p: "Over" if p >= 0.5 else "Under")
    out["prev_over105_esc"] = out["over_10_5"].apply(lambda p: "Over" if p >= 0.5 else "Under")
    if "cartoes_over_4_5" in out.columns:
        out["prev_over45_cartoes"] = out["cartoes_over_4_5"].apply(lambda p: "Over" if p >= 0.5 else "Under")
    if "fng_over_8_5" in out.columns:
        out["prev_over85_fng"] = out["fng_over_8_5"].apply(lambda p: "Over" if p >= 0.5 else "Under")

    cols = [
        "rodada",
        "data_jogo",
        "mandante",
        "visitante",
        "lambda_gols_total",
        "prev_over25",
        "over_2_5",
        "prob_mandante",
        "prob_empate",
        "prob_visitante",
        "lambda_escanteios_total",
        "prev_over105_esc",
        "over_10_5",
        "lambda_cartoes_total",
        "prev_over45_cartoes",
        "cartoes_over_4_5",
        "lambda_finalizacoes_no_gol_total",
        "prev_over85_fng",
        "fng_over_8_5",
    ]
    cols = [c for c in cols if c in out.columns]
    tabela = out[cols].sort_values(["rodada", "data_jogo", "mandante"]).reset_index(drop=True)
    if "data_jogo" in tabela.columns:
        tabela["data_jogo"] = pd.to_datetime(tabela["data_jogo"]).dt.strftime("%Y-%m-%d")
    return tabela


def _gravar_rodada(
    tabela: pd.DataFrame,
    temporada: int,
    saida_dir: Path,
    meta: dict | None = None,
) -> pd.DataFrame:
    saida_dir.mkdir(parents=True, exist_ok=True)
    path_csv = saida_dir / f"rodada_{temporada}.csv"
    path_json = saida_dir / f"rodada_{temporada}.json"
    tabela.to_csv(path_csv, index=False, encoding="utf-8")
    demo = bool(meta.get("demo", True)) if meta else True
    payload: dict = {
        "temporada": temporada,
        "demo": demo,
        "modo": meta.get("modo") if meta else None,
        "descricao": meta.get("descricao") if meta else None,
        "partidas": tabela.to_dict(orient="records"),
    }
    path_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    logger.info("Rodada exportada (%s jogos, demo=%s): %s", len(tabela), demo, path_json)
    return tabela


def _partidas_feed_por_rodada(ano_inicio: int, numero_rodada: int) -> list[dict]:
    feed = baixar_feed_temporada(ano_inicio)
    return [x for x in feed if int(x["RoundNumber"]) == numero_rodada]


def _selecionar_predicoes_demo(
    features: pd.DataFrame,
    temporada: int,
    diretorio_modelos: Path,
    jogos_feed: list[dict],
    numero_rodada: int,
) -> pd.DataFrame:
    pipeline = ModelPipeline(diretorio_modelos=diretorio_modelos)
    pred = pipeline.prever(
        features,
        apenas_agendadas=False,
        temporada_predicao=temporada,
    )
    if pred.empty:
        raise ValueError(f"Sem predições para temporada {temporada}.")

    df_part = preparar_dataset_partidas(features)
    base = df_part[df_part["temporada"] == temporada].copy()

    session = get_session_factory()()
    try:
        nomes = _nomes_times(session)
        base["mandante"] = base["casa_id_time"].map(nomes)
        base["visitante"] = base["visitante_id_time"].map(nomes)
    finally:
        session.close()

    pares_feed = {
        (normalizar_time_epl(x["HomeTeam"]), normalizar_time_epl(x["AwayTeam"]))
        for x in jogos_feed
    }
    base["par"] = list(zip(base["mandante"], base["visitante"]))
    ids = base[base["par"].isin(pares_feed)]["id_partida"].tolist()
    if not ids:
        ultima = base["data_jogo"].max()
        ids = base[base["data_jogo"] == ultima]["id_partida"].tolist()
        logger.warning("Fallback: usando última data da temporada (%s).", ultima)

    sel = pred[pred["id_partida"].isin(ids)].copy()
    if sel.empty:
        raise ValueError("Não foi possível alinhar jogos do feed com predições no banco.")

    sel["rodada"] = numero_rodada
    base_data = date.today() + timedelta(days=7)
    sel["data_jogo"] = pd.to_datetime(base_data)
    return sel


def exportar_rodada_demo(
    features: pd.DataFrame,
    temporada: int,
    diretorio_modelos: Path,
    saida_dir: Path,
    modo: ModoDemo = "ultima-rodada",
) -> pd.DataFrame:
    """
    Exporta previsões para demonstração do frontend (intervalo entre temporadas).

    - ultima-rodada: rodada 38 da temporada informada (25/26), datas deslocadas para a próxima semana
    - rodada-1: rodada 1 do mesmo feed, simulando abertura da próxima temporada
    """
    numero = 38 if modo == "ultima-rodada" else 1
    jogos = _partidas_feed_por_rodada(temporada, numero)
    if not jogos:
        raise ValueError(f"Rodada {numero} não encontrada no feed da temporada {temporada}.")

    sel = _selecionar_predicoes_demo(
        features, temporada, diretorio_modelos, jogos, numero_rodada=numero
    )

    session = get_session_factory()()
    try:
        nomes = _nomes_times(session)
    finally:
        session.close()

    tabela = _formatar_tabela_export(sel, nomes)
    desc = (
        f"Demo: rodada {numero} da temporada {temporada}/{temporada + 1} "
        "(previsões reais do modelo; datas exibidas são simuladas)"
    )
    return _gravar_rodada(
        tabela,
        temporada,
        saida_dir,
        meta={"demo": True, "modo": modo, "descricao": desc},
    )


def _nomes_times(session) -> dict[int, str]:
    df = pd.read_sql(text("SELECT id, nome FROM times"), session.bind)
    return dict(zip(df["id"], df["nome"]))


def exportar_rodada_proxima(
    features: pd.DataFrame,
    temporada: int,
    diretorio_modelos: Path,
    saida_dir: Path,
) -> pd.DataFrame:
    """Gera predições só para agendados futuros e exporta JSON/CSV com nomes dos times."""
    saida_dir.mkdir(parents=True, exist_ok=True)
    path_csv = saida_dir / f"rodada_{temporada}.csv"
    path_json = saida_dir / f"rodada_{temporada}.json"

    def _gravar_vazio() -> pd.DataFrame:
        vazio = pd.DataFrame()
        vazio.to_csv(path_csv, index=False, encoding="utf-8")
        path_json.write_text(
            json.dumps({"temporada": temporada, "demo": False, "partidas": []}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        logger.info("Rodada vazia exportada (sem jogos futuros): %s", path_json)
        return vazio

    pipeline = ModelPipeline(diretorio_modelos=diretorio_modelos)
    pred = pipeline.prever(
        features,
        apenas_agendadas=True,
        temporada_predicao=temporada,
    )
    if pred.empty:
        logger.warning("Nenhum jogo agendado na temporada %s.", temporada)
        return _gravar_vazio()

    hoje = date.today()
    if "data_jogo" in pred.columns:
        datas = pd.to_datetime(pred["data_jogo"], errors="coerce").dt.date
        pred = pred[datas >= hoje].copy()
    if pred.empty:
        logger.warning(
            "Nenhum jogo futuro na temporada %s (agendados antigos foram ignorados).",
            temporada,
        )
        return _gravar_vazio()

    session = get_session_factory()()
    try:
        nomes = _nomes_times(session)
    finally:
        session.close()

    tabela = _formatar_tabela_export(pred, nomes)

    tabela.to_csv(path_csv, index=False, encoding="utf-8")
    path_json.write_text(
        json.dumps(
            {
                "temporada": temporada,
                "demo": False,
                "partidas": tabela.to_dict(orient="records"),
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    logger.info("Rodada exportada: %s e %s", path_csv, path_json)
    return tabela
