import type { Metadata } from "next";
import "./globals.css";
export const metadata: Metadata = {
  title: { default: "AgilV — Autonomia em movimento", template: "%s · AgilV" },
  description:
    "Apresentação 3D do AgilV, simulador de missão e painel de controle do Raspberry Pi.",
};
export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="pt-BR">
      <body>{children}</body>
    </html>
  );
}
