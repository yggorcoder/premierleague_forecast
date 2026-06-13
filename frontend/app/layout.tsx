import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Premier League — Próxima rodada",
  description: "Previsões de gols, escanteios e 1X2 (modelo XGBoost)",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="pt-BR">
      <body className="antialiased">{children}</body>
    </html>
  );
}
