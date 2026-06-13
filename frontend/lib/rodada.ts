import fs from "fs/promises";
import path from "path";

import type { PartidaPrevisao, RodadaResponse } from "./types";

const PROJECT_ROOT = path.join(process.cwd(), "..");

export function temporadaPadrao(): number {
  const raw = process.env.EPL_TEMPORADA_ATIVA ?? process.env.NEXT_PUBLIC_TEMPORADA ?? "2025";
  return parseInt(raw, 10) || 2025;
}

export function caminhoRodadaJson(temporada: number): string {
  const custom = process.env.RODADA_JSON_PATH;
  if (custom) return custom;
  return path.join(PROJECT_ROOT, "data", "cache", "rodada", `rodada_${temporada}.json`);
}

export async function carregarRodada(temporada?: number): Promise<RodadaResponse> {
  const temp = temporada ?? temporadaPadrao();
  const arquivo = caminhoRodadaJson(temp);

  let partidas: PartidaPrevisao[] = [];
  let atualizadoEm: string | null = null;
  let demo = false;
  let modo: string | null = null;
  let descricao: string | null = null;

  try {
    const raw = await fs.readFile(arquivo, "utf-8");
    const parsed = JSON.parse(raw) as RodadaResponse | PartidaPrevisao[];
    if (Array.isArray(parsed)) {
      partidas = parsed;
    } else {
      partidas = parsed.partidas ?? [];
      demo = Boolean(parsed.demo);
      modo = parsed.modo ?? null;
      descricao = parsed.descricao ?? null;
    }
    const stat = await fs.stat(arquivo);
    atualizadoEm = stat.mtime.toISOString();
  } catch {
    partidas = [];
  }

  partidas.sort((a, b) => {
    const d = a.data_jogo.localeCompare(b.data_jogo);
    if (d !== 0) return d;
    return a.mandante.localeCompare(b.mandante);
  });

  if (!demo) {
    const hoje = new Date().toISOString().slice(0, 10);
    partidas = partidas.filter((p) => p.data_jogo >= hoje);
  }

  return {
    temporada: temp,
    competicao: process.env.NEXT_PUBLIC_COMPETICAO ?? "EPL",
    atualizadoEm,
    demo,
    modo,
    descricao,
    partidas,
  };
}

export function pick1x2(p: PartidaPrevisao): { label: string; prob: number } {
  const opts = [
    { label: "1", prob: p.prob_mandante },
    { label: "X", prob: p.prob_empate },
    { label: "2", prob: p.prob_visitante },
  ];
  return opts.reduce((best, cur) => (cur.prob > best.prob ? cur : best));
}
