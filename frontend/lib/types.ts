export type PartidaPrevisao = {
  rodada: number;
  data_jogo: string;
  mandante: string;
  visitante: string;
  lambda_gols_total: number;
  prev_over25: string;
  over_2_5: number;
  prob_mandante: number;
  prob_empate: number;
  prob_visitante: number;
  lambda_escanteios_total: number;
  prev_over105_esc: string;
  over_10_5: number;
  lambda_cartoes_total?: number;
  prev_over45_cartoes?: string;
  cartoes_over_4_5?: number;
  lambda_finalizacoes_no_gol_total?: number;
  prev_over85_fng?: string;
  fng_over_8_5?: number;
};

export type RodadaResponse = {
  temporada: number;
  competicao: string;
  atualizadoEm: string | null;
  demo?: boolean;
  modo?: string | null;
  descricao?: string | null;
  partidas: PartidaPrevisao[];
};
