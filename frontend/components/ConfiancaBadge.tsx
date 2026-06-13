import type { InfoConfianca } from "@/lib/confianca";
import { estilosNivel } from "@/lib/confianca";

export function ConfiancaBadge({ info }: { info: InfoConfianca }) {
  const estilo = estilosNivel[info.nivel];
  return (
    <span
      title={info.dica}
      className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[10px] font-bold uppercase tracking-wide ${estilo.badge}`}
    >
      {info.rotulo}
      <span className="font-normal tabular-nums">{(info.percentual * 100).toFixed(0)}%</span>
    </span>
  );
}
