import { GuiaApostador } from "@/components/GuiaApostador";
import { MatchCard } from "@/components/MatchCard";
import { carregarRodada, temporadaPadrao } from "@/lib/rodada";

export const dynamic = "force-dynamic";

function formatarAtualizadoEm(iso: string): string {
  const d = new Date(iso);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${pad(d.getDate())}/${pad(d.getMonth() + 1)}/${d.getFullYear()} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

export default async function HomePage() {
  const rodada = await carregarRodada();
  const temp = temporadaPadrao();
  const labelTemporada = `${temp}/${(temp + 1) % 100}`;

  return (
    <main className="min-h-screen bg-gradient-to-b from-pitch-950 via-pitch-900 to-pitch-950">
      <div className="mx-auto max-w-3xl px-4 py-10 sm:px-6">
        <header className="mb-10 text-center">
          <p className="mb-2 text-xs font-semibold uppercase tracking-[0.2em] text-accent">
            {rodada.competicao} · Temporada {labelTemporada}
          </p>
          <h1 className="text-3xl font-bold tracking-tight text-white sm:text-4xl">
            {rodada.demo ? "Rodada (demonstração)" : "Próxima rodada"}
          </h1>
          {rodada.demo && (
            <p className="mt-3 rounded-lg border border-amber-500/30 bg-amber-500/10 px-4 py-2 text-sm text-amber-200">
              {rodada.descricao ??
                "Modo demo: previsões reais do modelo em jogos da última rodada, com datas simuladas."}
            </p>
          )}
          <p className="mt-3 text-sm text-zinc-400">
            Modelo de produção: XGBoost (gols e escanteios) ·{" "}
            {rodada.atualizadoEm
              ? `Atualizado ${formatarAtualizadoEm(rodada.atualizadoEm)}`
              : "Sem arquivo de rodada — rode exportar-rodada no Python"}
          </p>
        </header>

        <GuiaApostador />

        {rodada.partidas.length === 0 ? (
          <div className="rounded-2xl border border-dashed border-white/20 bg-pitch-900/50 p-8 text-center text-zinc-400">
            <p className="mb-4 font-medium text-zinc-300">Nenhum jogo futuro na rodada.</p>
            <p className="mb-4 text-sm">
              Em junho/2026 a temporada 25/26 já terminou. O calendário 26/27 no Fixture Download
              costuma aparecer por volta de agosto.
            </p>
            <ol className="mx-auto max-w-md list-inside list-decimal space-y-2 text-left text-sm">
              <li>
                Limpar jogos antigos e tentar atualizar:{" "}
                <code className="rounded bg-black/30 px-1">python main.py buscar-fixtures --temporada 2026</code>
              </li>
              <li>
                Ou edite manualmente{" "}
                <code className="rounded bg-black/30 px-1.5 py-0.5 text-accent">
                  data/raw/europe/fixtures_proxima_rodada.csv
                </code>{" "}
                e rode <code className="rounded bg-black/30 px-1">importar-fixtures</code>
              </li>
              <li>
                Depois: <code className="rounded bg-black/30 px-1">features</code> e{" "}
                <code className="rounded bg-black/30 px-1">exportar-rodada --temporada {temp}</code>
              </li>
            </ol>
          </div>
        ) : (
          <ul className="space-y-5">
            {rodada.partidas.map((p) => (
              <li key={`${p.data_jogo}-${p.mandante}-${p.visitante}`}>
                <MatchCard partida={p} />
              </li>
            ))}
          </ul>
        )}

        <footer className="mt-12 border-t border-white/10 pt-6 text-center text-xs text-zinc-600">
          Avaliação hold-out: temporada 2023 · Treino sem vazamento · Frontend Next.js
        </footer>
      </div>
    </main>
  );
}
