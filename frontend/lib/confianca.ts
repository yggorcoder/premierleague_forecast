/**
 * Níveis de confiança calibrados na temporada de teste 2023 (383 jogos EPL).
 * Ver scripts/analise_confianca.py e README.md.
 */

export type NivelConfianca = "alta" | "media" | "baixa" | "experimental";

export type InfoConfianca = {
  nivel: NivelConfianca;
  percentual: number;
  rotulo: string;
  dica: string;
};

const LIMIAR_GOLS_ALTA = 0.58;
const LIMIAR_GOLS_MEDIA = 0.55;
const LIMIAR_1X2_ALTA = 0.5;
const LIMIAR_1X2_MEDIA = 0.42;

export function confiancaDoPalpite(probOver: number, palpite: string): number {
  return palpite === "Over" ? probOver : 1 - probOver;
}

export function classificarGols(probOver: number, palpite: string): InfoConfianca {
  const pct = confiancaDoPalpite(probOver, palpite);
  if (pct >= LIMIAR_GOLS_ALTA) {
    return {
      nivel: "alta",
      percentual: pct,
      rotulo: "Alta confiança",
      dica: "Histórico 23/24: ~64% acerto nesta faixa (81 jogos). Cruze com a odd.",
    };
  }
  if (pct >= LIMIAR_GOLS_MEDIA) {
    return {
      nivel: "media",
      percentual: pct,
      rotulo: "Confiança média",
      dica: "Histórico: ~60% acerto. Aposte só se a odd tiver valor.",
    };
  }
  return {
    nivel: "baixa",
    percentual: pct,
    rotulo: "Confiança baixa",
    dica: "Palpite próximo de 50/50 — maior risco.",
  };
}

export function classificarEscanteios(probOver: number, palpite: string): InfoConfianca {
  const pct = confiancaDoPalpite(probOver, palpite);
  return {
    nivel: "experimental",
    percentual: pct,
    rotulo: "Experimental",
    dica: `Modelo ~50% acerto em O/U 10.5. Confiança ${(pct * 100).toFixed(0)}% — use com cautela.`,
  };
}

export function classificar1x2(
  probMandante: number,
  probEmpate: number,
  probVisitante: number,
  palpite: string,
): InfoConfianca {
  const mapa: Record<string, number> = {
    "1": probMandante,
    X: probEmpate,
    "2": probVisitante,
  };
  const pct = mapa[palpite] ?? Math.max(probMandante, probEmpate, probVisitante);

  if (pct >= LIMIAR_1X2_ALTA) {
    return {
      nivel: "media",
      percentual: pct,
      rotulo: "1X2 favorito",
      dica: "Maior probabilidade entre 1/X/2 — mercado ainda ~50% acerto global.",
    };
  }
  if (pct >= LIMIAR_1X2_MEDIA) {
    return {
      nivel: "baixa",
      percentual: pct,
      rotulo: "1X2 equilibrado",
      dica: "Três resultados próximos — alto risco.",
    };
  }
  return {
    nivel: "baixa",
    percentual: pct,
    rotulo: "1X2 incerto",
    dica: "Nenhum resultado se destaca claramente.",
  };
}

export const estilosNivel: Record<
  NivelConfianca,
  { badge: string; ring: string }
> = {
  alta: {
    badge: "bg-emerald-500/25 text-emerald-200 border-emerald-400/50",
    ring: "ring-emerald-500/30",
  },
  media: {
    badge: "bg-amber-500/20 text-amber-100 border-amber-400/40",
    ring: "ring-amber-500/20",
  },
  baixa: {
    badge: "bg-zinc-500/20 text-zinc-300 border-zinc-500/40",
    ring: "ring-zinc-500/20",
  },
  experimental: {
    badge: "bg-rose-500/15 text-rose-200 border-rose-400/40",
    ring: "ring-rose-500/25",
  },
};
