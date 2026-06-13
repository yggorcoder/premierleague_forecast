"""Fontes de dados externas (APIs, arquivos em cache)."""

from src.ingestion.sources.base import DataSource
from src.ingestion.sources.json_loader import JsonFileSource

__all__ = ["DataSource", "JsonFileSource"]
