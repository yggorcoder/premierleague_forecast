import type { NextConfig } from "next";
import path from "path";

const nextConfig: NextConfig = {
  // Permite ler JSON gerado pelo Python em ../data/cache/rodada
  outputFileTracingRoot: path.join(__dirname, ".."),
};

export default nextConfig;
