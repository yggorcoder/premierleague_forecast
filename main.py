"""
Pipeline principal — Premier League (EPL).

Comandos principais:
    python main.py init-db
    python main.py ingest-europa --liga EPL --fonte github --temporadas 2015,...,2025
    python main.py buscar-fixtures --temporada 2025
    python main.py gerar-lineups-epl --modo hibrido --temporadas 2015,...,2025
    python main.py features
    python main.py train
    python main.py exportar-rodada --temporada 2025
    python main.py avaliar-2026
    python main.py benchmark-ml
    python main.py info-treino
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path

import pandas as pd

_ROOT = Path(__file__).resolve().parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from src.database.connection import init_database
from src.evaluation.assertividade import executar_avaliacao_temporada_teste
from src.evaluation.benchmark import executar_benchmark
from src.export.rodada import exportar_rodada_demo, exportar_rodada_proxima
from src.features.pipeline import FeaturePipeline
from src.ingestion.epl_fixtures_fetch import executar_busca_fixtures, expirar_agendados_passados
from src.ingestion.epl_lineups_espn import gerar_sinais_lineup_espn
from src.ingestion.epl_lineups_fbref import gerar_sinais_lineup_fbref
from src.ingestion.epl_lineups_hybrid import gerar_sinais_lineup_hibrido
from src.ingestion.epl_lineups_proxy import gerar_sinais_lineup_proxy
from src.ingestion.fixtures_csv import executar_importacao_fixtures
from src.ingestion.football_data_europe import calcular_temporadas_europa, executar_ingestao_europa
from src.ingestion.hybrid import executar_pipeline_hibrido
from src.ingestion.pipeline import IngestionPipeline
from src.ingestion.rapidapi_sofascore import RapidApiConfigError, executar_ingestao_sofascore
from src.ingestion.soccerdata_ingest import executar_ingestao_soccerdata
from src.ingestion.sources.json_loader import JsonFileSource
from src.models.constants import (
    DIR_MODELOS_PADRAO,
    TEMPORADA_TESTE_PADRAO,
    AlgoritmoModelo,
)
from src.models.pipeline import ModelPipeline

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger("futebol.main")

_FEATURES_PADRAO = _ROOT / "data" / "cache" / "features_partida_time.csv"
_MODELOS_PADRAO = _ROOT / DIR_MODELOS_PADRAO


def comando_init_db(drop: bool = False) -> None:
    logger.info("Inicializando banco (drop=%s)...", drop)
    init_database(drop_existing=drop)
    logger.info("Schema OK.")


def comando_ingest(temporada: int | None, data_dir: Path) -> None:
    if not data_dir.exists():
        logger.error("Diretório não encontrado: %s", data_dir)
        sys.exit(1)
    fonte = JsonFileSource(data_dir)
    resultado = IngestionPipeline().executar(fonte, temporada=temporada)
    c = resultado["contadores"]
    logger.info("Carga: times=%d partidas=%d stats=%d", c["times"], c["partidas"], c["estatisticas"])


def comando_ingest_soccerdata(temporada: int | None, forcar: bool) -> None:
    resultado = executar_ingestao_soccerdata(
        temporada=temporada,
        forcar_download=forcar,
    )
    logger.info("Soccerdata: %s", resultado)


def comando_ingest_sofascore(forcar_api: bool) -> None:
    try:
        resultado = executar_ingestao_sofascore(forcar_api=forcar_api)
        logger.info("SofaScore: %s", resultado)
    except RapidApiConfigError as exc:
        logger.error("%s", exc)
        sys.exit(1)


def comando_ingest_hibrido(forcar_soccerdata: bool, forcar_sofa: bool) -> None:
    resultado = executar_pipeline_hibrido(
        forcar_download_soccerdata=forcar_soccerdata,
        forcar_api_sofa=forcar_sofa,
    )
    logger.info("Pipeline híbrido BRA: %s", resultado)


def comando_ingest_europa(
    liga: str,
    temporadas: str | None,
    arquivo: Path | None,
    forcar_download: bool,
    fonte: str | None,
) -> None:
    if temporadas:
        anos = sorted({int(x.strip()) for x in temporadas.split(",") if x.strip()})
    else:
        anos = calcular_temporadas_europa(quantidade=10)
    arquivos = [arquivo] if arquivo else None
    resultado = executar_ingestao_europa(
        liga=liga,
        temporadas=anos,
        arquivos=arquivos,
        forcar_download=forcar_download,
        fonte=fonte,
    )
    logger.info("Ingestão Europa (%s): %s", liga, resultado)


def comando_buscar_fixtures(temporada: int) -> None:
    try:
        resultado = executar_busca_fixtures(temporada=temporada)
        logger.info("Fixtures EPL %s: %s", temporada, resultado)
    except FileNotFoundError as exc:
        removidos = expirar_agendados_passados("EPL")
        logger.error("%s", exc)
        if removidos:
            logger.info(
                "Removidos %d jogos agendados obsoletos do banco. "
                "Rode exportar-rodada para atualizar o frontend.",
                removidos,
            )
        sys.exit(1)


def comando_importar_fixtures(arquivo: Path, liga: str, temporada: int | None) -> None:
    resultado = executar_importacao_fixtures(arquivo, liga=liga, temporada=temporada)
    logger.info("Importadas %d partidas agendadas.", resultado["contadores"]["partidas"])


def comando_gerar_lineups(
    temporadas: str | None,
    janela_historico: int,
    arquivo: Path | None,
    modo: str,
) -> None:
    if temporadas:
        anos = sorted({int(x.strip()) for x in temporadas.split(",") if x.strip()})
    else:
        t_teste = int(os.getenv("SOFASCORE_TEMPORADA_TESTE", "2023"))
        anos = list(range(2016, t_teste + 1))

    destino = arquivo or (_ROOT / "data" / "raw" / "europe" / "lineups_signals_epl.csv")

    if modo == "proxy":
        tabela = gerar_sinais_lineup_proxy(temporadas=anos, destino_csv=destino)
        fonte = "proxy (banco local)"
    elif modo == "fbref":
        tabela = gerar_sinais_lineup_fbref(
            temporadas=anos,
            destino_csv=destino,
            janela_historico=janela_historico,
        )
        fonte = "FBref"
    elif modo == "espn":
        tabela = gerar_sinais_lineup_espn(
            temporadas=anos,
            destino_csv=destino,
            janela_historico=janela_historico,
        )
        fonte = "ESPN"
    elif modo == "hibrido":
        tabela = gerar_sinais_lineup_hibrido(
            temporadas=anos,
            destino_csv=destino,
            janela_historico=janela_historico,
        )
        fonte = "ESPN+proxy"
    else:
        try:
            tabela = gerar_sinais_lineup_espn(
                temporadas=anos,
                destino_csv=destino,
                janela_historico=janela_historico,
            )
            fonte = "ESPN"
        except Exception as exc:
            logger.warning("ESPN indisponível (%s). Tentando FBref...", exc)
            try:
                tabela = gerar_sinais_lineup_fbref(
                    temporadas=anos,
                    destino_csv=destino,
                    janela_historico=janela_historico,
                )
                fonte = "FBref"
            except Exception as exc2:
                logger.warning("FBref indisponível (%s). Usando proxy.", exc2)
                tabela = gerar_sinais_lineup_proxy(temporadas=anos, destino_csv=destino)
                fonte = "proxy (fallback)"

    cov = tabela["forca_xi_casa"].notna().mean() if not tabela.empty else 0.0
    logger.info(
        "Lineups EPL (%s): %d jogos | cobertura forca_xi=%.1f%% → %s",
        fonte,
        len(tabela),
        cov * 100,
        destino,
    )


def comando_features(
    temporada: int | None,
    exportar: Path | None,
    no_export: bool,
) -> None:
    path = None if no_export else (exportar or _FEATURES_PADRAO)
    FeaturePipeline().executar(temporada=temporada, exportar_csv=path)


def comando_train(
    features_csv: Path | None,
    temporada_teste: int | None,
    algoritmo: str | None,
    algoritmo_escanteios: str | None,
) -> None:
    path = features_csv or _FEATURES_PADRAO
    if not path.exists():
        logger.error("Features não encontradas: %s. Rode `features` antes.", path)
        sys.exit(1)
    t_teste = temporada_teste or TEMPORADA_TESTE_PADRAO
    features = pd.read_csv(path, parse_dates=["data_jogo"])
    algo = AlgoritmoModelo(algoritmo) if algoritmo else None
    algo_esc = AlgoritmoModelo(algoritmo_escanteios) if algoritmo_escanteios else None
    ModelPipeline(diretorio_modelos=_MODELOS_PADRAO).treinar(
        features,
        algoritmo=algo,
        algoritmo_escanteios=algo_esc,
        temporada_teste=t_teste,
    )


def comando_predict(
    features_csv: Path | None,
    temporada_predicao: int | None,
    temporada_teste: int | None,
    saida: Path | None,
) -> None:
    path = features_csv or _FEATURES_PADRAO
    features = pd.read_csv(path, parse_dates=["data_jogo"])
    t_teste = temporada_teste or TEMPORADA_TESTE_PADRAO
    pred = ModelPipeline(diretorio_modelos=_MODELOS_PADRAO).prever(
        features,
        apenas_agendadas=temporada_predicao is not None,
        temporada_teste=t_teste,
        temporada_predicao=temporada_predicao,
    )
    dest = saida or (_ROOT / "data" / "cache" / "predicoes_partidas.csv")
    dest.parent.mkdir(parents=True, exist_ok=True)
    pred.to_csv(dest, index=False, encoding="utf-8")
    logger.info("Predições salvas: %s (%d jogos)", dest, len(pred))


def comando_exportar_rodada(
    temporada: int,
    features_csv: Path | None,
    demo: str | None,
) -> None:
    path = features_csv or _FEATURES_PADRAO
    features = pd.read_csv(path, parse_dates=["data_jogo"])
    saida = _ROOT / "data" / "cache" / "rodada"
    if demo:
        modo = demo if demo in ("ultima-rodada", "rodada-1") else "ultima-rodada"
        exportar_rodada_demo(
            features,
            temporada=temporada,
            diretorio_modelos=_MODELOS_PADRAO,
            saida_dir=saida,
            modo=modo,  # type: ignore[arg-type]
        )
    else:
        exportar_rodada_proxima(
            features,
            temporada=temporada,
            diretorio_modelos=_MODELOS_PADRAO,
            saida_dir=saida,
        )


def comando_info_treino(
    features_csv: Path | None,
    temporada_teste: int | None,
) -> None:
    from src.models.dataset import preparar_dataset_partidas, resumo_amostra_treino, separar_treino_predicao

    path = features_csv or _FEATURES_PADRAO
    t_teste = temporada_teste or TEMPORADA_TESTE_PADRAO
    features = pd.read_csv(path, parse_dates=["data_jogo"])
    df_part = preparar_dataset_partidas(features)
    df_treino, df_teste = separar_treino_predicao(df_part, temporada_teste=t_teste)
    resumo = resumo_amostra_treino(df_treino, t_teste)
    enc_teste = df_teste[df_teste["status"] == "encerrado"]
    print(f"Temporada de teste (hold-out): {t_teste}")
    print(f"Partidas treino (encerradas): {resumo['partidas_treino']}")
    print(f"Partidas teste (encerradas): {len(enc_teste)}")
    print(f"Temporadas no treino: {resumo.get('temporadas')}")
    if "lineup_forca_time" in features.columns:
        treino_ids = set(df_treino["id_partida"].unique())
        ft = features[features["id_partida"].isin(treino_ids)]
        cov = ft["lineup_forca_time"].notna().mean()
        print(f"Cobertura lineup_forca_time no treino: {cov * 100:.1f}%")


def comando_avaliar(
    features_csv: Path | None,
    temporada_teste: int | None,
) -> None:
    path = features_csv or _FEATURES_PADRAO
    t_teste = temporada_teste or TEMPORADA_TESTE_PADRAO
    resultado = executar_avaliacao_temporada_teste(
        path,
        temporada_teste=t_teste,
        diretorio_saida=_ROOT / "data" / "cache",
        diretorio_modelos=_MODELOS_PADRAO,
    )
    print(resultado["resumo"].to_string(index=False))


def comando_benchmark_ml(
    features_csv: Path | None,
    temporada_teste: int | None,
) -> None:
    path = features_csv or _FEATURES_PADRAO
    t_teste = temporada_teste or TEMPORADA_TESTE_PADRAO
    tabela = executar_benchmark(path, temporada_teste=t_teste)
    saida = _ROOT / "data" / "cache" / f"benchmark_{t_teste}.csv"
    tabela.to_csv(saida, index=False, encoding="utf-8")
    print(tabela.to_string(index=False))
    logger.info("Benchmark salvo em %s", saida)


def comando_pipeline_ml(
    features_csv: Path | None,
    temporada_teste: int | None,
    no_export: bool,
) -> None:
    comando_features(temporada=None, exportar=features_csv, no_export=no_export)
    comando_train(features_csv=features_csv, temporada_teste=temporada_teste, algoritmo=None, algoritmo_escanteios=None)
    comando_avaliar(features_csv=features_csv, temporada_teste=temporada_teste)


def construir_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Previsões EPL — pipeline de dados e ML")
    sub = parser.add_subparsers(dest="comando", required=True)

    p = sub.add_parser("init-db")
    p.add_argument("--drop", action="store_true")

    p = sub.add_parser("ingest")
    p.add_argument("--temporada", type=int, default=None)
    p.add_argument("--data-dir", type=Path, default=_ROOT / "data" / "raw")

    p = sub.add_parser("ingest-soccerdata")
    p.add_argument("--temporada", type=int, default=None)
    p.add_argument("--forcar-download", action="store_true")

    p = sub.add_parser("ingest-sofascore")
    p.add_argument("--forcar-api", action="store_true")

    p = sub.add_parser("ingest-hibrido")
    p.add_argument("--forcar-soccerdata", action="store_true")
    p.add_argument("--forcar-sofa", action="store_true")

    p = sub.add_parser("ingest-europa")
    p.add_argument("--liga", default="EPL")
    p.add_argument("--temporadas", type=str, default=None)
    p.add_argument("--arquivo", type=Path, default=None)
    p.add_argument("--forcar-download", action="store_true")
    p.add_argument("--fonte", choices=["github", "site"], default=None)

    p = sub.add_parser("buscar-fixtures")
    p.add_argument("--temporada", type=int, required=True)

    p = sub.add_parser("importar-fixtures")
    p.add_argument("arquivo", type=Path)
    p.add_argument("--liga", default="EPL")
    p.add_argument("--temporada", type=int, default=None)

    p = sub.add_parser("gerar-lineups-epl")
    p.add_argument("--temporadas", type=str, default=None)
    p.add_argument("--janela-historico", type=int, default=10)
    p.add_argument("--arquivo", type=Path, default=None)
    p.add_argument(
        "--modo",
        choices=["auto", "espn", "fbref", "proxy", "hibrido"],
        default="auto",
    )

    p = sub.add_parser("features")
    p.add_argument("--temporada", type=int, default=None)
    p.add_argument("--exportar", type=Path, default=_FEATURES_PADRAO)
    p.add_argument("--no-export", action="store_true")

    p = sub.add_parser("train")
    p.add_argument("--features", type=Path, default=None)
    p.add_argument("--temporada-teste", type=int, default=None)
    p.add_argument("--algoritmo", choices=["poisson", "xgboost", "negative_binomial"], default=None)
    p.add_argument("--algoritmo-escanteios", choices=["poisson", "xgboost", "negative_binomial"], default=None)

    p = sub.add_parser("predict")
    p.add_argument("--features", type=Path, default=None)
    p.add_argument("--temporada-predicao", type=int, default=None)
    p.add_argument("--temporada-teste", type=int, default=None)
    p.add_argument("--saida", type=Path, default=None)

    p = sub.add_parser("exportar-rodada")
    p.add_argument("--temporada", type=int, required=True)
    p.add_argument("--features", type=Path, default=None)
    p.add_argument(
        "--demo",
        choices=["ultima-rodada", "rodada-1"],
        default=None,
        help="Modo demonstração (sem jogos futuros no feed): ultima-rodada ou rodada-1 simulada",
    )

    p = sub.add_parser("info-treino")
    p.add_argument("--features", type=Path, default=None)
    p.add_argument("--temporada-teste", type=int, default=None)

    p = sub.add_parser("avaliar-2026")
    p.add_argument("--features", type=Path, default=None)
    p.add_argument("--temporada-teste", type=int, default=None)

    p = sub.add_parser("benchmark-ml")
    p.add_argument("--features", type=Path, default=None)
    p.add_argument("--temporada-teste", type=int, default=None)

    p = sub.add_parser("pipeline-ml")
    p.add_argument("--features", type=Path, default=None)
    p.add_argument("--temporada-teste", type=int, default=None)
    p.add_argument("--no-export", action="store_true")

    return parser


def main() -> None:
    args = construir_parser().parse_args()

    if args.comando == "init-db":
        comando_init_db(drop=args.drop)
    elif args.comando == "ingest":
        comando_ingest(temporada=args.temporada, data_dir=args.data_dir)
    elif args.comando == "ingest-soccerdata":
        comando_ingest_soccerdata(temporada=args.temporada, forcar=args.forcar_download)
    elif args.comando == "ingest-sofascore":
        comando_ingest_sofascore(forcar_api=args.forcar_api)
    elif args.comando == "ingest-hibrido":
        comando_ingest_hibrido(forcar_soccerdata=args.forcar_soccerdata, forcar_sofa=args.forcar_sofa)
    elif args.comando == "ingest-europa":
        comando_ingest_europa(
            liga=args.liga,
            temporadas=args.temporadas,
            arquivo=args.arquivo,
            forcar_download=args.forcar_download,
            fonte=args.fonte,
        )
    elif args.comando == "buscar-fixtures":
        comando_buscar_fixtures(temporada=args.temporada)
    elif args.comando == "importar-fixtures":
        comando_importar_fixtures(args.arquivo, liga=args.liga, temporada=args.temporada)
    elif args.comando == "gerar-lineups-epl":
        comando_gerar_lineups(
            temporadas=args.temporadas,
            janela_historico=args.janela_historico,
            arquivo=args.arquivo,
            modo=args.modo,
        )
    elif args.comando == "features":
        comando_features(temporada=args.temporada, exportar=args.exportar, no_export=args.no_export)
    elif args.comando == "train":
        comando_train(
            features_csv=args.features,
            temporada_teste=args.temporada_teste,
            algoritmo=args.algoritmo,
            algoritmo_escanteios=args.algoritmo_escanteios,
        )
    elif args.comando == "predict":
        comando_predict(
            features_csv=args.features,
            temporada_predicao=args.temporada_predicao,
            temporada_teste=args.temporada_teste,
            saida=args.saida,
        )
    elif args.comando == "exportar-rodada":
        comando_exportar_rodada(
            temporada=args.temporada,
            features_csv=args.features,
            demo=args.demo,
        )
    elif args.comando == "info-treino":
        comando_info_treino(features_csv=args.features, temporada_teste=args.temporada_teste)
    elif args.comando == "avaliar-2026":
        comando_avaliar(features_csv=args.features, temporada_teste=args.temporada_teste)
    elif args.comando == "benchmark-ml":
        comando_benchmark_ml(features_csv=args.features, temporada_teste=args.temporada_teste)
    elif args.comando == "pipeline-ml":
        comando_pipeline_ml(
            features_csv=args.features,
            temporada_teste=args.temporada_teste,
            no_export=args.no_export,
        )


if __name__ == "__main__":
    main()
