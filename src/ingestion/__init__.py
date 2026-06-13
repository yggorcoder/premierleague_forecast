"""Camada de ingestão (ETL): extração, transformação e carga com UPSERT."""

from src.ingestion.hybrid import executar_pipeline_hibrido
from src.ingestion.pipeline import IngestionPipeline
from src.ingestion.repository import IngestionRepository
from src.ingestion.soccerdata_ingest import SoccerdataBrasilSource, executar_ingestao_soccerdata

__all__ = [
    "IngestionPipeline",
    "IngestionRepository",
    "SoccerdataBrasilSource",
    "executar_ingestao_soccerdata",
    "executar_pipeline_hibrido",
]
