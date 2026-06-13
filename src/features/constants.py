"""
Parâmetros globais da engenharia de features.

Centralizados para facilitar tuning em notebooks e experimentos de ML.
"""

# Janela da forma recente (últimos N jogos encerrados)
JANELA_FORMA_RECENTE: int = 5

# Pesos lineares crescentes: jogo mais antigo → peso 1, mais recente → peso N
# Ex.: [1, 2, 3, 4, 5] para N=5
def pesos_forma_recente(janela: int = JANELA_FORMA_RECENTE) -> list[int]:
    return list(range(1, janela + 1))


# Métricas calculadas na forma recente e no recorte por mando
METRICAS_VOLUME: tuple[str, ...] = ("gols_marcados", "escanteios")

# Status considerados para histórico (apenas jogos com resultado consolidado)
STATUS_HISTORICO = ("encerrado",)
