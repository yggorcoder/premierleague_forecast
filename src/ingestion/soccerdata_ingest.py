"""
Ingestão histórica via soccerdata / football-data.co.uk (sem cota API-Football).

O Brasileirão não está no MatchHistory per-season padrão do soccerdata (código B1
na pasta mmz4281 é a liga belga). Usamos o arquivo consolidado oficial:

  https://www.football-data.co.uk/new/BRA.csv

Esse CSV é a mesma família de dados do datasource MatchHistory do soccerdata e cobre
várias temporadas com placares (HG/AG). Estatísticas avançadas (escanteios, xG) não
estão neste arquivo — para isso use API-Football ou FBref (`--com-fbref`, lento).

IDs sintéticos estáveis (faixa 700M/800M) evitam colisão com IDs da API-Football.
A unicidade de negócio continua em (temporada, rodada, mandante, visitante).
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

import pandas as pd
import requests

from src.ingestion.sources.base import DataSource

logger = logging.getLogger(__name__)

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
_SOCCERDATA_DIR = _PROJECT_ROOT / "config" / "soccerdata"
_CACHE_DIR = _PROJECT_ROOT / "data" / "raw" / "soccerdata"
_BRA_CSV_URL = "https://www.football-data.co.uk/new/BRA.csv"

# Faixas de ID para dados históricos (fora dos IDs da API-Football)
_ID_TIME_BASE = 700_000_000
_ID_PARTIDA_BASE = 800_000_000

TEMPORADAS_HISTORICO_PADRAO = 10


def _configurar_ambiente_soccerdata() -> None:
    """Aponta o soccerdata para o league_dict customizado do projeto."""
    os.environ.setdefault("SOCCERDATA_DIR", str(_SOCCERDATA_DIR))


def _normalizar_nome_time(nome: str) -> str:
    """Aplica substituições do soccerdata (se configuradas) e limpa o nome."""
    _configurar_ambiente_soccerdata()
    try:
        from soccerdata._config import TEAMNAME_REPLACEMENTS

        nome = TEAMNAME_REPLACEMENTS.get(nome, nome)
    except ImportError:
        pass
    return re.sub(r"\s+", " ", nome.strip())


def gerar_id_time(nome: str) -> int:
    """ID determinístico a partir do nome canônico do clube."""
    canonico = _normalizar_nome_time(nome).lower()
    digest = int(hashlib.sha1(canonico.encode()).hexdigest()[:9], 16)
    return _ID_TIME_BASE + (digest % 99_999_999)


def gerar_id_partida(temporada: int, data_jogo: str, id_casa: int, id_fora: int) -> int:
    """ID determinístico por temporada + data + confronto."""
    chave = f"{temporada}|{data_jogo}|{id_casa}|{id_fora}"
    digest = int(hashlib.sha1(chave.encode()).hexdigest()[:9], 16)
    return _ID_PARTIDA_BASE + (digest % 99_999_999)


def calcular_temporadas_alvo(
    quantidade: int = TEMPORADAS_HISTORICO_PADRAO,
    ate_temporada: Optional[int] = None,
) -> list[int]:
    """
    Retorna as últimas N temporadas consideradas encerradas.

    No calendário brasileiro, a temporada `ano` costuma terminar no próprio ano;
    excluímos o ano civil corrente por estar em andamento.
    """
    limite = ate_temporada or (datetime.now().year - 1)
    inicio = limite - quantidade + 1
    return list(range(inicio, limite + 1))


def baixar_bra_csv(forcar: bool = False) -> Path:
    """
    Baixa o CSV consolidado do Brasileirão (football-data.co.uk).

    Usa cache local em data/raw/soccerdata/ para não repetir download.
    """
    _CACHE_DIR.mkdir(parents=True, exist_ok=True)
    destino = _CACHE_DIR / "BRA.csv"

    if destino.exists() and not forcar:
        logger.info("Usando cache local: %s", destino)
        return destino

    logger.info("Baixando histórico BRA de %s ...", _BRA_CSV_URL)
    resposta = requests.get(_BRA_CSV_URL, timeout=60)
    resposta.raise_for_status()
    destino.write_bytes(resposta.content)
    logger.info("Arquivo salvo em %s (%d bytes)", destino, destino.stat().st_size)
    return destino


def carregar_dataframe_bra(caminho: Optional[Path] = None) -> pd.DataFrame:
    """Carrega e normaliza o CSV BRA em DataFrame padronizado."""
    path = caminho or baixar_bra_csv()
    df = pd.read_csv(path, encoding="utf-8-sig")

    colunas_obrigatorias = {"Season", "Date", "Home", "Away", "HG", "AG"}
    if not colunas_obrigatorias.issubset(df.columns):
        raise ValueError(f"CSV BRA com colunas inesperadas: {list(df.columns)}")

    df = df.rename(
        columns={
            "Season": "temporada",
            "Date": "data_raw",
            "Home": "mandante",
            "Away": "visitante",
            "HG": "gols_casa",
            "AG": "gols_visitante",
        }
    )
    df["temporada"] = df["temporada"].astype(int)
    df["mandante"] = df["mandante"].astype(str).map(_normalizar_nome_time)
    df["visitante"] = df["visitante"].astype(str).map(_normalizar_nome_time)
    df["data_jogo"] = pd.to_datetime(df["data_raw"], dayfirst=True, errors="coerce")
    df = df.dropna(subset=["data_jogo", "mandante", "visitante"])

    df = df.sort_values(["temporada", "data_jogo", "mandante"]).reset_index(drop=True)
    df["rodada"] = df.groupby("temporada").cumcount() + 1

    return df


def dataframe_para_registros(
    df: pd.DataFrame,
    temporadas: Optional[list[int]] = None,
) -> dict[str, list[dict[str, Any]]]:
    """Converte DataFrame BRA para o formato bruto da camada de ingestão."""
    if temporadas:
        df = df[df["temporada"].isin(temporadas)].copy()

    times_por_id: dict[int, dict[str, Any]] = {}
    partidas: list[dict[str, Any]] = []
    estatisticas: list[dict[str, Any]] = []

    for row in df.itertuples(index=False):
        id_casa = gerar_id_time(row.mandante)
        id_fora = gerar_id_time(row.visitante)

        sigla_casa = "".join(p[0] for p in row.mandante.split() if p)[:3].upper() or "CASA"
        sigla_fora = "".join(p[0] for p in row.visitante.split() if p)[:3].upper() or "FOR"

        times_por_id[id_casa] = {
            "id": id_casa,
            "nome": row.mandante,
            "sigla": sigla_casa[:10],
            "estado": None,
        }
        times_por_id[id_fora] = {
            "id": id_fora,
            "nome": row.visitante,
            "sigla": sigla_fora[:10],
            "estado": None,
        }

        data_str = row.data_jogo.strftime("%Y-%m-%d")
        tem_placar = pd.notna(row.gols_casa) and pd.notna(row.gols_visitante)
        status = "encerrado" if tem_placar else "agendado"

        id_partida = gerar_id_partida(int(row.temporada), data_str, id_casa, id_fora)
        partidas.append(
            {
                "id_partida": id_partida,
                "competicao": "BRA",
                "temporada": int(row.temporada),
                "rodada": int(row.rodada),
                "id_time_casa": id_casa,
                "id_time_visitante": id_fora,
                "gols_casa": int(row.gols_casa) if pd.notna(row.gols_casa) else None,
                "gols_visitante": int(row.gols_visitante) if pd.notna(row.gols_visitante) else None,
                "status": status,
                "data_jogo": data_str,
            }
        )

        # BRA.csv não inclui escanteios, posse ou xG — placar já está em `partidas`.
        # Estatísticas detalhadas: RapidAPI SofaScore (rapidapi_sofascore).

    return {
        "times": list(times_por_id.values()),
        "partidas": partidas,
        "estatisticas": estatisticas,
    }


class SoccerdataBrasilSource(DataSource):
    """
    Fonte histórica Brasileirão via soccerdata + football-data.co.uk (BRA.csv).

    Compatível com `IngestionPipeline` e UPSERT do banco local.
    """

    def __init__(
        self,
        temporadas: Optional[list[int]] = None,
        forcar_download: bool = False,
    ) -> None:
        self.temporadas = temporadas or calcular_temporadas_alvo()
        self.forcar_download = forcar_download
        self._pacote: Optional[dict[str, list[dict[str, Any]]]] = None

    def _carregar(self) -> dict[str, list[dict[str, Any]]]:
        if self._pacote is None:
            caminho = baixar_bra_csv(forcar=self.forcar_download)
            df = carregar_dataframe_bra(caminho)
            self._pacote = dataframe_para_registros(df, temporadas=self.temporadas)
            logger.info(
                "Soccerdata BRA — temporadas %s: %d partidas, %d times.",
                self.temporadas,
                len(self._pacote["partidas"]),
                len(self._pacote["times"]),
            )
        return self._pacote

    def extrair_times(self) -> list[dict[str, Any]]:
        return self._carregar()["times"]

    def extrair_partidas(self, temporada: int | None = None) -> list[dict[str, Any]]:
        partidas = self._carregar()["partidas"]
        if temporada is None:
            return partidas
        return [p for p in partidas if int(p["temporada"]) == temporada]

    def extrair_estatisticas(self, temporada: int | None = None) -> list[dict[str, Any]]:
        stats = self._carregar()["estatisticas"]
        if temporada is None:
            return stats
        ids = {p["id_partida"] for p in self.extrair_partidas(temporada=temporada)}
        return [s for s in stats if s["id_partida"] in ids]


def enriquecer_com_fbref(
    df_bra: pd.DataFrame,
    temporadas: list[int],
) -> list[dict[str, Any]]:
    """
    Opcional: busca estatísticas detalhadas via FBref (Selenium, lento).

    Requer liga customizada em config/soccerdata/config/league_dict.json.
  """
    _configurar_ambiente_soccerdata()
    import soccerdata as sd

    logger.warning(
        "Modo FBref ativo: scraping pesado (%d temporadas). Pode levar vários minutos.",
        len(temporadas),
    )

    temporadas_str = [str(t) for t in temporadas]
    fbref = sd.FBref(leagues="BRA-Campeonato Brasileiro Serie A", seasons=temporadas_str)

    try:
        stats = fbref.read_team_match_stats(stat_type="schedule")
    except Exception as exc:
        logger.error("Falha ao ler FBref: %s", exc)
        raise

    # Mapeamento simplificado — estrutura do FBref varia; retorno bruto para evolução futura
    logger.info("FBref retornou %d linhas de match stats.", len(stats))
    return []


def executar_ingestao_soccerdata(
    temporadas: Optional[list[int]] = None,
    forcar_download: bool = False,
    temporada_filtro_pipeline: Optional[int] = None,
) -> dict[str, Any]:
    """Executa ETL histórico no banco via IngestionPipeline."""
    from src.ingestion.pipeline import IngestionPipeline

    temporadas_alvo = temporadas or calcular_temporadas_alvo()
    fonte = SoccerdataBrasilSource(temporadas=temporadas_alvo, forcar_download=forcar_download)
    pipeline = IngestionPipeline()
    resultado = pipeline.executar(fonte, temporada=temporada_filtro_pipeline)

    resultado.setdefault("metadados", {})
    if isinstance(resultado.get("metadados"), dict):
        resultado["metadados"]["temporadas_soccerdata"] = temporadas_alvo
        resultado["metadados"]["fonte_csv"] = str(_BRA_CSV_URL)

    return resultado


if __name__ == "__main__":
    import argparse

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )

    parser = argparse.ArgumentParser(
        description="Ingestão histórica Brasileirão via soccerdata / football-data.co.uk",
    )
    parser.add_argument(
        "--temporadas",
        type=int,
        default=TEMPORADAS_HISTORICO_PADRAO,
        help="Quantidade de temporadas encerradas (padrão: 10)",
    )
    parser.add_argument(
        "--ate-temporada",
        type=int,
        default=None,
        help="Última temporada inclusiva (padrão: ano anterior ao atual)",
    )
    parser.add_argument(
        "--forcar-download",
        action="store_true",
        help="Rebaixa BRA.csv ignorando cache",
    )
    parser.add_argument(
        "--temporada",
        type=int,
        default=None,
        help="Filtra carga do pipeline para uma temporada",
    )
    args = parser.parse_args()

    temps = calcular_temporadas_alvo(
        quantidade=args.temporadas,
        ate_temporada=args.ate_temporada,
    )
    logger.info("Temporadas alvo: %s", temps)

    resultado = executar_ingestao_soccerdata(
        temporadas=temps,
        forcar_download=args.forcar_download,
        temporada_filtro_pipeline=args.temporada,
    )
    print(json.dumps(resultado, indent=2, ensure_ascii=False, default=str))
