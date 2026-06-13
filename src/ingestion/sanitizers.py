"""
Funções de limpeza e normalização de dados brutos.

Centraliza o tratamento de valores nulos, tipos inconsistentes e
enums de status para evitar duplicação na camada de repositório.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Optional, TypeVar

import pandas as pd

from src.database.models import StatusPartida

T = TypeVar("T")


def coalesce_null(value: Any, default: T | None = None) -> T | None:
    """
    Converte representações comuns de 'ausência' em None.

    Trata: None, NaN (float/pandas), strings vazias e placeholders ('-', 'N/A').
    """
    if value is None:
        return default
    if isinstance(value, float) and pd.isna(value):
        return default
    if isinstance(value, str):
        stripped = value.strip()
        if stripped == "" or stripped.upper() in {"-", "N/A", "NA", "NULL", "NONE"}:
            return default
    try:
        if pd.isna(value):
            return default
    except (TypeError, ValueError):
        pass
    return value  # type: ignore[return-value]


def to_int_or_none(value: Any) -> Optional[int]:
    """Converte valor para inteiro ou None se inválido/ausente."""
    cleaned = coalesce_null(value)
    if cleaned is None:
        return None
    try:
        return int(float(cleaned))
    except (TypeError, ValueError):
        return None


def to_float_or_none(value: Any) -> Optional[float]:
    """Converte valor para float ou None se inválido/ausente."""
    cleaned = coalesce_null(value)
    if cleaned is None:
        return None
    try:
        return float(cleaned)
    except (TypeError, ValueError):
        return None


def to_date(value: Any) -> date:
    """
    Normaliza datas vindas de JSON/API (ISO-8601, timestamp ou datetime).

    Raises:
        ValueError: Se a data não puder ser interpretada.
    """
    cleaned = coalesce_null(value)
    if cleaned is None:
        raise ValueError("Data do jogo é obrigatória e não pode ser nula.")

    if isinstance(cleaned, date) and not isinstance(cleaned, datetime):
        return cleaned
    if isinstance(cleaned, datetime):
        return cleaned.date()

    parsed = pd.to_datetime(cleaned, errors="coerce")
    if pd.isna(parsed):
        raise ValueError(f"Formato de data inválido: {value!r}")
    return parsed.date()


def normalize_status(value: Any, default: StatusPartida = StatusPartida.AGENDADO) -> StatusPartida:
    """Mapeia strings diversas de status para o enum interno."""
    cleaned = coalesce_null(value)
    if cleaned is None:
        return default

    raw = str(cleaned).strip().lower()
    mapping = {
        "agendado": StatusPartida.AGENDADO,
        "scheduled": StatusPartida.AGENDADO,
        "not started": StatusPartida.AGENDADO,
        "ns": StatusPartida.AGENDADO,
        "encerrado": StatusPartida.ENCERRADO,
        "finished": StatusPartida.ENCERRADO,
        "ft": StatusPartida.ENCERRADO,
        "match finished": StatusPartida.ENCERRADO,
        "adiado": StatusPartida.ADIADO,
        "postponed": StatusPartida.ADIADO,
        "cancelado": StatusPartida.CANCELADO,
        "cancelled": StatusPartida.CANCELADO,
    }
    return mapping.get(raw, default)


def clamp_posse_bola(value: Optional[float]) -> Optional[float]:
    """Garante posse de bola entre 0 e 100 quando informada."""
    if value is None:
        return None
    return max(0.0, min(100.0, value))
