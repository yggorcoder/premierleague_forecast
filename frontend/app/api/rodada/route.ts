import { NextRequest, NextResponse } from "next/server";

import { carregarRodada } from "@/lib/rodada";

export async function GET(request: NextRequest) {
  const tempParam = request.nextUrl.searchParams.get("temporada");
  const temporada = tempParam ? parseInt(tempParam, 10) : undefined;
  const dados = await carregarRodada(
    temporada && !Number.isNaN(temporada) ? temporada : undefined,
  );
  return NextResponse.json(dados);
}
