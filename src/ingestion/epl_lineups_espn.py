"""
Geração de sinais de escalação da EPL via ESPN (soccerdata).

Fonte gratuita com menor bloqueio anti-bot que FBref no ambiente atual.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Iterable

import pandas as pd
import soccerdata as sd

from src.ingestion.epl_lineups_common import (
    agregar_starters,
    construir_sinais_partida,
)
from src.ingestion.epl_fixtures_fetch import normalizar_time_epl

logger = logging.getLogger(__name__)


def _preparar_schedule(schedule: pd.DataFrame, temporada: int) -> pd.DataFrame:
    out = schedule.reset_index().copy()
    out = out.rename(columns={"date": "data_jogo"})
    out["temporada"] = temporada
    out["data_jogo"] = pd.to_datetime(out["data_jogo"], errors="coerce", utc=True).dt.tz_convert(None).dt.normalize()
    out["home_team"] = out["home_team"].astype(str).map(normalizar_time_epl)
    out["away_team"] = out["away_team"].astype(str).map(normalizar_time_epl)
    out["game_id"] = out["game_id"].astype(str)
    return out[
        out["game_id"].notna()
        & out["home_team"].notna()
        & out["away_team"].notna()
        & out["data_jogo"].notna()
    ].copy()


def _preparar_lineup(
    lineup: pd.DataFrame,
    schedule: pd.DataFrame,
    temporada: int,
) -> pd.DataFrame:
    out = lineup.reset_index().copy()
    out["temporada"] = temporada
    out = out[out["sub_in"] == "start"].copy()
    out = out.rename(columns={"game": "game_label", "team": "team_nome"})
    mapa_jogos = schedule[["game_id", "game"]].drop_duplicates().rename(columns={"game": "game_label"})
    out = out.merge(mapa_jogos, on="game_label", how="left")
    out["game_id"] = out["game_id"].astype(str)
    out["team_nome"] = out["team_nome"].astype(str).map(normalizar_time_epl)
    return out.dropna(subset=["game_id"])


def _baixar_lineups_resiliente(
    espn: sd.ESPN,
    game_ids: list[int],
    lote: int = 25,
) -> pd.DataFrame:
    """Baixa lineups em lotes; em falha, tenta jogo a jogo e ignora erros pontuais."""
    frames: list[pd.DataFrame] = []
    falhas: list[int] = []
    ids = list(dict.fromkeys(game_ids))
    total = len(ids)

    for inicio in range(0, total, lote):
        lote_ids = ids[inicio : inicio + lote]
        try:
            parte = espn.read_lineup(match_id=lote_ids)
            if parte is not None and not parte.empty:
                frames.append(parte)
            logger.info("ESPN lineups %d/%d", min(inicio + len(lote_ids), total), total)
            continue
        except Exception as exc:
            logger.warning("Lote falhou (%s). Tentando jogo a jogo...", exc)

        for gid in lote_ids:
            try:
                parte = espn.read_lineup(match_id=gid)
                if parte is not None and not parte.empty:
                    frames.append(parte)
            except Exception:
                falhas.append(gid)

    if falhas:
        logger.warning("ESPN: %d jogos sem lineup (erro de rede/API).", len(falhas))

    if not frames:
        raise ConnectionError("Nenhum lineup ESPN foi baixado.")

    return pd.concat(frames, ignore_index=False)


def gerar_sinais_lineup_espn(
    temporadas: Iterable[int],
    destino_csv: Path,
    janela_historico: int = 10,
) -> pd.DataFrame:
    seasons = sorted({int(x) for x in temporadas})
    if not seasons:
        raise ValueError("Informe ao menos uma temporada.")

    partes_finais: list[pd.DataFrame] = []
    for temporada in seasons:
        espn = sd.ESPN(leagues="ENG-Premier League", seasons=[str(temporada)])
        schedule = _preparar_schedule(espn.read_schedule(), temporada)
        if schedule.empty:
            logger.warning("ESPN: temporada %s sem jogos no schedule.", temporada)
            continue

        logger.info("ESPN %s: baixando lineups de %d jogos...", temporada, len(schedule))
        lineup_raw = _baixar_lineups_resiliente(
            espn,
            [int(x) for x in schedule["game_id"].unique()],
        )
        lineup = _preparar_lineup(lineup_raw, schedule, temporada)
        starters = agregar_starters(lineup)
        parte = construir_sinais_partida(schedule, starters, janela_historico=janela_historico)
        partes_finais.append(parte)
        logger.info("ESPN %s: %d jogos processados.", temporada, len(parte))

    if not partes_finais:
        raise ValueError("Nenhuma temporada EPL processada via ESPN.")

    final = pd.concat(partes_finais, ignore_index=True).drop_duplicates(
        subset=["temporada", "mandante_nome", "visitante_nome"]
    )
    destino_csv.parent.mkdir(parents=True, exist_ok=True)
    final.to_csv(destino_csv, index=False, encoding="utf-8")
    logger.info("ESPN: %d jogos com sinais salvos em %s", len(final), destino_csv)
    return final
