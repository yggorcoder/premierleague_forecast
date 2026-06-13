"""
Ingestão de ligas europeias via CSV football-data.co.uk (formato E0, SP1, …).

Inclui placar + escanteios (HC/AC) e finalizações (HS/AS) quando presentes no arquivo.
Não depende de SofaScore nem FBref.

Download automático pode falhar (403/SSL); use CSV manual em data/raw/europe/.
"""

from __future__ import annotations

import hashlib
import logging
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

import pandas as pd
import requests

from src.ingestion.competicao import LigaConfig, resolver_liga
from src.ingestion.github_football_mirror import baixar_csv_github
from src.ingestion.sources.base import DataSource
from src.ingestion.soccerdata_ingest import _normalizar_nome_time

logger = logging.getLogger(__name__)

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
_CACHE_DIR = _PROJECT_ROOT / "data" / "raw" / "europe"
_FOOTBALL_DATA_BASE = "https://www.football-data.co.uk/mmz4281"


def _temporada_para_pasta(ano_inicio: int) -> str:
    """2023 → 2324 (temporada europeia que cruza anos)."""
    fim = (ano_inicio + 1) % 100
    return f"{ano_inicio % 100:02d}{fim:02d}"


def gerar_id_time(nome: str, liga: LigaConfig) -> int:
    canonico = f"{liga.codigo}|{_normalizar_nome_time(nome)}".lower()
    digest = int(hashlib.sha1(canonico.encode()).hexdigest()[:9], 16)
    return liga.id_time_base + (digest % 99_999_999)


def gerar_id_partida(
    liga: LigaConfig,
    temporada: int,
    data_jogo: str,
    id_casa: int,
    id_fora: int,
) -> int:
    chave = f"{liga.codigo}|{temporada}|{data_jogo}|{id_casa}|{id_fora}"
    digest = int(hashlib.sha1(chave.encode()).hexdigest()[:9], 16)
    return liga.id_partida_base + (digest % 99_999_999)


def url_csv_temporada(liga: LigaConfig, ano_inicio: int) -> str:
    pasta = _temporada_para_pasta(ano_inicio)
    return f"{_FOOTBALL_DATA_BASE}/{pasta}/{liga.football_data_code}.csv"


def baixar_csv(
    liga: LigaConfig,
    ano_inicio: int,
    forcar: bool = False,
    verify_ssl: Optional[bool] = None,
) -> Path:
    """Baixa uma temporada; salva em data/raw/europe/."""
    _CACHE_DIR.mkdir(parents=True, exist_ok=True)
    destino = _CACHE_DIR / f"{liga.football_data_code}_{ano_inicio}.csv"
    if destino.exists() and not forcar:
        return destino

    url = url_csv_temporada(liga, ano_inicio)
    if verify_ssl is None:
        verify_ssl = os.getenv("FOOTBALL_DATA_VERIFY_SSL", "true").lower() in ("1", "true", "yes")

    logger.info("Baixando %s ...", url)
    resposta = requests.get(url, timeout=90, verify=verify_ssl)
    if resposta.status_code == 403:
        raise ConnectionError(
            f"football-data.co.uk retornou 403 para {url}. "
            f"Baixe o CSV no navegador e salve como: {destino}"
        )
    resposta.raise_for_status()
    destino.write_bytes(resposta.content)
    return destino


def carregar_csv_football_data(caminho: Path) -> pd.DataFrame:
    """Normaliza colunas do formato football-data."""
    df = pd.read_csv(caminho, encoding="latin-1", on_bad_lines="skip")
    df.columns = [str(c).strip() for c in df.columns]

    rename = {
        "HomeTeam": "mandante",
        "AwayTeam": "visitante",
        "FTHG": "gols_casa",
        "FTAG": "gols_visitante",
        "HC": "escanteios_casa",
        "AC": "escanteios_visitante",
        "HS": "finalizacoes_casa",
        "AS": "finalizacoes_visitante",
        "HST": "finalizacoes_no_gol_casa",
        "AST": "finalizacoes_no_gol_visitante",
        "HF": "faltas_casa",
        "AF": "faltas_visitante",
        "HY": "cartoes_amarelos_casa",
        "AY": "cartoes_amarelos_visitante",
        "HR": "cartoes_vermelhos_casa",
        "AR": "cartoes_vermelhos_visitante",
    }
    if "Date" in df.columns:
        rename["Date"] = "data_raw"

    df = df.rename(columns={k: v for k, v in rename.items() if k in df.columns})
    obrigatorias = {"mandante", "visitante", "data_raw"}
    if not obrigatorias.issubset(df.columns):
        raise ValueError(f"CSV inválido em {caminho}: colunas {list(df.columns)}")

    df["mandante"] = df["mandante"].astype(str).map(_normalizar_nome_time)
    df["visitante"] = df["visitante"].astype(str).map(_normalizar_nome_time)
    # GitHub mirror usa ISO (2023-08-11); football-data.uk usa DD/MM/YYYY
    df["data_jogo"] = pd.to_datetime(df["data_raw"], errors="coerce")
    if df["data_jogo"].isna().sum() > len(df) * 0.2:
        df["data_jogo"] = pd.to_datetime(df["data_raw"], dayfirst=True, errors="coerce")
    df = df.dropna(subset=["data_jogo", "mandante", "visitante"])
    return df


def _inferir_temporada(df: pd.DataFrame, ano_inicio: Optional[int]) -> pd.DataFrame:
    if ano_inicio is not None:
        df = df.copy()
        df["temporada"] = int(ano_inicio)
        return df

    if "Season" in df.columns:
        df = df.rename(columns={"Season": "temporada"})
        df["temporada"] = df["temporada"].astype(int)
        return df

    df = df.copy()
    df["temporada"] = df["data_jogo"].dt.year
    julho = df["data_jogo"].dt.month >= 7
    df.loc[julho, "temporada"] = df.loc[julho, "data_jogo"].dt.year
    df.loc[~julho, "temporada"] = df.loc[~julho, "data_jogo"].dt.year - 1
    return df


def dataframe_para_registros(
    df: pd.DataFrame,
    liga: LigaConfig,
    ano_inicio: Optional[int] = None,
) -> dict[str, list[dict[str, Any]]]:
    df = _inferir_temporada(df, ano_inicio)
    df = df.sort_values(["temporada", "data_jogo", "mandante"]).reset_index(drop=True)
    df["rodada"] = df.groupby("temporada").cumcount() + 1

    times: dict[int, dict[str, Any]] = {}
    partidas: list[dict[str, Any]] = []
    estatisticas: list[dict[str, Any]] = []

    for row in df.itertuples(index=False):
        id_casa = gerar_id_time(row.mandante, liga)
        id_fora = gerar_id_time(row.visitante, liga)
        sigla = lambda n: ("".join(p[0] for p in n.split() if p)[:3].upper() or "T")[:10]

        times[id_casa] = {"id": id_casa, "nome": row.mandante, "sigla": sigla(row.mandante), "estado": None}
        times[id_fora] = {"id": id_fora, "nome": row.visitante, "sigla": sigla(row.visitante), "estado": None}

        data_str = row.data_jogo.strftime("%Y-%m-%d")
        tem_placar = pd.notna(getattr(row, "gols_casa", None)) and pd.notna(getattr(row, "gols_visitante", None))
        status = "encerrado" if tem_placar else "agendado"
        id_partida = gerar_id_partida(liga, int(row.temporada), data_str, id_casa, id_fora)

        partidas.append(
            {
                "id_partida": id_partida,
                "temporada": int(row.temporada),
                "rodada": int(row.rodada),
                "id_time_casa": id_casa,
                "id_time_visitante": id_fora,
                "gols_casa": int(row.gols_casa) if pd.notna(getattr(row, "gols_casa", None)) else None,
                "gols_visitante": int(row.gols_visitante) if pd.notna(getattr(row, "gols_visitante", None)) else None,
                "status": status,
                "data_jogo": data_str,
                "competicao": liga.codigo,
            }
        )

        if status != "encerrado":
            continue

        for id_time, esc, fin, fin_gol, faltas, ca, cv in (
            (
                id_casa,
                getattr(row, "escanteios_casa", None),
                getattr(row, "finalizacoes_casa", None),
                getattr(row, "finalizacoes_no_gol_casa", None),
                getattr(row, "faltas_casa", None),
                getattr(row, "cartoes_amarelos_casa", None),
                getattr(row, "cartoes_vermelhos_casa", None),
            ),
            (
                id_fora,
                getattr(row, "escanteios_visitante", None),
                getattr(row, "finalizacoes_visitante", None),
                getattr(row, "finalizacoes_no_gol_visitante", None),
                getattr(row, "faltas_visitante", None),
                getattr(row, "cartoes_amarelos_visitante", None),
                getattr(row, "cartoes_vermelhos_visitante", None),
            ),
        ):
            if pd.isna(esc) and pd.isna(fin) and pd.isna(fin_gol) and pd.isna(faltas) and pd.isna(ca) and pd.isna(cv):
                continue
            estatisticas.append(
                {
                    "id_partida": id_partida,
                    "id_time": id_time,
                    "escanteios": int(esc) if pd.notna(esc) else None,
                    "finalizacoes": int(fin) if pd.notna(fin) else None,
                    "finalizacoes_no_gol": int(fin_gol) if pd.notna(fin_gol) else None,
                    "faltas": int(faltas) if pd.notna(faltas) else None,
                    "cartoes_amarelos": int(ca) if pd.notna(ca) else None,
                    "cartoes_vermelhos": int(cv) if pd.notna(cv) else None,
                    "posse_bola": None,
                    "xg": None,
                }
            )

    return {"times": list(times.values()), "partidas": partidas, "estatisticas": estatisticas}


class FootballDataEuropeSource(DataSource):
    """Fonte europeia: um ou mais CSVs football-data por liga/temporada."""

    def __init__(
        self,
        liga: str,
        temporadas: list[int],
        arquivos_locais: Optional[list[Path]] = None,
        forcar_download: bool = False,
        fonte: Optional[str] = None,
    ) -> None:
        self.liga_cfg = resolver_liga(liga)
        self.temporadas = temporadas
        self.arquivos_locais = arquivos_locais or []
        self.forcar_download = forcar_download
        self.fonte = (fonte or os.getenv("FOOTBALL_DATA_SOURCE", "github")).strip().lower()
        self._pacote: dict[str, list[dict[str, Any]]] = {"times": [], "partidas": [], "estatisticas": []}
        self._carregar()

    def _carregar_temporada(self, ano: int) -> Optional[pd.DataFrame]:
        local = _CACHE_DIR / f"{self.liga_cfg.football_data_code}_{ano}.csv"
        if local.exists() and not self.forcar_download:
            return carregar_csv_football_data(local)

        if self.fonte == "github":
            try:
                path = baixar_csv_github(self.liga_cfg, ano, local, forcar=self.forcar_download)
                return carregar_csv_football_data(path)
            except Exception as exc:
                logger.warning("GitHub temp %s: %s", ano, exc)
                return None

        verify = os.getenv("FOOTBALL_DATA_VERIFY_SSL", "true").lower() in ("1", "true", "yes")
        try:
            path = baixar_csv(self.liga_cfg, ano, forcar=self.forcar_download, verify_ssl=verify)
            return carregar_csv_football_data(path)
        except Exception as exc:
            logger.warning("football-data.co.uk temp %s: %s — tentando GitHub...", ano, exc)
            try:
                path = baixar_csv_github(self.liga_cfg, ano, local, forcar=True)
                return carregar_csv_football_data(path)
            except Exception as exc2:
                logger.warning("GitHub temp %s: %s", ano, exc2)
                return None

    def _carregar(self) -> None:
        frames: list[pd.DataFrame] = []

        for path in self.arquivos_locais:
            if path.exists():
                logger.info("Lendo CSV local: %s", path)
                frames.append(carregar_csv_football_data(path))

        for ano in self.temporadas:
            df_ano = self._carregar_temporada(ano)
            if df_ano is not None and not df_ano.empty:
                frames.append(df_ano)

        if not frames:
            raise FileNotFoundError(
                f"Nenhum dado para {self.liga_cfg.nome}. "
                f"Use --fonte github (padrão) ou CSV em {_CACHE_DIR}."
            )

        df = pd.concat(frames, ignore_index=True)
        self._pacote = dataframe_para_registros(df, self.liga_cfg)

    def extrair_tudo(self, temporada: int | None = None) -> dict[str, list[dict[str, Any]]]:
        if temporada is None:
            return self._pacote
        filtrado = {
            k: [r for r in v if r.get("temporada") == temporada or "temporada" not in r]
            for k, v in self._pacote.items()
        }
        return filtrado

    def extrair_times(self) -> list[dict[str, Any]]:
        return self._pacote["times"]

    def extrair_partidas(self, temporada: int | None = None) -> list[dict[str, Any]]:
        partidas = self._pacote["partidas"]
        if temporada is None:
            return partidas
        return [p for p in partidas if p["temporada"] == temporada]

    def extrair_estatisticas(self, temporada: int | None = None) -> list[dict[str, Any]]:
        stats = self._pacote["estatisticas"]
        if temporada is None:
            return stats
        ids = {p["id_partida"] for p in self.extrair_partidas(temporada)}
        return [s for s in stats if s["id_partida"] in ids]


def calcular_temporadas_europa(
    quantidade: int = 8,
    ate_ano: Optional[int] = None,
) -> list[int]:
    """Últimas N temporadas europeias (ano de início, ex. 2023 = 23/24)."""
    limite = ate_ano or (datetime.now().year - 1)
    if datetime.now().month < 7:
        limite -= 1
    inicio = limite - quantidade + 1
    return list(range(inicio, limite + 1))


def executar_ingestao_europa(
    liga: str = "EPL",
    temporadas: Optional[list[int]] = None,
    arquivos: Optional[list[Path]] = None,
    forcar_download: bool = False,
    fonte: Optional[str] = None,
) -> dict[str, Any]:
    from src.ingestion.pipeline import IngestionPipeline

    temps = temporadas or calcular_temporadas_europa()
    fonte_ds = FootballDataEuropeSource(
        liga=liga,
        temporadas=temps,
        arquivos_locais=arquivos,
        forcar_download=forcar_download,
        fonte=fonte,
    )
    return IngestionPipeline().executar(fonte_ds)
