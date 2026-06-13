"""Funções compartilhadas para sinais de escalação EPL."""

from __future__ import annotations

import re
from typing import Iterable

import pandas as pd

from src.ingestion.epl_fixtures_fetch import normalizar_time_epl


def parse_ano_inicio_temporada(valor: object) -> int | None:
    if valor is None:
        return None
    s = str(valor).strip()
    if re.fullmatch(r"\d{4}", s):
        ini = int(s[:2])
        return 2000 + ini if ini < 70 else 1900 + ini
    m = re.search(r"(19|20)\d{2}", s)
    if not m:
        return None
    return int(m.group(0))


def montar_base_times(schedule: pd.DataFrame) -> pd.DataFrame:
    home = pd.DataFrame(
        {
            "game_id": schedule["game_id"],
            "temporada": schedule["temporada"],
            "data_jogo": schedule["data_jogo"],
            "mandante_nome": schedule["home_team"],
            "visitante_nome": schedule["away_team"],
            "team_nome": schedule["home_team"],
            "mando": "casa",
        }
    )
    away = pd.DataFrame(
        {
            "game_id": schedule["game_id"],
            "temporada": schedule["temporada"],
            "data_jogo": schedule["data_jogo"],
            "mandante_nome": schedule["home_team"],
            "visitante_nome": schedule["away_team"],
            "team_nome": schedule["away_team"],
            "mando": "fora",
        }
    )
    return pd.concat([home, away], ignore_index=True)


def agregar_starters(
    lineup: pd.DataFrame,
    *,
    col_time: str = "team_nome",
    col_jogador: str = "player",
) -> pd.DataFrame:
    agg = (
        lineup.groupby(["temporada", "game_id", col_time], as_index=False)[col_jogador]
        .apply(lambda s: tuple(sorted({str(x) for x in s.dropna()})))
        .rename(columns={col_jogador: "starters"})
    )
    agg = agg.rename(columns={col_time: "team_nome"})
    return agg


def calcular_sinais_time(df_team_games: pd.DataFrame, janela: int = 10) -> pd.DataFrame:
    registros: list[dict[str, object]] = []
    historico: list[tuple[str, ...]] = []

    for row in df_team_games.itertuples(index=False):
        starters = set(row.starters or ())
        if len(historico) == 0 or len(starters) == 0:
            forca = pd.NA
            desfalques = pd.NA
        else:
            h = historico[-janela:]
            denom = float(len(h))
            contagens: dict[str, int] = {}
            for partida in h:
                for p in partida:
                    contagens[p] = contagens.get(p, 0) + 1

            top_chave = [p for p, _ in sorted(contagens.items(), key=lambda kv: kv[1], reverse=True)[:11]]
            regularidade = [(contagens.get(p, 0) / denom) for p in starters]
            forca = float(sum(regularidade) / len(regularidade)) if regularidade else pd.NA
            desfalques = int(sum(1 for p in top_chave if p not in starters))

        registros.append(
            {
                "temporada": row.temporada,
                "game_id": row.game_id,
                "team_nome": row.team_nome,
                "lineup_forca_time": forca,
                "lineup_desfalques_chave": desfalques,
            }
        )
        historico.append(tuple(sorted(starters)))

    return pd.DataFrame(registros)


def montar_csv_final(enriquecido: pd.DataFrame) -> pd.DataFrame:
    casa = enriquecido[enriquecido["mando"] == "casa"][
        [
            "temporada",
            "game_id",
            "data_jogo",
            "mandante_nome",
            "visitante_nome",
            "lineup_forca_time",
            "lineup_desfalques_chave",
        ]
    ].rename(
        columns={
            "lineup_forca_time": "forca_xi_casa",
            "lineup_desfalques_chave": "desfalques_chave_casa",
        }
    )
    fora = enriquecido[enriquecido["mando"] == "fora"][
        ["temporada", "game_id", "lineup_forca_time", "lineup_desfalques_chave"]
    ].rename(
        columns={
            "lineup_forca_time": "forca_xi_visitante",
            "lineup_desfalques_chave": "desfalques_chave_visitante",
        }
    )
    final = casa.merge(fora, on=["temporada", "game_id"], how="inner")
    final["mandante_nome"] = final["mandante_nome"].astype(str).map(normalizar_time_epl)
    final["visitante_nome"] = final["visitante_nome"].astype(str).map(normalizar_time_epl)
    return final[
        [
            "temporada",
            "data_jogo",
            "mandante_nome",
            "visitante_nome",
            "forca_xi_casa",
            "forca_xi_visitante",
            "desfalques_chave_casa",
            "desfalques_chave_visitante",
        ]
    ].drop_duplicates()


def construir_sinais_partida(
    schedule: pd.DataFrame,
    starters: pd.DataFrame,
    janela_historico: int,
) -> pd.DataFrame:
    base_times = montar_base_times(schedule)
    jogos_time = base_times.merge(
        starters,
        on=["temporada", "game_id", "team_nome"],
        how="left",
    )
    jogos_time["starters"] = jogos_time["starters"].apply(
        lambda x: x if isinstance(x, tuple) else tuple()
    )
    jogos_time["team_nome"] = jogos_time["team_nome"].astype(str).map(normalizar_time_epl)
    jogos_time["mandante_nome"] = jogos_time["mandante_nome"].astype(str).map(normalizar_time_epl)
    jogos_time["visitante_nome"] = jogos_time["visitante_nome"].astype(str).map(normalizar_time_epl)

    sinais_por_time = (
        jogos_time.sort_values(["team_nome", "data_jogo", "game_id"])
        .groupby("team_nome", group_keys=False)
        .apply(
            lambda g: calcular_sinais_time(
                g.assign(team_nome=g.name),
                janela=janela_historico,
            ),
            include_groups=False,
        )
        .reset_index(drop=True)
    )
    enriquecido = jogos_time.merge(
        sinais_por_time,
        on=["temporada", "game_id", "team_nome"],
        how="left",
    )
    return montar_csv_final(enriquecido)


def temporadas_para_str_soccerdata(temporadas: Iterable[int]) -> list[str]:
    return [str(int(x)) for x in sorted({int(t) for t in temporadas})]
