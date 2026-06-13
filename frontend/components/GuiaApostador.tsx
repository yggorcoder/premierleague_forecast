export function GuiaApostador() {
  return (
    <section
      className="mb-8 rounded-2xl border border-white/10 bg-pitch-900/90 p-5 sm:p-6"
      aria-labelledby="guia-titulo"
    >
      <h2 id="guia-titulo" className="mb-4 text-lg font-semibold text-white">
        Como ler as previsões
      </h2>

      <ul className="space-y-4 text-sm leading-relaxed text-zinc-300">
        <li>
          <strong className="text-accent">λ (lambda)</strong> — média esperada de gols ou
          escanteios no jogo (total dos dois times). Ex.: λ gols 3,14 ≈ jogo aberto; λ 2,0 ≈
          jogo mais fechado.
        </li>
        <li>
          <strong className="text-white">Over/Under 2,5 gols</strong> — Over = 3 gols ou mais;
          Under = 0 a 2 gols. A % é a confiança do modelo no palpite mostrado.
        </li>
        <li>
          <strong className="text-white">Over/Under 10,5 escanteios</strong> — mesmo raciocínio
          para escanteios (Over = 11+). Mercado ainda{" "}
          <span className="text-rose-300">experimental</span> (~50% acerto no teste).
        </li>
        <li>
          <strong className="text-white">1X2</strong> — 1 = vitória mandante, X = empate, 2 =
          vitória visitante. Barras = probabilidade de cada resultado; o badge indica o mais
          provável.
        </li>
        <li>
          <strong className="text-white">Badges de confiança (gols)</strong>
          <ul className="mt-2 list-inside list-disc space-y-1 text-zinc-400">
            <li>
              <span className="text-emerald-300">Alta</span> (≥ 58%): no histórico 23/24 ~64%
              de acerto — poucos jogos por rodada.
            </li>
            <li>
              <span className="text-amber-200">Média</span> (55–58%): ~60% acerto.
            </li>
            <li>
              <span className="text-zinc-400">Baixa</span> (&lt; 55%): perto de coin flip.
            </li>
            <li>
              <span className="text-rose-300">Experimental</span>: escanteios — não use só a %.
            </li>
          </ul>
        </li>
        <li>
          <strong className="text-amber-200">Apostar com critério</strong> — compare a % com a
          odd da casa. Ex.: odd 1,90 exige ~53% de acerto para empatar. % alta sem odd boa não
          basta. O modelo <em>não</em> usa escalação confirmada (ver README).
        </li>
      </ul>
    </section>
  );
}
