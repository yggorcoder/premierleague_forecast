import type { PartidaPrevisao } from "@/lib/types";
import { pick1x2 } from "@/lib/rodada";
import {
  classificar1x2,
  classificarEscanteios,
  classificarGols,
  estilosNivel,
} from "@/lib/confianca";
import { ConfiancaBadge } from "@/components/ConfiancaBadge";

function Badge({
  label,
  variant,
}: {
  label: string;
  variant: "over" | "under" | "neutral";
}) {
  const styles = {
    over: "bg-emerald-500/20 text-emerald-300 border-emerald-500/40",
    under: "bg-amber-500/15 text-amber-200 border-amber-500/35",
    neutral: "bg-white/10 text-zinc-300 border-white/15",
  };
  return (
    <span
      className={`inline-flex rounded-full border px-2.5 py-0.5 text-xs font-semibold tracking-wide ${styles[variant]}`}
    >
      {label}
    </span>
  );
}

function ProbBar({ value, label }: { value: number; label: string }) {
  const pct = Math.round(value * 100);
  return (
    <div className="flex items-center gap-2 text-xs text-zinc-400">
      <span className="w-4 font-mono font-bold text-zinc-200">{label}</span>
      <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-white/10">
        <div
          className="h-full rounded-full bg-accent/80"
          style={{ width: `${pct}%` }}
        />
      </div>
      <span className="w-8 text-right tabular-nums">{pct}%</span>
    </div>
  );
}

function formatarData(iso: string): string {
  const [y, m, d] = iso.split("-");
  return `${d}/${m}/${y}`;
}

export function MatchCard({ partida }: { partida: PartidaPrevisao }) {
  const v1x2 = pick1x2(partida);
  const overGols = partida.prev_over25 === "Over";
  const overEsc = partida.prev_over105_esc === "Over";
  const overCartoes = partida.prev_over45_cartoes === "Over";
  const overFng = partida.prev_over85_fng === "Over";
  const confGols = classificarGols(partida.over_2_5, partida.prev_over25);
  const confEsc = classificarEscanteios(partida.over_10_5, partida.prev_over105_esc);
  const conf1x2 = classificar1x2(
    partida.prob_mandante,
    partida.prob_empate,
    partida.prob_visitante,
    v1x2.label,
  );
  const ringGols = estilosNivel[confGols.nivel].ring;

  return (
    <article
      className={`rounded-2xl border border-white/10 bg-pitch-900/80 p-5 shadow-lg shadow-black/20 backdrop-blur-sm ring-1 transition hover:border-accent/30 ${ringGols}`}
    >
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <time className="text-sm text-zinc-500">{formatarData(partida.data_jogo)}</time>
        <div className="flex items-center gap-2">
          <ConfiancaBadge info={confGols} />
          <span className="text-xs uppercase tracking-widest text-zinc-500">
            R{partida.rodada}
          </span>
        </div>
      </div>

      <div className="mb-5 flex items-center justify-between gap-4">
        <div className="min-w-0 flex-1 text-right">
          <p className="truncate text-lg font-semibold text-white">{partida.mandante}</p>
        </div>
        <span className="shrink-0 text-sm font-medium text-zinc-500">vs</span>
        <div className="min-w-0 flex-1 text-left">
          <p className="truncate text-lg font-semibold text-white">{partida.visitante}</p>
        </div>
      </div>

      <div className="mb-4 grid gap-3 sm:grid-cols-2">
        <div className="rounded-xl bg-pitch-950/60 p-3">
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
            <p className="text-xs font-medium uppercase tracking-wider text-zinc-500">
              Gols (λ {partida.lambda_gols_total.toFixed(2)})
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Badge
              label={`O/U 2,5 · ${partida.prev_over25}`}
              variant={overGols ? "over" : "under"}
            />
          </div>
          <p className="mt-2 text-xs text-zinc-500" title={confGols.dica}>
            {confGols.dica}
          </p>
        </div>
        <div className="rounded-xl bg-pitch-950/60 p-3">
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
            <p className="text-xs font-medium uppercase tracking-wider text-zinc-500">
              Escanteios (λ {partida.lambda_escanteios_total.toFixed(1)})
            </p>
            <ConfiancaBadge info={confEsc} />
          </div>
          <Badge
            label={`O/U 10,5 · ${partida.prev_over105_esc}`}
            variant={overEsc ? "over" : "under"}
          />
          <p className="mt-2 text-xs text-rose-300/90" title={confEsc.dica}>
            {confEsc.dica}
          </p>
        </div>
      </div>

      {(partida.lambda_cartoes_total !== undefined || partida.lambda_finalizacoes_no_gol_total !== undefined) && (
        <div className="mb-4 grid gap-3 sm:grid-cols-2">
          {partida.lambda_cartoes_total !== undefined && partida.cartoes_over_4_5 !== undefined && (
            <div className="rounded-xl bg-pitch-950/60 p-3">
              <p className="mb-2 text-xs font-medium uppercase tracking-wider text-zinc-500">
                Cartões (λ {partida.lambda_cartoes_total.toFixed(2)})
              </p>
              <Badge
                label={`O/U 4,5 · ${partida.prev_over45_cartoes ?? (overCartoes ? "Over" : "Under")}`}
                variant={overCartoes ? "over" : "under"}
              />
              <p className="mt-2 text-xs text-zinc-500">
                Confiança Over: {((partida.cartoes_over_4_5 ?? 0) * 100).toFixed(0)}%
              </p>
            </div>
          )}
          {partida.lambda_finalizacoes_no_gol_total !== undefined && partida.fng_over_8_5 !== undefined && (
            <div className="rounded-xl bg-pitch-950/60 p-3">
              <p className="mb-2 text-xs font-medium uppercase tracking-wider text-zinc-500">
                Chutes no gol (λ {partida.lambda_finalizacoes_no_gol_total.toFixed(2)})
              </p>
              <Badge
                label={`O/U 8,5 · ${partida.prev_over85_fng ?? (overFng ? "Over" : "Under")}`}
                variant={overFng ? "over" : "under"}
              />
              <p className="mt-2 text-xs text-zinc-500">
                Confiança Over: {((partida.fng_over_8_5 ?? 0) * 100).toFixed(0)}%
              </p>
            </div>
          )}
        </div>
      )}

      <div className="rounded-xl bg-pitch-950/60 p-3">
        <div className="mb-2 flex flex-wrap items-center justify-between gap-2 text-xs font-medium uppercase tracking-wider text-zinc-500">
          <span>1X2</span>
          <div className="flex items-center gap-2">
            <ConfiancaBadge info={conf1x2} />
            <Badge label={`Palpite ${v1x2.label}`} variant="neutral" />
          </div>
        </div>
        <div className="space-y-1.5">
          <ProbBar value={partida.prob_mandante} label="1" />
          <ProbBar value={partida.prob_empate} label="X" />
          <ProbBar value={partida.prob_visitante} label="2" />
        </div>
      </div>
    </article>
  );
}
