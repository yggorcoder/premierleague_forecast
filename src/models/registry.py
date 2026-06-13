"""
Persistência de artefatos de modelo (joblib).

Cada mercado é salvo como um arquivo contendo estimador, features e metadados.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Optional

import joblib
import pandas as pd

from src.models.constants import MercadoVolume


@dataclass
class ModelArtifact:
    """Pacote completo para treino, inferência e auditoria."""

    mercado: str
    algoritmo: str
    colunas_feature: list[str]
    modelo: Any
    medias_imputacao: dict[str, float]
    linhas_probabilidade: list[float]
    metricas_treino: dict[str, float] = field(default_factory=dict)
    fator_calibracao_lambda: float = 1.0
    versao: str = "1.1"

    def salvar(self, diretorio: Path) -> Path:
        diretorio.mkdir(parents=True, exist_ok=True)
        caminho_modelo = diretorio / f"{self.mercado}.joblib"
        caminho_meta = diretorio / f"{self.mercado}_meta.json"

        joblib.dump(self, caminho_modelo)
        meta = asdict(self)
        meta.pop("modelo")
        caminho_meta.write_text(
            json.dumps(meta, indent=2, ensure_ascii=False, default=float),
            encoding="utf-8",
        )
        return caminho_modelo

    @staticmethod
    def carregar(diretorio: Path, mercado: MercadoVolume | str) -> "ModelArtifact":
        mercado_str = mercado.value if isinstance(mercado, MercadoVolume) else mercado
        caminho = diretorio / f"{mercado_str}.joblib"
        if not caminho.exists():
            raise FileNotFoundError(f"Modelo não encontrado: {caminho}")
        return joblib.load(caminho)


def listar_modelos(diretorio: Path) -> list[str]:
    """Lista mercados com artefato joblib disponível."""
    if not diretorio.exists():
        return []
    return [p.stem for p in diretorio.glob("*.joblib")]
