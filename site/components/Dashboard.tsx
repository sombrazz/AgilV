"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import "./dashboard.css";
import { Arena } from "./Arena";
import { BoardControls } from "./BoardControls";
import { Simulation, type Frame, type Lang, type Mode } from "./simulation";

const manualKeys = new Map([
  ["w", "w"], ["a", "a"], ["s", "s"], ["d", "d"],
  ["q", "abrir"], ["e", "fechar"],
]);

function apiUrl(base: string, path: string) {
  const value = base.trim().replace(/\/+$/, "");
  if (!value) return path;
  return (/^https?:\/\//i.test(value) ? value : "http://" + value) + path;
}

type VisionDetection = {
  forma: string;
  confianca: number;
  bbox: number[];
  centro_px?: number[] | null;
  erro_horizontal?: number | null;
  area_relativa?: number | null;
  classe_original?: string;
};
type VisionState = {
  pronto?: boolean;
  erro?: string | null;
  modelo?: string;
  timestamp?: number;
  idade_s?: number | null;
  largura?: number;
  altura?: number;
  fps_camera?: number;
  fps_deteccao?: number;
  deteccoes?: VisionDetection[];
};

const labels = {
  pt: {
    manual: "Manual",
    assistido: "Assistido",
    missao: "Missão",
    tabuleiro: "Assistido",
    pronto: "Aguardando missão por casas",
    planejando: "Planejando a rota",
    indo_ao_bloco: "Indo até o bloco",
    coletando: "Coletando o bloco",
    transportando: "Levando o bloco ao destino",
    soltando: "Soltando o bloco",
    entregue: "Entrega concluída por odometria",
    bloqueada: "Missão bloqueada",
    cancelada: "Missão cancelada",
    explorando: "Explorando e mapeando",
    sem_passagens: "Sem novas passagens alcançáveis",
    limite_exploracao: "Limite de exploração atingido",
    openClawFirst: "Abra a garra antes de explorar.",
    idle: "Em espera",
    search: "Explorando a arena",
    align: "Alinhando o cubo",
    return: "Retornando à origem",
    done: "Cubo entregue",
    blocked: "Passagem bloqueada",
    alignFirst: "Alinhe a garra junto ao cubo.",
    aberta: "Aberta",
    fechada: "Fechada",
    indefinida: "Indefinida",
  },
  en: {
    manual: "Manual",
    assistido: "Assisted",
    missao: "Mission",
    tabuleiro: "Assisted",
    pronto: "Waiting for a board mission",
    planejando: "Planning the route",
    indo_ao_bloco: "Moving to the block",
    coletando: "Picking up the block",
    transportando: "Carrying the block to the destination",
    soltando: "Releasing the block",
    entregue: "Delivery completed by odometry",
    bloqueada: "Mission blocked",
    cancelada: "Mission canceled",
    explorando: "Exploring and mapping",
    sem_passagens: "No new reachable passages",
    limite_exploracao: "Exploration limit reached",
    openClawFirst: "Open the claw before exploring.",
    idle: "Standby",
    search: "Exploring the arena",
    align: "Aligning with cube",
    return: "Returning to origin",
    done: "Cube delivered",
    blocked: "Path blocked",
    alignFirst: "Align the claw next to the cube.",
    aberta: "Open",
    fechada: "Closed",
    indefinida: "Unknown",
  },
};
export default function Dashboard({
  lang,
  demo,
}: {
  lang: Lang;
  demo: boolean;
}) {
  const en = lang === "en",
    tr = useCallback((pt: string, eng: string) => (en ? eng : pt), [en]);
  const translate = (key: string) =>
    (labels[lang] as Record<string, string>)[key] ?? key;
  const [source, setSource] = useState<"sim" | "pi">("sim"),
    [server, setServer] = useState(""),
    [prefsReady, setPrefsReady] = useState(false),
    [pollError, setPollError] = useState(""),
    [vision, setVision] = useState("http://localhost:8090"),
    [cameraOn, setCameraOn] = useState(false),
    [cameraLoaded, setCameraLoaded] = useState(false),
    [cameraNonce, setCameraNonce] = useState(0),
    [visionState, setVisionState] = useState<VisionState | null>(null),
    [visionError, setVisionError] = useState("");
  const sim = useRef<Simulation | null>(null);
  if (sim.current === null) {
    sim.current = new Simulation();
    if (demo) sim.current.command("missao");
  }
  const [data, setData] = useState<Frame | null>(() => sim.current!.frame());
  const [link, setLink] = useState(false),
    [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  const [activeTab, setActiveTab] = useState<"overview" | "map" | "vision" | "control">("overview");
  const req = useRef(false),
    generation = useRef(0),
    picked = useRef(false);
  useEffect(() => {
    try {
      const storedServer = localStorage.getItem("agilv.pi") ?? "";
      const storedVision = localStorage.getItem("agilv.vision") ?? "";
      if (storedServer) setServer(storedServer);
      if (storedVision) setVision(storedVision);
    } catch {}
    setPrefsReady(true);
  }, []);
  useEffect(() => {
    if (!prefsReady) return;
    try {
      if (server) localStorage.setItem("agilv.pi", server);
      else localStorage.removeItem("agilv.pi");
    } catch {}
  }, [server, prefsReady]);
  useEffect(() => {
    if (!prefsReady) return;
    try {
      if (vision) localStorage.setItem("agilv.vision", vision);
      else localStorage.removeItem("agilv.vision");
    } catch {}
  }, [vision, prefsReady]);
  useEffect(() => {
    if (!prefsReady || !cameraOn || source !== "pi") {
      setVisionState(null);
      return;
    }
    let active = true,
      timer: ReturnType<typeof setTimeout>;
    setVisionState(null);
    const abort = new AbortController();
    async function poll() {
      try {
        const result = await fetch(apiUrl(vision.trim() || "http://localhost:8090", "/deteccoes"), {
          cache: "no-store",
          signal: AbortSignal.any([
            abort.signal,
            AbortSignal.timeout(2500),
          ]),
        });
        const state = (await result.json().catch(() => null)) as
          | VisionState
          | null;
        if (!result.ok || !state) throw Error(state?.erro || "vision");
        if (active) {
          const stale = state.idade_s != null && state.idade_s > 3;
          setVisionState(stale ? { ...state, pronto: false, deteccoes: [] } : state);
          setVisionError(state.erro || (stale ? "stale" : ""));
        }
      } catch (e) {
        if (!active) return;
        const err = e as Error;
        if (err.name === "AbortError") return;
        setVisionState(null);
        setVisionError(
          err.name === "TimeoutError" ? "timeout" : err.message || "vision",
        );
      }
      if (active) timer = setTimeout(poll, 650);
    }
    void poll();
    return () => {
      active = false;
      abort.abort();
      clearTimeout(timer);
    };
  }, [cameraOn, source, vision, prefsReady]);
  useEffect(() => {
    if (demo || !prefsReady || picked.current) return;
    let active = true;
    void (async () => {
      try {
        const result = await fetch(apiUrl(server, "/api/saude"), {
          cache: "no-store",
          signal: AbortSignal.timeout(1800),
        });
        if (!result.ok) return;
        const info = (await result.json()) as { hardware?: boolean };
        if (active && !picked.current && info.hardware) setSource("pi");
      } catch {}
    })();
    return () => {
      active = false;
    };
  }, [demo, prefsReady]);
  useEffect(() => {
    if (source === "sim") {
      setPollError("");
      setData(sim.current!.frame());
      const clock = setInterval(() => {
        sim.current!.tick();
        setData(sim.current!.frame());
      }, 400);
      return () => clearInterval(clock);
    }
    if (!prefsReady) return;
    let active = true;
    let connected = false;
    const abort = new AbortController();
    let timer: ReturnType<typeof setTimeout>,
      delay = 450;
    const stateUrl = apiUrl(server, "/api/estado"),
      commandUrl = apiUrl(server, "/api/comando");
    setData(null);
    setLink(false);
    setPollError("");
    async function poll() {
      try {
        const result = await fetch(stateUrl, {
          cache: "no-store",
          signal: AbortSignal.any([abort.signal, AbortSignal.timeout(2200)]),
        });
        const state = await result.json().catch(() => null);
        if (!result.ok) throw Error(state?.error || "invalid");
        if (!state?.us?.frente || !Array.isArray(state.free))
          throw Error("invalid");
        if (active) {
          connected = true;
          setData(state as Frame);
          setLink(true);
          setPollError("");
          delay = 450;
        }
      } catch (e) {
        if (!active) return;
        const err = e as Error;
        if (err.name === "AbortError") return;
        setLink(false);
        setData(null);
        delay = 1800;
        setPollError(
          err.name === "TimeoutError"
            ? "timeout"
            : err.message === "invalid"
              ? "invalid"
              : err.message === "Failed to fetch" || err.name === "TypeError"
                ? "offline"
                : err.message,
        );
      }
      if (active) timer = setTimeout(poll, delay);
    }
    void poll();
    return () => {
      active = false;
      abort.abort();
      clearTimeout(timer);
      if (connected)
        void fetch(commandUrl, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ command: "stop" }),
          keepalive: true,
        }).catch(() => {});
    };
  }, [source, server, prefsReady]);

  function changeSource(next: "sim" | "pi") {
    if (source === next) return;
    picked.current = true;
    generation.current++;
    req.current = false;
    setBusy(false);
    setError("");
    setPollError("");
    sim.current!.command("stop");
    setData(null);
    setLink(false);
    setCameraOn(false);
    setCameraLoaded(false);
    setVisionState(null);
    setVisionError("");
    setSource(next);
  }
  const send = useCallback(async (cmd: string) => {
    setError("");
    if (source === "sim") {
      sim.current!.command(cmd);
      setData(sim.current!.frame());
      return;
    }
    if (cmd !== "stop" && (!link || req.current)) return;
    const gen = generation.current;
    if (cmd !== "stop") {
      req.current = true;
      setBusy(true);
    }
    try {
      const r = await fetch(apiUrl(server, "/api/comando"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ command: cmd }),
        signal: AbortSignal.timeout(2500),
      });
      if (!r.ok) {
        const obj = await r.json().catch(() => null);
        throw Error(obj?.error || "Comando recusado.");
      }
    } catch (e) {
      if (gen === generation.current) {
        const err = e as Error;
        setError(
          err.name === "TimeoutError"
            ? tr(
                "O servidor demorou a responder. Confira o estado antes de repetir.",
                "The server took too long. Check the state before retrying.",
              )
            : err.message,
        );
      }
    } finally {
      if (cmd !== "stop" && gen === generation.current) {
        req.current = false;
        setBusy(false);
      }
    }
  }, [source, link, server, tr]);
  const real = source === "pi",
    locked = real && (!link || busy || !!data?.busy);
  const mode = data?.mode,
    mission = mode === "missao",
    boardMode = !!data?.tabuleiro && (mode === "tabuleiro" || (mode === "assistido" && !!data?.exploracao)),
    fmt = (v: number | null | undefined, places = 0) =>
      v == null
        ? "—"
        : v.toLocaleString(en ? "en" : "pt-BR", {
            maximumFractionDigits: places,
          });
  useEffect(() => {
    if (mode !== "manual" || locked) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.repeat || event.defaultPrevented || event.isComposing ||
          event.ctrlKey || event.altKey || event.metaKey) return;
      if (event.target instanceof Element &&
          event.target.closest("input, textarea, select, [contenteditable], [role='textbox']")) return;

      const command = manualKeys.get(event.key.toLowerCase());
      if (!command) return;
      event.preventDefault();
      void send(command);
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [mode, locked, send]);
  const connectionMessage = link
    ? tr("Raspberry conectado", "Raspberry connected")
    : pollError === "offline"
      ? tr(
          "Servidor indisponível. Confira o endereço e a rede local.",
          "Server unavailable. Check the address and local network.",
        )
      : pollError === "timeout"
        ? tr(
            "O Raspberry não respondeu a tempo.",
            "The Raspberry did not respond in time.",
          )
        : pollError === "invalid"
          ? tr("Resposta inválida do servidor.", "Invalid server response.")
          : pollError ||
            tr(
              "Sem conexão. Confira o endereço do servidor.",
              "Offline. Check the server address.",
            );
  const visionBase = vision.trim() || "http://localhost:8090";
  const streamUrl = cameraOn
    ? apiUrl(visionBase, "/stream.mjpg") + "?t=" + cameraNonce
    : "";
  const visionDetections = visionState?.pronto ? visionState.deteccoes ?? [] : [];
  const cuboVisao = visionDetections.find((item) =>
    [item.forma, item.classe_original].some((classe) => ["cube", "cubo"].includes(classe?.toLowerCase() ?? "")) &&
    item.erro_horizontal != null && Math.abs(item.erro_horizontal) <= .15
  );
  const distanciaFrente = data?.us.frente;
  const cuboEstimado: [number, number] | null = real && data?.pose && data.claw === "aberta" &&
    cuboVisao && (visionState?.idade_s ?? Infinity) <= 1.5 &&
    distanciaFrente?.estado === "ok" && distanciaFrente.cm != null &&
    (distanciaFrente.idade_s ?? 0) <= .45
    ? [Math.round((data.pose[0] + distanciaFrente.cm * Math.cos(data.pose[2] * Math.PI / 180)) / 15),
       Math.round((data.pose[1] + distanciaFrente.cm * Math.sin(data.pose[2] * Math.PI / 180)) / 15)]
    : null;
  const visionMessage =
    visionError === "stale"
      ? tr("A câmera parou de atualizar. Reconecte o vídeo.", "The camera stopped updating. Reconnect the video.")
      : visionError === "stream"
      ? tr(
          "Não foi possível abrir o vídeo. Confira se o servidor de visão está ativo.",
          "Could not open the video. Check whether the vision server is running.",
        )
      : visionError === "timeout"
        ? tr(
            "O servidor de visão não respondeu a tempo.",
            "The vision server did not respond in time.",
          )
        : visionError ||
          tr(
            "Conectando à câmera e ao modelo best.pt...",
            "Connecting to the camera and best.pt model...",
          );
  const fase = data?.exploracao?.fase ?? data?.phase ?? "idle";
  const modes: Mode[] = ["manual"];
  if (real && data?.tabuleiro) modes.push("assistido");
  if (!real || data?.exploracao) modes.push("missao");
  const tabs = [
    ["overview", tr("Visão geral", "Overview")],
    ["map", tr("Mapa e espaço", "Map and space")],
    ["vision", tr("Câmera e visão", "Camera and vision")],
    ["control", tr("Operação", "Operation")],
  ] as const;
  const mapa = (
    <Arena data={data} lang={lang} cube={cuboEstimado ?? data?.cube ?? null}
           cubeEstimated={cuboEstimado !== null || !real}
           cubeLabel={cuboEstimado ? tr("Cubo · posição estimada", "Cube · estimated position") : undefined} />
  );
  const camera = (
    <section className="cameraPanel">
      <div className="paneHead">
        <h2>{tr("Percepção visual", "Visual perception")}</h2>
        <span>{cameraOn ? tr("AO VIVO", "LIVE") : tr("DESLIGADA", "OFF")}</span>
      </div>
      <div className="cameraTools">
        <label>{tr("Servidor de visão do notebook", "Notebook vision server")}
          <input type="url" inputMode="url" spellCheck={false} autoComplete="off" value={vision}
                 placeholder="http://localhost:8090" onChange={(e) => {setVision(e.target.value); setCameraLoaded(false); setCameraNonce(Date.now());}} />
        </label>
        <button className={cameraOn ? "" : "solid"} disabled={!real} onClick={toggleCamera}>
          {cameraOn ? tr("Desligar câmera", "Stop camera") : tr("Ativar câmera", "Start camera")}
        </button>
        <small>{tr("Pi: câmera na porta 8000. Notebook: YOLO na porta 8090.", "Pi: camera on port 8000. Notebook: YOLO on port 8090.")}</small>
      </div>
      <div className="cameraView">
        {cameraOn ? <>
          <img key={cameraNonce} src={streamUrl} alt={tr("Vídeo anotado pela visão no notebook", "Video annotated by notebook vision")}
               onLoad={() => {setCameraLoaded(true); setVisionError("");}}
               onError={() => {setCameraLoaded(false); setVisionError("stream");}} />
          {!cameraLoaded && !visionState?.pronto && <div className="cameraOverlay" role="status">{visionMessage}</div>}
        </> : <div className="cameraOverlay">{tr("Ative a câmera para receber vídeo e detecções do notebook.", "Enable camera to receive video and detections from the notebook.")}</div>}
        <div className="cameraHud"><span>{visionState?.modelo ?? "best.pt"}</span><span>{fmt(visionState?.fps_camera, 1)} FPS</span><span>{fmt(visionState?.fps_deteccao, 1)} FPS YOLO</span></div>
      </div>
      {visionError && <p className="cameraError" role="alert">{visionMessage}</p>}
      <div className="cameraDetections">
        {visionDetections.length ? visionDetections.map((item, index) => <b key={item.forma + index}>{item.forma} <small>{Math.round(item.confianca * 100)}%</small></b>) : <small>{tr("Nenhum objeto no quadro atual.", "No object in the current frame.")}</small>}
      </div>
    </section>
  );
  const telemetria = (
    <dl className="dashboardTelemetry">
      <div><dt>{tr("Encoder", "Encoder")}</dt><dd>{fmt(data?.ticks)}</dd><small>{tr("pulsos de uma esteira", "single-track pulses")}</small></div>
      <div><dt>{tr("Giro Z", "Yaw rate")}</dt><dd>{fmt(data?.gyro, 1)}°/s</dd><small>MPU-6050</small></div>
      <div><dt>{tr("Garra", "Claw")}</dt><dd className="word">{data ? translate(data.claw) : "—"}</dd><small>{tr("posição comandada", "commanded position")}</small></div>
      <div><dt>PWM L</dt><dd>{fmt(data?.power?.esquerda, 0)}%</dd><small>{tr("nominal", "nominal")} {fmt(data?.power?.nominal, 0)}%</small></div>
      <div><dt>PWM R</dt><dd>{fmt(data?.power?.direita, 0)}%</dd><small>{tr("com sinal de direção", "with direction sign")}</small></div>
      <div><dt>{tr("Células conhecidas", "Known cells")}</dt><dd>{(data?.free.length ?? 0) + (data?.walls.length ?? 0)}</dd><small>{data?.walls.length ?? 0} {tr("obstáculos", "obstacles")}</small></div>
    </dl>
  );
  const operacao = (
    <div>
      <div className="dashboardForm">
        <label htmlFor="dashboard-mode">{tr("Modo de operação", "Operating mode")}
          <select id="dashboard-mode" className="dashboardSelect" disabled={locked} value={boardMode ? "assistido" : mission ? "missao" : "manual"}
                  onChange={(e) => void send(e.target.value === "assistido" && !data?.exploracao ? "tabuleiro" : e.target.value)}>
            {modes.map((item) => <option key={item} value={item}>{translate(item)}</option>)}
          </select>
        </label>
      </div>
      {boardMode && data?.tabuleiro ? (
        <BoardControls board={data.tabuleiro} locked={locked} estimatedPickup={cuboEstimado ? data.tabuleiro.casa_eco_frontal : null} send={send} tr={tr} translate={translate} />
      ) : mission ? <>
        <p className="dashboardMuted">{tr("Cada exploração começa com um mapa novo. As células observadas aparecem à medida que o AGV avança.", "Each exploration starts with a fresh map. Observed cells appear as the AGV moves.")}</p>
        <p role="status">{translate(fase)}</p>
        {real && !data?.exploracao?.pronto && <p className="dashboardNotice">{tr("Calibre o encoder e o raio do chassi em config/agv.json.", "Calibrate the encoder and chassis radius in config/agv.json.")}</p>}
        <div className="dashboardActions"><button className="primary" disabled={locked || fase === "explorando" || (real && !data?.exploracao?.pronto)} onClick={() => void send("start")}>{tr("Iniciar exploração", "Start exploration")}</button></div>
      </> : <>
        {mode === "manual" && <p className="dashboardMuted">{tr("WASD para mover · Q para abrir a garra · E para fechar", "WASD to move · Q to open the claw · E to close it")}</p>}
        <div className="dpad">
          {([['w','↑','Frente','Forward'],['a','←','Esquerda','Left'],['s','↓','Ré','Reverse'],['d','→','Direita','Right']] as const).map(([cmd, icon, pt, eng]) => <button key={cmd} className={`pad-${cmd}`} aria-label={tr(pt,eng)} aria-keyshortcuts={mode === "manual" ? cmd.toUpperCase() : undefined} title={tr(pt,eng)} disabled={locked} onClick={() => void send(cmd)}>{icon}</button>)}
        </div>
        <div className="dashboardActions">
          <button aria-keyshortcuts={mode === "manual" ? "Q" : undefined} disabled={locked} onClick={() => void send("abrir")}>{tr("Abrir garra", "Open claw")}</button>
          <button className="primary" aria-keyshortcuts={mode === "manual" ? "E" : undefined} disabled={locked} onClick={() => void send("fechar")}>{tr("Fechar garra", "Close claw")}</button>
          <button disabled={locked} onClick={() => void send("soltar")}>{tr("Soltar cubo", "Release cube")}</button>
        </div>
      </>}
      {real && mode === "manual" && <p className="dashboardNotice error">{tr("Manual executa passos sem a proteção dos ultrassons. Chassi suspenso no primeiro teste.", "Manual steps bypass ultrasonic protection. Keep chassis lifted for the first test.")}</p>}
      {(data?.message || error) && <p className="dashboardNotice error" role="alert">{error || translate(data?.message ?? "")}</p>}
      <div className="dashboardActions"><button className="danger" disabled={!link && real} onClick={() => void send("stop")}>{mission ? tr("Parar exploração", "Stop exploration") : tr("Parar motores", "Stop motors")}</button></div>
    </div>
  );

  function toggleCamera() {
    setCameraLoaded(false);
    setVisionError("");
    setCameraNonce(Date.now());
    setCameraOn((on) => !on);
  }
  return (
    <main className="console pageWidth dashboardShell">
      <div className="dashboardTop">
        <div><p className="eyebrow">{tr("Estação de operação", "Operator station")}</p><h1>{demo ? tr("Simulação de missão", "Mission simulation") : tr("Central do AgilV", "AgilV control center")}</h1></div>
        <div className="dashboardTopMeta"><span className={`liveDot ${link ? "on" : ""}`} /><span>{demo ? tr("AMBIENTE VIRTUAL", "VIRTUAL ENVIRONMENT") : real ? (link ? tr("PI CONECTADO", "PI CONNECTED") : tr("PI OFFLINE", "PI OFFLINE")) : tr("SIMULAÇÃO LOCAL", "LOCAL SIMULATION")}</span></div>
      </div>
      <div className="dashboardToolbar">
        <div className="sourceBox"><label htmlFor="source">{tr("Fonte de telemetria", "Telemetry source")}</label><select id="source" value={source} onChange={(e) => changeSource(e.target.value as "sim" | "pi")}><option value="sim">{tr("Simulador local", "Local simulator")}</option><option value="pi">Raspberry Pi</option></select></div>
        <div className="dashboardToolbarActions"><a href="/docs/">{tr("Documentação", "Documentation")} ↗</a>{!demo && <a href="/setup/">{tr("Setup do Pi", "Pi setup")} ↗</a>}</div>
      </div>
      {real && <section className="dashboardCard dashboardFull dashboardConnection" aria-label={tr("Conexão com o Pi", "Pi connection")}>
        <label>{tr("Servidor do Pi", "Pi server")}<input className="serverInput" type="url" inputMode="url" spellCheck={false} autoComplete="off" value={server} placeholder="http://IP_DO_PI:8080" onChange={(e) => setServer(e.target.value)} /></label>
        <label>{tr("Atualização", "Refresh")}<input value="400 ms" readOnly aria-label={tr("Intervalo de atualização da telemetria", "Telemetry refresh interval")} /></label>
        <p className="dashboardConnectionStatus" role="status">{connectionMessage}</p>
        <p className="connectionHint">{tr("Comandos pela rede local. O painel requer telemetria atual para liberar movimento.", "Commands use the local network. The panel requires current telemetry to enable movement.")}</p>
      </section>}
      <div className="dashboardSummary">
        <div className="dashboardMetric"><span>{tr("Estado", "Status")}</span><strong>{link ? (busy || data?.busy ? tr("Executando", "Running") : tr("Pronto", "Ready")) : tr("Offline", "Offline")}</strong><small>{mode ? translate(mode) : "—"}</small></div>
        <div className="dashboardMetric"><span>{tr("Posição X / Y", "Position X / Y")}</span><strong>{data?.pose ? `${fmt(data.pose[0], 0)} / ${fmt(data.pose[1], 0)}` : "—"}</strong><small>cm · {data?.pose ? tr("estimada", "estimated") : tr("não calibrada", "uncalibrated")}</small></div>
        <div className="dashboardMetric"><span>{tr("Ultrassom frontal", "Front ultrasonic")}</span><strong>{fmt(data?.us.frente.cm, 0)} <small>cm</small></strong><small>{data?.us.frente.estado ?? tr("sem dados", "no data")}</small></div>
        <div className="dashboardMetric"><span>{tr("Missão", "Mission")}</span><strong>{translate(boardMode ? data?.tabuleiro?.fase ?? "pronto" : mission ? fase : "idle")}</strong><small>{boardMode ? data?.tabuleiro?.celula ?? tr("aguardando pose inicial", "awaiting starting pose") : "—"}</small></div>
        <div className="dashboardMetric"><span>{tr("Mapa", "Map")}</span><strong>{data?.walls.length ?? 0}</strong><small>{tr("obstáculos observados", "observed obstacles")}</small></div>
      </div>
      <nav className="dashboardTabs" aria-label={tr("Áreas do painel", "Dashboard areas")}>
        {tabs.map(([id, label]) => <button key={id} aria-pressed={activeTab === id} aria-selected={activeTab === id} onClick={() => setActiveTab(id)}>{label}</button>)}
      </nav>
      {mission && fase === "explorando" && (activeTab === "map" || activeTab === "vision") && (
        <div className="dashboardActions"><button className="danger" onClick={() => void send("stop")}>{tr("Parar exploração", "Stop exploration")}</button></div>
      )}
      <div className={`dashboardGrid ${activeTab === "overview" ? "dashboardOverview" : ""}`}>
        {(activeTab === "overview" || activeTab === "map") && <section className="dashboardCard dashboardMapCard">{activeTab === "map" && <div className="dashboardCardHead"><div><h2>{tr("Espaço descoberto", "Discovered space")}</h2><p>{tr("2D, 3D e dividido compartilham exatamente o mesmo frame de telemetria.", "2D, 3D and split use exactly the same telemetry frame.")}</p></div><small>15 cm / cell</small></div>}{mapa}{real && <p className="dashboardMuted">{cuboEstimado ? tr("Cubo desenhado como estimativa: câmera centralizada + ultrassom frontal + pose.", "Cube drawn as estimate: centered camera + front ultrasonic + pose.") : tr("A câmera não fornece distância. O cubo físico só aparece quando a estimativa combinada é válida.", "Camera does not provide distance. Physical cube appears only when combined estimate is valid.")}</p>}</section>}
        {(activeTab === "overview" || activeTab === "vision") && <section className="dashboardCard dashboardVisionCard">{activeTab === "vision" && <div className="dashboardCardHead"><div><h2>{tr("Visão computacional", "Computer vision")}</h2><p>{tr("Imagem e inferência processadas no notebook.", "Image and inference processed on notebook.")}</p></div></div>}{camera}<p className="dashboardMuted">{tr("Classes e confiança são observações 2D. Não representam profundidade nem posição 3D medida.", "Classes and confidence are 2D observations. They are not depth or measured 3D position.")}</p></section>}
        {activeTab === "overview" && <>
          <section className="dashboardCard dashboardStatusCard"><div className="dashboardCardHead"><div><h2>{tr("Missão e operação", "Mission and operation")}</h2><p>{tr("Controles essenciais e progresso atual.", "Essential controls and current progress.")}</p></div></div>{operacao}</section>
          <section className="dashboardCard dashboardHalf"><div className="dashboardCardHead"><div><h2>{tr("Sensores e atuadores", "Sensors and actuators")}</h2></div></div>{telemetria}</section>
          <section className="dashboardCard dashboardHalf"><div className="dashboardCardHead"><div><h2>{tr("Alcance ultrassônico", "Ultrasonic range")}</h2></div></div><div className="dashboardSensorRows">{(["frente", "esquerda", "direita"] as const).map((lado) => <div className="dashboardSensorRow" key={lado}><span>{lado}</span><meter min={0} max={400} value={data?.us[lado].cm ?? 0} /><strong>{fmt(data?.us[lado].cm, 0)} cm</strong></div>)}</div><p className="dashboardMuted">{tr("Leituras ausentes ou antigas não geram obstáculos.", "Missing or stale readings do not generate obstacles.")}</p></section>
        </>}
        {activeTab === "map" && <>
          <section className="dashboardCard dashboardHalf"><div className="dashboardCardHead"><h2>{tr("Qualidade da pose", "Pose quality")}</h2></div>{telemetria}<p className="dashboardMuted">{tr("Grade relativa à origem, sem correção global de deriva. Alturas são representações conceituais.", "Origin-relative grid, without global drift correction. Heights are conceptual representations.")}</p></section>
          <section className="dashboardCard dashboardHalf"><div className="dashboardCardHead"><h2>{tr("Legenda operacional", "Operational legend")}</h2></div><ul className="dashboardList"><li><span>{tr("Células livres", "Free cells")}</span><strong>{data?.free.length ?? 0}</strong></li><li><span>{tr("Obstáculos observados", "Observed obstacles")}</span><strong>{data?.walls.length ?? 0}</strong></li><li><span>{tr("Pontos do trajeto", "Trail points")}</span><strong>{data?.path.length ?? 0}</strong></li><li><span>{tr("Objetivo", "Target")}</span><strong>{cuboEstimado || data?.cube ? tr("visível", "visible") : tr("não localizado", "not located")}</strong></li></ul></section>
        </>}
        {activeTab === "vision" && <section className="dashboardCard dashboardFull"><div className="dashboardCardHead"><div><h2>{tr("Estimativa do objetivo", "Target estimate")}</h2><p>{tr("Fusão simples para visualização, não SLAM ou medição estéreo.", "Simple fusion for visualization, not SLAM or stereo measurement.")}</p></div></div><div className="dashboardNotice">{real ? tr("Requisitos: cubo centralizado (erro ≤ 0,15), detecção ≤ 1,5 s, ultrassom válido ≤ 0,45 s, pose calibrada e garra aberta. Posição estimada ao longo do eixo frontal, célula de 15 cm.", "Requirements: centered cube (error ≤ 0.15), detection ≤ 1.5 s, valid ultrasonic ≤ 0.45 s, calibrated pose and open claw. Estimated position along front axis, 15 cm cell.") : tr("Na simulação, a posição do cubo é geométrica e conhecida após observação virtual. Não é uma detecção YOLO real.", "In simulation, cube position is geometric and known after virtual observation. It is not real YOLO detection.")}</div></section>}
        {activeTab === "control" && <>
          <section className="dashboardCard dashboardHalf"><div className="dashboardCardHead"><div><h2>{tr("Controle do veículo", "Vehicle control")}</h2><p>{tr("Passos curtos, garra e parada explícita.", "Short steps, claw and explicit stop.")}</p></div></div>{operacao}</section>
          <section className="dashboardCard dashboardHalf"><div className="dashboardCardHead"><h2>{tr("Telemetria detalhada", "Detailed telemetry")}</h2></div>{telemetria}</section>
          <section className="dashboardCard dashboardFull"><div className="dashboardCardHead"><h2>{tr("Potência por esteira", "Power per track")}</h2></div><div className="dashboardPower">{(["esquerda", "direita"] as const).map((lado) => <div key={lado}><span>{lado}</span><strong>{fmt(data?.power?.[lado], 0)}%</strong><meter min={-100} max={100} value={data?.power?.[lado] ?? 0} /></div>)}</div></section>
        </>}
      </div>
      <section className="dashboardCard dashboardFull dashboardSafety"><div className="dashboardCardHead"><div><h2>{tr("Segurança e limites", "Safety and limits")}</h2><p>{tr("Protótipo em desenvolvimento. A interface não comprova a montagem ou os ensaios físicos.", "Prototype under development. Interface does not certify assembly or physical tests.")}</p></div></div><p className="dashboardMuted">{tr("Mantenha o chassi suspenso nos testes iniciais e um corte dos motores acessível. Nunca ligue ECHO de 5 V diretamente ao GPIO. Ultrassom não mede altura ou volume dos obstáculos.", "Keep chassis lifted during initial tests and a motor cutoff accessible. Never connect 5 V ECHO directly to GPIO. Ultrasonic does not measure obstacle height or volume.")}</p></section>
    </main>
  );
}
