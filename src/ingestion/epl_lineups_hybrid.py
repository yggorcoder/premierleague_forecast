"""Combina lineups ESPN (real) com proxy (offline) para máxima cobertura."""

from __future__ import annotations

from pathlib import Path
from typing import Iterable

import pandas as pd

from src.ingestion.epl_lineups_espn import gerar_sinais_lineup_espn
from src.ingestion.epl_lineups_proxy import gerar_sinais_lineup_proxy

_COLUNAS = [
    "temporada",
    "data_jogo",
    "mandante_nome",
    "visitante_nome",
    "forca_xi_casa",
    "forca_xi_visitante",
    "desfalques_chave_casa",
    "desfalques_chave_visitante",
]
_SINAIS = [
    "forca_xi_casa",
    "forca_xi_visitante",
    "desfalques_chave_casa",
    "desfalques_chave_visitante",
]


def _combinar_espn_proxy(espn: pd.DataFrame, proxy: pd.DataFrame) -> pd.DataFrame:
    chave = ["temporada", "mandante_nome", "visitante_nome"]
    espn_sel = espn[chave + ["data_jogo"] + _SINAIS].rename(
        columns={col: f"{col}_espn" for col in ["data_jogo", *_SINAIS]}
    )
    proxy_sel = proxy[chave + ["data_jogo"] + _SINAIS].rename(
        columns={col: f"{col}_proxy" for col in ["data_jogo", *_SINAIS]}
    )
    base = proxy_sel.merge(espn_sel, on=chave, how="outer")
    out = base[chave].copy()
    out["data_jogo"] = base["data_jogo_espn"].combine_first(base["data_jogo_proxy"])
    for col in _SINAIS:
        out[col] = base[f"{col}_espn"].combine_first(base[f"{col}_proxy"])
    return out[_COLUNAS].drop_duplicates(subset=chave)


def gerar_sinais_lineup_hibrido(
    temporadas: Iterable[int],
    destino_csv: Path,
    espn_csv: Path | None = None,
    janela_historico: int = 10,
) -> pd.DataFrame:
    seasons = sorted({int(x) for x in temporadas})
    proxy = gerar_sinais_lineup_proxy(temporadas=seasons, destino_csv=None)

    caminho_espn = espn_csv or destino_csv.parent / "lineups_signals_epl_espn.csv"
    if caminho_espn.exists():
        espn = pd.read_csv(caminho_espn)
        espn = espn[espn["temporada"].isin(seasons)]
    else:
        espn = gerar_sinais_lineup_espn(
            temporadas=seasons,
            destino_csv=caminho_espn,
            janela_historico=janela_historico,
        )

    final = _combinar_espn_proxy(espn, proxy)
    destino_csv.parent.mkdir(parents=True, exist_ok=True)
    final.to_csv(destino_csv, index=False, encoding="utf-8")
    return final
