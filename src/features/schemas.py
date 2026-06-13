"""

Contratos de saída da camada de features.



Colunas padronizadas para consumo pelos modelos em `src/models/`.

"""



from __future__ import annotations



from dataclasses import dataclass

from typing import Optional



from src.features.metricas import listar_colunas_features_modelo



# Colunas de identificação e contexto

COL_ID_PARTIDA = "id_partida"

COL_ID_TIME = "id_time"

COL_TEMPORADA = "temporada"

COL_RODADA = "rodada"

COL_DATA_JOGO = "data_jogo"

COL_MANDO = "mando"



# Forma recente (legado — preferir src.features.metricas)

COL_FORMA_GOLS = "forma_gols_mmp5"

COL_FORMA_ESCANTEIOS = "forma_escanteios_mmp5"

COL_JOGOS_FORMA = "forma_jogos_considerados"



# Mando de campo (legado)

COL_MEDIA_GOLS_MANDANTE = "media_gols_mandante_temp"

COL_MEDIA_GOLS_VISITANTE = "media_gols_visitante_temp"

COL_MEDIA_ESC_MANDANTE = "media_escanteios_mandante_temp"

COL_MEDIA_ESC_VISITANTE = "media_escanteios_visitante_temp"

COL_JOGOS_MANDANTE = "jogos_mandante_temp"

COL_JOGOS_VISITANTE = "jogos_visitante_temp"



COLUNAS_FEATURES: tuple[str, ...] = listar_colunas_features_modelo()





@dataclass(frozen=True, slots=True)

class FeaturePartidaTimeDTO:

    """Features de um time imediatamente antes de uma partida específica."""



    id_partida: int

    id_time: int

    temporada: int

    rodada: int

    data_jogo: str

    mando: str

    forma_gols_mmp5: Optional[float]

    forma_escanteios_mmp5: Optional[float]

    forma_jogos_considerados: int

    media_gols_mandante_temp: Optional[float]

    media_gols_visitante_temp: Optional[float]

    media_escanteios_mandante_temp: Optional[float]

    media_escanteios_visitante_temp: Optional[float]

    jogos_mandante_temp: int

    jogos_visitante_temp: int

