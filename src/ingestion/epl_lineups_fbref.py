"""
Geração de sinais de escalação da EPL via FBref (soccerdata).

Saída no formato consumido por `src.features.loader._adicionar_sinais_lineup`.
"""

from __future__ import annotations

from pathlib import Path
from typing import Iterable

import pandas as pd
import soccerdata as sd

from src.ingestion.epl_fixtures_fetch import normalizar_time_epl
from src.ingestion.epl_lineups_common import (
    agregar_starters,
    construir_sinais_partida,
    parse_ano_inicio_temporada,
    temporadas_para_str_soccerdata,
)


def gerar_sinais_lineup_fbref(
    temporadas: Iterable[int],
    destino_csv: Path,
    janela_historico: int = 10,
) -> pd.DataFrame:
    seasons = sorted({int(x) for x in temporadas})
    if not seasons:
        raise ValueError("Informe ao menos uma temporada.")

    fbref = sd.FBref(leagues="ENG-Premier League", seasons=temporadas_para_str_soccerdata(seasons))

    schedule = fbref.read_schedule().reset_index()
    schedule = schedule.rename(columns={"date": "data_jogo"})
    schedule["temporada"] = schedule["season"].map(parse_ano_inicio_temporada)
    schedule["data_jogo"] = pd.to_datetime(schedule["data_jogo"], errors="coerce").dt.normalize()
    schedule["home_team"] = schedule["home_team"].astype(str).map(normalizar_time_epl)
    schedule["away_team"] = schedule["away_team"].astype(str).map(normalizar_time_epl)
    schedule = schedule[
        schedule["temporada"].isin(seasons)
        & schedule["game_id"].notna()
        & schedule["home_team"].notna()
        & schedule["away_team"].notna()
        & schedule["data_jogo"].notna()
    ].copy()
    schedule["game_id"] = schedule["game_id"].astype(str)

    lineup = fbref.read_lineup().reset_index()
    lineup["temporada"] = lineup["season"].map(parse_ano_inicio_temporada)
    lineup = lineup[lineup["temporada"].isin(seasons)].copy()
    lineup = lineup[lineup["is_starter"] == True].copy()  # noqa: E712
    lineup = lineup.rename(columns={"game": "game_id", "team": "team_nome"})
    lineup["game_id"] = lineup["game_id"].astype(str)
    lineup["team_nome"] = lineup["team_nome"].astype(str).map(normalizar_time_epl)

    starters = agregar_starters(lineup)
    final = construir_sinais_partida(schedule, starters, janela_historico=janela_historico)

    destino_csv.parent.mkdir(parents=True, exist_ok=True)
    final.to_csv(destino_csv, index=False, encoding="utf-8")
    return final
