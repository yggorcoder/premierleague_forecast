"""
Fonte de dados baseada em arquivos JSON em cache (data/raw).

Útil para desenvolvimento offline e testes antes da integração com APIs pagas.
Estrutura esperada do JSON consolidado:

{
  "times": [...],
  "partidas": [...],
  "estatisticas": [...]
}

Arquivos separados por entidade também são suportados via sufixo no nome.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd

from src.ingestion.sources.base import DataSource
from src.ingestion.transformers import dataframe_para_registros


class JsonFileSource(DataSource):
    """Carrega dados brutos de JSON ou CSV cacheados localmente."""

    def __init__(self, base_path: Path | str) -> None:
        self.base_path = Path(base_path)
        if not self.base_path.exists():
            raise FileNotFoundError(f"Caminho de dados não encontrado: {self.base_path}")

    def _carregar_arquivo(self, nome: str) -> list[dict[str, Any]]:
        """
        Tenta carregar `nome.json` ou `nome.csv` dentro de base_path.

        Retorna lista vazia se o arquivo não existir (permite ingestão parcial).
        """
        json_path = self.base_path / f"{nome}.json"
        csv_path = self.base_path / f"{nome}.csv"

        if json_path.exists():
            with json_path.open(encoding="utf-8") as handle:
                conteudo = json.load(handle)
            if isinstance(conteudo, list):
                return conteudo
            if isinstance(conteudo, dict) and nome in conteudo:
                return conteudo[nome]
            raise ValueError(f"Formato JSON inesperado em {json_path}")

        if csv_path.exists():
            df = pd.read_csv(csv_path)
            return dataframe_para_registros(df)

        return []

    def _carregar_pacote_consolidado(self) -> dict[str, list[dict[str, Any]]]:
        """Carrega um único arquivo `pacote.json` se disponível."""
        pacote_path = self.base_path / "pacote.json"
        if not pacote_path.exists():
            return {"times": [], "partidas": [], "estatisticas": []}

        with pacote_path.open(encoding="utf-8") as handle:
            dados = json.load(handle)

        return {
            "times": dados.get("times", []),
            "partidas": dados.get("partidas", []),
            "estatisticas": dados.get("estatisticas", []),
        }

    def extrair_times(self) -> list[dict[str, Any]]:
        pacote = self._carregar_pacote_consolidado()
        if pacote["times"]:
            return pacote["times"]
        return self._carregar_arquivo("times")

    def extrair_partidas(self, temporada: int | None = None) -> list[dict[str, Any]]:
        pacote = self._carregar_pacote_consolidado()
        registros = pacote["partidas"] or self._carregar_arquivo("partidas")
        if temporada is None:
            return registros
        return [
            r
            for r in registros
            if int(r.get("temporada", r.get("season", 0))) == temporada
        ]

    def extrair_estatisticas(self, temporada: int | None = None) -> list[dict[str, Any]]:
        pacote = self._carregar_pacote_consolidado()
        registros = pacote["estatisticas"] or self._carregar_arquivo("estatisticas")
        # Filtro por temporada exige join lógico com partidas; delegado ao pipeline se necessário
        return registros
