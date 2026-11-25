"use client";

import { useCallback, useEffect, useRef, useState } from "react";

type EstadoEtapa = "pendente" | "executando" | "concluida" | "falhou" | "pulada";
type Etapa = {
  id: string;
  nome: string;
  detalhe?: string;
  estado: EstadoEtapa;
};
type EstadoSetup = {
  versao: 1;
  disponivel: boolean;
  suporte: boolean;
  executando: boolean;
  concluido: boolean;
  reinicio_necessario: boolean;
  mensagem: string;
  etapas: Etapa[];
};

const vazio: EstadoSetup = {
  versao: 1,
  disponivel: false,
  suporte: false,
  executando: false,
  concluido: false,
  reinicio_necessario: false,
  mensagem: "Conectando ao serviço local do Raspberry...",
  etapas: [],
};

function endereco(caminho: string) {
  const servidor = new URLSearchParams(window.location.search).get("server")?.trim();
  if (!servidor) return caminho;
  const base = /^https?:\/\//i.test(servidor) ? servidor : `http://${servidor}`;
  const url = new URL(base);
  if (url.protocol !== "http:" && url.protocol !== "https:") return caminho;
  if (window.location.protocol === "https:" && url.protocol !== "https:") return caminho;
  url.pathname = caminho;
  url.search = "";
  url.hash = "";
  return url.toString();
}

function erroLegivel(erro: unknown) {
  if (erro instanceof DOMException && erro.name === "AbortError") return "cancelado";
  if (erro instanceof Error && erro.name === "TimeoutError") {
    return "O Raspberry demorou a responder. O setup pode continuar; aguarde e tente atualizar.";
  }
  return "Sem conexão com o Raspberry. Abra esta página pelo endereço local do Pi.";
}

export default function Setup() {
  const [estado, setEstado] = useState<EstadoSetup>(vazio);
  const [offline, setOffline] = useState(false);
  const [enviando, setEnviando] = useState(false);
  const [erro, setErro] = useState("");
  const ativo = useRef(true);
  const abort = useRef<AbortController | null>(null);

  const consultar = useCallback(async () => {
    try {
      const resposta = await fetch(endereco("/api/setup"), {
        cache: "no-store",
        headers: { Accept: "application/json" },
        signal: AbortSignal.timeout(4000),
      });
      const dados = (await resposta.json().catch(() => null)) as EstadoSetup | { error?: string } | null;
      if (!dados) throw new Error("invalid");
      if (!resposta.ok) throw new Error("error" in dados && dados.error ? dados.error : "invalid");
      if (!("versao" in dados) || dados.versao !== 1 || !Array.isArray(dados.etapas)) {
        throw new Error("invalid");
      }
      if (!ativo.current) return;
      setEstado(dados);
      setOffline(false);
      setErro("");
    } catch (e) {
      if (!ativo.current || (e instanceof Error && ["cancelado", "AbortError"].includes(e.message))) return;
      setOffline(true);
      setErro(e instanceof Error && !["TypeError", "AbortError", "TimeoutError", "invalid"].includes(e.message) ? e.message : erroLegivel(e));
    }
  }, []);

  useEffect(() => {
    ativo.current = true;
    void consultar();
    const timer = window.setInterval(() => {
      if (document.visibilityState === "visible") void consultar();
    }, 2000);
    return () => {
      ativo.current = false;
      abort.current?.abort();
      window.clearInterval(timer);
    };
  }, [consultar]);

  async function iniciar() {
    if (enviando || estado.executando || estado.concluido) return;
    const controlador = new AbortController();
    abort.current = controlador;
    setEnviando(true);
    setErro("");
    try {
      const resposta = await fetch(endereco("/api/setup/iniciar"), {
        method: "POST",
        headers: { Accept: "application/json", "Content-Type": "application/json" },
        body: "{}",
        signal: controlador.signal,
      });
      const dados = (await resposta.json().catch(() => null)) as { error?: string } | null;
      if (!resposta.ok) throw new Error(dados?.error || "O serviço de setup não está disponível neste Raspberry.");
      await consultar();
    } catch (e) {
      if (ativo.current) {
        setErro(e instanceof Error && !["TypeError", "AbortError", "TimeoutError"].includes(e.name)
          ? e.message
          : erroLegivel(e));
      }
    } finally {
      if (ativo.current) setEnviando(false);
    }
  }

  const total = estado.etapas.length;
  const finalizadas = estado.etapas.filter((etapa) => ["concluida", "pulada", "falhou"].includes(etapa.estado)).length;
  const progresso = total ? Math.round((finalizadas / total) * 100) : 0;
  const indisponivel = offline || !estado.disponivel;

  return (
    <main className="setupPage">
      <header className="setupHeader">
        <a href="/" className="setupBrand" aria-label="AgilV, página inicial">Agil<span>V</span></a>
        <a href="/dashboard/">Painel de controle <span aria-hidden="true">↗</span></a>
      </header>
      <div className="setupContent">
        <p className="setupEyebrow">Raspberry Pi · configuração local</p>
        <h1>Prepare o AgilV.<br /><em>Sem comandos repetitivos.</em></h1>
        <p className="setupIntro">
          Instalação e diagnóstico do controlador e da câmera. O reconhecimento de formas roda separadamente no notebook, nunca neste setup.
        </p>

        <section className="setupCard" aria-labelledby="setup-title">
          <div className="setupCardHead">
            <div>
              <h2 id="setup-title">Configuração inicial</h2>
              <span className={"setupBadge " + (estado.concluido ? "ok" : estado.executando ? "running" : "")}>
                {offline ? "OFFLINE" : estado.concluido ? "CONCLUÍDO" : estado.executando ? "EM EXECUÇÃO" : "AGUARDANDO"}
              </span>
            </div>
            <button className="setupRefresh" onClick={() => void consultar()} disabled={enviando} aria-label="Atualizar diagnóstico">
              Atualizar <span aria-hidden="true">↻</span>
            </button>
          </div>

          <p className="setupStatus" role="status" aria-live="polite">{offline ? erro : estado.mensagem}</p>
          {erro && !offline && <p className="setupError" role="alert">{erro}</p>}

          {total > 0 && (
            <>
              <progress max={100} value={progresso} aria-label="Progresso do setup">{progresso}%</progress>
              <ol className="setupSteps">
                {estado.etapas.map((etapa, indice) => (
                  <li key={etapa.id} data-estado={etapa.estado} aria-current={etapa.estado === "executando" ? "step" : undefined}>
                    <span className="setupStepIcon" aria-hidden="true">
                      {etapa.estado === "concluida" ? "✓" : etapa.estado === "falhou" ? "!" : etapa.estado === "pulada" ? "–" : String(indice + 1).padStart(2, "0")}
                    </span>
                    <div>
                      <strong>{etapa.nome}</strong>
                      {etapa.detalhe && <p>{etapa.detalhe}</p>}
                    </div>
                    <small>{etapa.estado === "concluida" ? "Pronto" : etapa.estado === "executando" ? "Executando" : etapa.estado === "falhou" ? "Falhou" : etapa.estado === "pulada" ? "Pendente no hardware" : "Pendente"}</small>
                  </li>
                ))}
              </ol>
            </>
          )}

          <button className="setupButton" onClick={() => void iniciar()} disabled={indisponivel || enviando || estado.executando || estado.concluido}>
            <span>{enviando ? "Iniciando..." : estado.executando ? "Setup em execução" : estado.concluido ? "Setup concluído" : "Setup"}</span>
            <span aria-hidden="true">{estado.concluido ? "✓" : "→"}</span>
          </button>
          {estado.reinicio_necessario && <p className="setupNotice">Reinicie o Raspberry para aplicar a configuração de câmera ou I²C. O setup pode ser aberto novamente depois.</p>}
          {indisponivel && !offline && <p className="setupNotice">Este site está fora do Pi ou o serviço de setup ainda não foi instalado. O botão só envia comandos para a API local compatível.</p>}
        </section>

        <section className="setupSafety" aria-labelledby="setup-safety-title">
          <h2 id="setup-safety-title">Antes do teste físico</h2>
          <p>Mantenha o chassi suspenso e os motores sem carga. A instalação não valida motores, garra, sensores ou alimentação.</p>
          <p>Nunca ligue um ECHO de 5 V diretamente ao GPIO. A calibração mecânica continua sendo uma etapa separada e supervisionada.</p>
        </section>
        <p className="setupFoot">O pacote e o serviço local precisam ser copiados uma primeira vez. Nenhum modelo de IA será baixado ou instalado.</p>
      </div>
    </main>
  );
}
