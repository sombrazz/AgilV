import type { Metadata } from "next";
import Setup from "../../components/Setup";
import "./setup.css";

export const metadata: Metadata = {
  title: "Setup do Raspberry",
  description: "Instalação e diagnóstico do controlador AgilV no Raspberry Pi.",
};

export default function Page() {
  return <Setup />;
}
