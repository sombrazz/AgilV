"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { AnimatePresence, MotionConfig, motion } from "framer-motion";
import "./dashboard.css";
import { Arena } from "./Arena";
import { BoardControls } from "./BoardControls";
import { DrivetrainTelemetry } from "./dashboard/DrivetrainTelemetry";
import {
  Mpu6050Visualizer,
  type TelemetrySample,
} from "./dashboard/Mpu6050Visualizer";
import { UltrasonicRadar } from "./dashboard/UltrasonicRadar";
import { Simulation, type Frame, type Lang, type Mode } from "./simulation";

const manualKeys = new Map([
  ["w", "w"],
  ["a", "a"],
  ["s", "s"],
  ["d", "d"],
  ["q", "abrir"],
  ["e", "fechar"],
]);

const MAX_HISTORY = 44;
const EASE_FLUID = [0.22, 1, 0.36, 1] as const;

function apiUrl(base: string, path: string) {
  const value = base.trim().replace(/\/+$/, "");
  if (!value) return path;
  return (/^https?:\/\//i.test(value) ? value : "http://" + value) + path;
}

function toSample(frame: Frame): TelemetrySample {
  const imu = frame.imu;
  return {
    t: Date.now(),
    gyroZ: imu?.giro_graus_s ? imu.giro_graus_s[2] : frame.gyro,
    ax: imu?.acel_g ? imu.acel_g[0] : null,
    ay: imu?.acel_g ? imu.acel_g[1] : null,
    az: imu?.acel_g ? imu.acel_g[2] : null,
    usFront: frame.us.frente.estado === "ok" ? frame.us.frente.cm : null,
    usLeft: frame.us.esquerda.estado === "ok" ? frame.us.esquerda.cm : null,
    usRight: frame.us.direita.estado === "ok" ? frame.us.direita.cm : null,
  };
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

type VisionConfig = {
  conf: number;
  imgsz: number;
  fps_deteccao: number;
  fps_stream?: number;
  flip: "none" | "180" | "h" | "v";
  formas: string[];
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
  candidatas?: VisionDetection[];
  config?: VisionConfig;
};

const DEFAULT_VISION_CONFIG: VisionConfig = {
  conf: 0.9,
  imgsz: 416,
  fps_deteccao: 8,
  fps_stream: 15,
  flip: "none",
  formas: ["cubo"],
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

type TabId = "overview" | "map" | "sensors" | "vision" | "control";

export default function Dashboard({
  lang,
  demo,
}: {
  lang: Lang;
  demo: boolean;
}) {
  const en = lang === "en";
  const tr = useCallback((pt: string, eng: string) => (en ? eng : pt), [en]);
  const translate = (key: string) =>
    (labels[lang] as Record<string, string>)[key] ?? key;

  const [source, setSource] = useState<"sim" | "pi">("sim");
  const [server, setServer] = useState("");
  const [prefsReady, setPrefsReady] = useState(false);
  const [pollError, setPollError] = useState("");
  const [vision, setVision] = useState("http://localhost:8090");
  const [cameraOn, setCameraOn] = useState(false);
  const [cameraLoaded, setCameraLoaded] = useState(false);
  const [cameraNonce, setCameraNonce] = useState(0);
  const [visionState, setVisionState] = useState<VisionState | null>(null);
  const [visionError, setVisionError] = useState("");
  const [visionConfig, setVisionConfig] = useState<VisionConfig>(DEFAULT_VISION_CONFIG);
  const [visionCfgStatus, setVisionCfgStatus] = useState<"" | "saving" | "saved" | "error">("");
  const [activeKey, setActiveKey] = useState<string | null>(null);
  const visionCfgSynced = useRef(false);
  const visionCfgTimer = useRef<ReturnType<typeof setTimeout> | null>(null);

  const sim = useRef<Simulation | null>(null);
  if (sim.current === null) {
    sim.current = new Simulation();
    if (demo) sim.current.command("missao");
  }

  const [data, setData] = useState<Frame | null>(() => sim.current!.frame());
  const [history, setHistory] = useState<TelemetrySample[]>(() => {
    const initial = sim.current!.frame();
    return [toSample(initial)];
  });
  const [link, setLink] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [activeTab, setActiveTab] = useState<TabId>("overview");

  const req = useRef(false);
  const generation = useRef(0);
  const picked = useRef(false);
  const keyFlashTimer = useRef<ReturnType<typeof setTimeout> | null>(null);

  const pushFrame = useCallback((frame: Frame) => {
    setData(frame);
    setHistory((prev) => {
      const next = [...prev, toSample(frame)];
      return next.length > MAX_HISTORY ? next.slice(next.length - MAX_HISTORY) : next;
    });
  }, []);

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
      visionCfgSynced.current = false;
      return;
    }
    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    setVisionState(null);
    visionCfgSynced.current = false;
    const abort = new AbortController();
    async function poll() {
      try {
        const result = await fetch(
          apiUrl(vision.trim() || "http://localhost:8090", "/deteccoes"),
          {
            cache: "no-store",
            signal: AbortSignal.any([abort.signal, AbortSignal.timeout(2500)]),
          },
        );
        const state = (await result.json().catch(() => null)) as
          | VisionState
          | null;
        if (!result.ok || !state) throw Error(state?.erro || "vision");
        if (active) {
          const stale = state.idade_s != null && state.idade_s > 3;
          setVisionState(
            stale ? { ...state, pronto: false, deteccoes: [], candidatas: [] } : state,
          );
          if (state.config && !visionCfgSynced.current) {
            visionCfgSynced.current = true;
            setVisionConfig((prev) => ({ ...prev, ...state.config }));
          }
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

  const applyVisionConfig = useCallback(
    (patch: Partial<VisionConfig>, debounceMs = 0) => {
      let nextCfg: VisionConfig = DEFAULT_VISION_CONFIG;
      setVisionConfig((prev) => {
        nextCfg = { ...prev, ...patch };
        return nextCfg;
      });
      visionCfgSynced.current = true;
      if (visionCfgTimer.current) clearTimeout(visionCfgTimer.current);
      if (source !== "pi") return;
      const sendConfig = async () => {
        setVisionCfgStatus("saving");
        try {
          const r = await fetch(
            apiUrl(vision.trim() || "http://localhost:8090", "/config"),
            {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify(patch),
              signal: AbortSignal.timeout(2500),
            },
          );
          const payload = (await r.json().catch(() => null)) as {
            ok?: boolean;
            config?: VisionConfig;
          } | null;
          if (!r.ok || !payload?.ok) throw Error("config");
          if (payload.config) {
            setVisionConfig((prev) => ({ ...prev, ...payload.config }));
          }
          setVisionCfgStatus("saved");
        } catch {
          setVisionCfgStatus("error");
        }
      };
      if (debounceMs > 0) {
        visionCfgTimer.current = setTimeout(() => void sendConfig(), debounceMs);
      } else {
        void sendConfig();
      }
    },
    [source, vision],
  );

  useEffect(
    () => () => {
      if (visionCfgTimer.current) clearTimeout(visionCfgTimer.current);
    },
    [],
  );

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
  }, [demo, prefsReady, server]);

  useEffect(() => {
    if (source === "sim") {
      setPollError("");
      const first = sim.current!.frame();
      setData(first);
      setHistory([toSample(first)]);
      const clock = setInterval(() => {
        sim.current!.tick();
        pushFrame(sim.current!.frame());
      }, 400);
      return () => clearInterval(clock);
    }
    if (!prefsReady) return;
    let active = true;
    let connected = false;
    const abort = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    let delay = 450;
    const stateUrl = apiUrl(server, "/api/estado");
    const commandUrl = apiUrl(server, "/api/comando");
    setData(null);
    setHistory([]);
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
          pushFrame(state as Frame);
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
  }, [source, server, prefsReady, pushFrame]);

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
    setHistory([]);
    setLink(false);
    setCameraOn(false);
    setCameraLoaded(false);
    setVisionState(null);
    setVisionError("");
    setSource(next);
  }

  const send = useCallback(
    async (cmd: string) => {
      setError("");
      if (source === "sim") {
        sim.current!.command(cmd);
        pushFrame(sim.current!.frame());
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
    },
    [source, link, server, tr, pushFrame],
  );

  const real = source === "pi";
  const locked = real && (!link || busy || !!data?.busy);
  const mode = data?.mode;
  const mission = mode === "missao";
  const boardMode =
    !!data?.tabuleiro &&
    (mode === "tabuleiro" || (mode === "assistido" && !!data?.exploracao));

  const fmt = (v: number | null | undefined, places = 0) => {
    if (v == null) return "—";
    const eps = places === 0 ? 0.5 : 0.5 * Math.pow(10, -places);
    const clean = Math.abs(v) < eps ? 0 : v;
    return clean.toLocaleString(en ? "en" : "pt-BR", {
      maximumFractionDigits: places,
    });
  };

  useEffect(() => {
    if (mode !== "manual" || locked) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (
        event.repeat ||
        event.defaultPrevented ||
        event.isComposing ||
        event.ctrlKey ||
        event.altKey ||
        event.metaKey
      )
        return;
      if (
        event.target instanceof Element &&
        event.target.closest(
          "input, textarea, select, [contenteditable], [role='textbox']",
        )
      )
        return;

      const lower = event.key.toLowerCase();
      const command = manualKeys.get(lower);
      if (!command) return;
      event.preventDefault();
      setActiveKey(lower);
      if (keyFlashTimer.current) clearTimeout(keyFlashTimer.current);
      keyFlashTimer.current = setTimeout(() => setActiveKey(null), 200);
      void send(command);
    };
    window.addEventListener("keydown", onKeyDown);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      if (keyFlashTimer.current) clearTimeout(keyFlashTimer.current);
    };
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
  const visionDetections = visionState?.pronto
    ? visionState.deteccoes ?? []
    : [];
  const visionCandidates = visionState?.pronto
    ? visionState.candidatas ?? []
    : [];
  const cuboVisao = visionDetections.find(
    (item) =>
      [item.forma, item.classe_original].some((classe) =>
        ["cube", "cubo"].includes(classe?.toLowerCase() ?? ""),
      ) &&
      item.erro_horizontal != null &&
      Math.abs(item.erro_horizontal) <= 0.15,
  );
  const distanciaFrente = data?.us.frente;
  const cuboEstimado: [number, number] | null =
    real &&
    data?.pose &&
    data.claw === "aberta" &&
    cuboVisao &&
    (visionState?.idade_s ?? Infinity) <= 1.5 &&
    distanciaFrente?.estado === "ok" &&
    distanciaFrente.cm != null &&
    (distanciaFrente.idade_s ?? 0) <= 0.45
      ? [
          Math.round(
            (data.pose[0] +
              distanciaFrente.cm * Math.cos((data.pose[2] * Math.PI) / 180)) /
              15,
          ),
          Math.round(
            (data.pose[1] +
              distanciaFrente.cm * Math.sin((data.pose[2] * Math.PI) / 180)) /
              15,
          ),
        ]
      : null;

  const visionMessage =
    visionError === "stale"
      ? tr(
          "A câmera parou de atualizar. Reconecte o vídeo.",
          "The camera stopped updating. Reconnect the video.",
        )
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
  const currentModeValue = boardMode
    ? "assistido"
    : mission
      ? "missao"
      : "manual";

  const tabs: readonly [TabId, string][] = [
    ["overview", tr("Visão geral", "Overview")],
    ["map", tr("Mapa e espaço", "Map & space")],
    ["sensors", tr("Sensores & IMU", "Sensors & IMU")],
    ["vision", tr("Câmera e visão", "Camera & vision")],
    ["control", tr("Operação", "Operation")],
  ];

  const isRunning = (real ? link && (busy || !!data?.busy) : fase === "explorando");
  const statusOnline = real ? link : true;
  const frontCm = data?.us.frente.estado === "ok" ? data?.us.frente.cm : null;
  const frontColor =
    frontCm == null
      ? undefined
      : frontCm <= 18
        ? "#e68875"
        : frontCm <= 45
          ? "#f0c875"
          : "#79dec9";

  const missionSteps = [
    { id: "idle", label: tr("Espera", "Standby") },
    { id: "explorando", label: tr("Exploração", "Exploring") },
    { id: "alvo", label: tr("Alvo", "Target") },
    { id: "concluido", label: tr("Final", "Done") },
  ];
  const missionStepIndex =
    fase === "done" || fase === "entregue" || fase === "sem_passagens" || fase === "limite_exploracao"
      ? 3
      : data?.cube || cuboEstimado
        ? 2
        : fase === "explorando" || fase === "search"
          ? 1
          : 0;

  function toggleCamera() {
    setCameraLoaded(false);
    setVisionError("");
    setCameraNonce(Date.now());
    setCameraOn((on) => !on);
  }

  const mapa = (
    <Arena
      data={data}
      lang={lang}
      cube={cuboEstimado ?? data?.cube ?? null}
      cubeEstimated={cuboEstimado !== null || !real}
      cubeLabel={
        cuboEstimado
          ? tr("Cubo · estimativa", "Cube · estimate")
          : undefined
      }
    />
  );

  const cameraPanel = (horizontal = false) => (
    <div className={`visionPanelWrap${horizontal ? " isHorizontal" : ""}`}>
      <div className="cameraView">
        <i className="hudReticle tl" aria-hidden="true" />
        <i className="hudReticle tr" aria-hidden="true" />
        <i className="hudReticle bl" aria-hidden="true" />
        <i className="hudReticle br" aria-hidden="true" />
        {cameraOn ? (
          <>
            <img
              key={cameraNonce}
              src={streamUrl}
              alt={tr(
                "Vídeo anotado pela visão no notebook",
                "Video annotated by notebook vision",
              )}
              onLoad={() => {
                setCameraLoaded(true);
                setVisionError("");
              }}
              onError={() => {
                setCameraLoaded(false);
                setVisionError("stream");
              }}
            />
            {!cameraLoaded && !visionState?.pronto && (
              <div className="cameraOverlay" role="status">
                {visionMessage}
              </div>
            )}
          </>
        ) : (
          <div className="cameraOverlay">
            <div className="cameraIdleContent">
              <span className="cameraIdleIcon" aria-hidden="true">◎</span>
              <p>
                {real
                  ? tr(
                      "Ative a câmera para receber vídeo MJPEG e detecções YOLO do notebook.",
                      "Enable camera to receive MJPEG video and YOLO detections from the notebook.",
                    )
                  : tr(
                      "Câmera real disponível no modo Raspberry Pi. Na simulação, o alvo é geométrico.",
                      "Live camera is available in Raspberry Pi mode. In simulation, targets are geometric.",
                    )}
              </p>
            </div>
          </div>
        )}
        <div className="cameraHud">
          <span className={`camLiveTag${cameraOn ? " on" : ""}`}>
            {cameraOn ? tr("AO VIVO", "LIVE") : tr("INATIVA", "OFF")}
          </span>
          <span>{visionState?.modelo ?? "best.pt"}</span>
          <span>{fmt(visionState?.fps_camera, 1)} FPS</span>
          <span>{fmt(visionState?.fps_deteccao, 1)} YOLO</span>
        </div>
      </div>

      <div className="visionSidebar">
        <div className="cameraTools">
          <label>
            {tr("Servidor de visão (notebook)", "Vision server (notebook)")}
            <input
              type="url"
              inputMode="url"
              spellCheck={false}
              autoComplete="off"
              value={vision}
              placeholder="http://localhost:8090"
              onChange={(e) => {
                setVision(e.target.value);
                setCameraLoaded(false);
                setCameraNonce(Date.now());
              }}
            />
          </label>
          <motion.button
            whileTap={{ scale: 0.97 }}
            type="button"
            className={cameraOn ? "dashBtn" : "dashBtn primary"}
            disabled={!real}
            onClick={toggleCamera}
          >
            {cameraOn
              ? tr("Desligar câmera", "Stop camera")
              : tr("Ativar câmera", "Start camera")}
          </motion.button>
          <small>
            {tr(
              "Pi: câmera :8000 · Notebook: YOLO :8090",
              "Pi: camera :8000 · Notebook: YOLO :8090",
            )}
          </small>
        </div>

        {visionError && (
          <p className="dashboardNotice error" role="alert">
            {visionMessage}
          </p>
        )}

        <div className="visionConfigBlock">
          <div className="visionConfigHead">
            <span className="visionSubLabel">
              {tr("Ajustes do YOLO (ao vivo)", "YOLO settings (live)")}
            </span>
            {visionCfgStatus && (
              <small
                className={`visionCfgTag${visionCfgStatus === "error" ? " isError" : ""}`}
              >
                {visionCfgStatus === "saving"
                  ? tr("aplicando…", "applying…")
                  : visionCfgStatus === "saved"
                    ? tr("aplicado", "applied")
                    : tr("servidor offline", "server offline")}
              </small>
            )}
          </div>

          <label className="visionSliderField">
            <div className="visionSliderTop">
              <span>{tr("Confiança mínima", "Min confidence")}</span>
              <strong>{Math.round(visionConfig.conf * 100)}%</strong>
            </div>
            <input
              type="range"
              min={5}
              max={99}
              step={1}
              disabled={!real}
              value={Math.round(visionConfig.conf * 100)}
              onChange={(e) =>
                applyVisionConfig({ conf: Number(e.target.value) / 100 }, 150)
              }
            />
          </label>

          <div className="visionControlRow">
            <span>{tr("Formas detectadas", "Detected shapes")}</span>
            <div className="visionPillGroup" role="group">
              {(
                [
                  ["cubo", tr("Cubo", "Cube")],
                  ["esfera", tr("Esfera", "Sphere")],
                  ["cilindro", tr("Cilindro", "Cylinder")],
                ] as const
              ).map(([shape, label]) => {
                const active = visionConfig.formas.includes(shape);
                return (
                  <button
                    key={shape}
                    type="button"
                    disabled={!real}
                    aria-pressed={active}
                    onClick={() => {
                      const next = active
                        ? visionConfig.formas.filter((item) => item !== shape)
                        : [...visionConfig.formas, shape];
                      if (!next.length) return;
                      applyVisionConfig({ formas: next });
                    }}
                  >
                    {label}
                  </button>
                );
              })}
            </div>
          </div>

          <div className="visionControlRow">
            <span>{tr("Resolução (imgsz)", "Resolution (imgsz)")}</span>
            <div className="visionPillGroup" role="group">
              {[320, 416, 640].map((sz) => (
                <button
                  key={sz}
                  type="button"
                  disabled={!real}
                  aria-pressed={visionConfig.imgsz === sz}
                  onClick={() => applyVisionConfig({ imgsz: sz })}
                >
                  {sz}
                </button>
              ))}
            </div>
          </div>

          <div className="visionControlRow">
            <span>{tr("Limite YOLO", "YOLO cap")}</span>
            <div className="visionPillGroup" role="group">
              {(
                [
                  [3, "3 FPS"],
                  [5, "5 FPS"],
                  [8, "8 FPS"],
                  [15, "15 FPS"],
                  [0, tr("Livre", "Max")],
                ] as const
              ).map(([fps, label]) => (
                <button
                  key={fps}
                  type="button"
                  disabled={!real}
                  aria-pressed={visionConfig.fps_deteccao === fps}
                  onClick={() => applyVisionConfig({ fps_deteccao: fps })}
                >
                  {label}
                </button>
              ))}
            </div>
          </div>

          <div className="visionControlRow">
            <span>{tr("Orientação", "Orientation")}</span>
            <div className="visionPillGroup" role="group">
              {(
                [
                  ["none", tr("Normal", "Normal")],
                  ["180", "180°"],
                  ["h", tr("Esp. H", "Flip H")],
                  ["v", tr("Esp. V", "Flip V")],
                ] as const
              ).map(([modeFlip, label]) => (
                <button
                  key={modeFlip}
                  type="button"
                  disabled={!real}
                  aria-pressed={visionConfig.flip === modeFlip}
                  onClick={() => applyVisionConfig({ flip: modeFlip })}
                >
                  {label}
                </button>
              ))}
            </div>
          </div>
        </div>

        <div className="visionDetectionsBlock">
          <span className="visionSubLabel">
            {tr("Detecções 2D no quadro", "2D detections in frame")}
          </span>
          <div className="cameraDetectionsList">
            {visionDetections.length ? (
              visionDetections.map((item, index) => {
                const conf = Math.round(item.confianca * 100);
                return (
                  <div className="detectionChip" key={item.forma + index}>
                    <div className="detectionChipTop">
                      <b>{item.forma}</b>
                      <span>{conf}%</span>
                    </div>
                    <div className="detectionBar">
                      <motion.i
                        initial={{ width: 0 }}
                        animate={{ width: `${conf}%` }}
                        transition={{ duration: 0.3 }}
                      />
                    </div>
                  </div>
                );
              })
            ) : (
              <>
                <p className="visionEmptyNote">
                  {tr(
                    "Nenhum objeto detectado no quadro atual.",
                    "No object detected in current frame.",
                  )}
                </p>
                {visionCandidates.length > 0 && (
                  <p className="visionCandidatesNote">
                    {tr("Abaixo do limiar:", "Below threshold:")}{" "}
                    {visionCandidates
                      .map((c) => `${c.forma} ${Math.round(c.confianca * 100)}%`)
                      .join(" · ")}
                  </p>
                )}
              </>
            )}
          </div>
          <p className="instrumentNote">
            {tr(
              "Classes e confiança são observações 2D — não fornecem profundidade 3D direta.",
              "Classes and confidence are 2D observations — not direct 3D depth.",
            )}
          </p>
        </div>
      </div>
    </div>
  );

  const operacao = (
    <div className="operationDeck">
      {/* Mode segmented selector */}
      <div className="modeSelector" role="group" aria-label={tr("Modo de operação", "Operating mode")}>
        {modes.map((item) => {
          const active = currentModeValue === item;
          return (
            <button
              key={item}
              type="button"
              disabled={locked}
              aria-pressed={active}
              onClick={() =>
                void send(
                  item === "assistido" && !data?.exploracao
                    ? "tabuleiro"
                    : item,
                )
              }
            >
              {active && (
                <motion.span
                  layoutId="operation-mode-pill"
                  className="modeSelectorPill"
                  transition={{ type: "spring", stiffness: 380, damping: 32 }}
                />
              )}
              {translate(item)}
            </button>
          );
        })}
      </div>

      {boardMode && data?.tabuleiro ? (
        <BoardControls
          board={data.tabuleiro}
          locked={locked}
          estimatedPickup={
            cuboEstimado ? data.tabuleiro.casa_eco_frontal : null
          }
          send={send}
          tr={tr}
          translate={translate}
        />
      ) : mission ? (
        <div className="missionPanel">
          <div className="missionStatusHeader">
            <span className={`missionPulseDot${fase === "explorando" ? " active" : ""}`} />
            <strong role="status">{translate(fase)}</strong>
          </div>
          <ol className="missionStepper" aria-label={tr("Etapas da missão", "Mission stages")}>
            {missionSteps.map((st, idx) => (
              <li
                key={st.id}
                className={
                  idx < missionStepIndex
                    ? "done"
                    : idx === missionStepIndex
                      ? "active"
                      : undefined
                }
              >
                <span className="stepBar" />
                <span>{st.label}</span>
              </li>
            ))}
          </ol>
          <p className="dashboardMuted">
            {tr(
              "Cada exploração inicia em (0,0) com mapa limpo. Células livres e obstáculos surgem conforme o AGV avança.",
              "Each exploration starts at (0,0) with a clean map. Free cells and obstacles appear as the AGV advances.",
            )}
          </p>
          {real && !data?.exploracao?.pronto && (
            <p className="dashboardNotice">
              {tr(
                "Calibre o encoder e o raio do chassi em config/agv.json.",
                "Calibrate the encoder and chassis radius in config/agv.json.",
              )}
            </p>
          )}
          <div className="dashboardActions">
            <motion.button
              whileTap={{ scale: 0.97 }}
              type="button"
              className="dashBtn primary"
              disabled={
                locked ||
                fase === "explorando" ||
                (real && !data?.exploracao?.pronto)
              }
              onClick={() => void send("start")}
            >
              {tr("Iniciar exploração", "Start exploration")}
            </motion.button>
            <motion.button
              whileTap={{ scale: 0.97 }}
              type="button"
              className="dashBtn danger"
              disabled={!link && real}
              onClick={() => void send("stop")}
            >
              {tr("Parar", "Stop")}
            </motion.button>
          </div>
        </div>
      ) : (
        <div className="manualPanel">
          <div className="keyHintBar">
            <span>
              <kbd>W</kbd><kbd>A</kbd><kbd>S</kbd><kbd>D</kbd> {tr("mover", "drive")}
            </span>
            <span>
              <kbd>Q</kbd><kbd>E</kbd> {tr("garra", "claw")}
            </span>
          </div>

          <div className="tactileDpad">
            <motion.button
              whileTap={{ scale: 0.94 }}
              type="button"
              className={`padBtn pad-w${activeKey === "w" ? " isKeyActive" : ""}`}
              aria-label={tr("Frente", "Forward")}
              aria-keyshortcuts="W"
              disabled={locked}
              onClick={() => void send("w")}
            >
              <span>↑</span>
              <small>W</small>
            </motion.button>

            <motion.button
              whileTap={{ scale: 0.94 }}
              type="button"
              className={`padBtn pad-a${activeKey === "a" ? " isKeyActive" : ""}`}
              aria-label={tr("Esquerda", "Left")}
              aria-keyshortcuts="A"
              disabled={locked}
              onClick={() => void send("a")}
            >
              <span>←</span>
              <small>A</small>
            </motion.button>

            <motion.button
              whileTap={{ scale: 0.94 }}
              type="button"
              className="padBtn pad-stop"
              aria-label={tr("Parar motores", "Stop motors")}
              disabled={!link && real}
              onClick={() => void send("stop")}
            >
              <span>■</span>
              <small>STOP</small>
            </motion.button>

            <motion.button
              whileTap={{ scale: 0.94 }}
              type="button"
              className={`padBtn pad-d${activeKey === "d" ? " isKeyActive" : ""}`}
              aria-label={tr("Direita", "Right")}
              aria-keyshortcuts="D"
              disabled={locked}
              onClick={() => void send("d")}
            >
              <span>→</span>
              <small>D</small>
            </motion.button>

            <motion.button
              whileTap={{ scale: 0.94 }}
              type="button"
              className={`padBtn pad-s${activeKey === "s" ? " isKeyActive" : ""}`}
              aria-label={tr("Ré", "Reverse")}
              aria-keyshortcuts="S"
              disabled={locked}
              onClick={() => void send("s")}
            >
              <span>↓</span>
              <small>S</small>
            </motion.button>
          </div>

          <div className="clawActionRow">
            <motion.button
              whileTap={{ scale: 0.97 }}
              type="button"
              className={`dashBtn${activeKey === "q" ? " isKeyActive" : ""}`}
              aria-keyshortcuts="Q"
              disabled={locked}
              onClick={() => void send("abrir")}
            >
              {tr("Abrir garra", "Open claw")} <kbd>Q</kbd>
            </motion.button>
            <motion.button
              whileTap={{ scale: 0.97 }}
              type="button"
              className={`dashBtn primary${activeKey === "e" ? " isKeyActive" : ""}`}
              aria-keyshortcuts="E"
              disabled={locked}
              onClick={() => void send("fechar")}
            >
              {tr("Fechar garra", "Close claw")} <kbd>E</kbd>
            </motion.button>
            <motion.button
              whileTap={{ scale: 0.97 }}
              type="button"
              className="dashBtn"
              disabled={locked}
              onClick={() => void send("soltar")}
            >
              {tr("Soltar", "Release")}
            </motion.button>
          </div>
        </div>
      )}

      {real && mode === "manual" && (
        <p className="dashboardNotice error">
          {tr(
            "Manual executa passos sem a proteção dos ultrassons. Chassi suspenso no primeiro teste.",
            "Manual steps bypass ultrasonic protection. Keep chassis lifted for the first test.",
          )}
        </p>
      )}

      {(data?.message || error) && (
        <p className="dashboardNotice error" role="alert">
          {error || translate(data?.message ?? "")}
        </p>
      )}

      <div className="operationFooterMeta">
        <div>
          <span>{tr("Garra", "Claw")}</span>
          <strong>{data ? translate(data.claw) : "—"}</strong>
        </div>
        <div>
          <span>{tr("Rumo", "Heading")}</span>
          <strong>{data?.pose ? `${fmt(data.pose[2], 0)}°` : "—"}</strong>
        </div>
        <div>
          <span>{tr("Encoder", "Encoder")}</span>
          <strong>{fmt(data?.ticks)}</strong>
        </div>
      </div>
    </div>
  );

  const telemetriaTabela = (
    <dl className="dashboardTelemetry">
      <div>
        <dt>{tr("Encoder", "Encoder")}</dt>
        <dd>{fmt(data?.ticks)}</dd>
        <small>{tr("pulsos totais", "total pulses")}</small>
      </div>
      <div>
        <dt>{tr("Giro Z", "Yaw rate")}</dt>
        <dd>{fmt(data?.imu?.giro_graus_s ? data.imu.giro_graus_s[2] : data?.gyro, 1)}°/s</dd>
        <small>MPU-6050</small>
      </div>
      <div>
        <dt>{tr("Garra", "Claw")}</dt>
        <dd className="word">{data ? translate(data.claw) : "—"}</dd>
        <small>{tr("posição servo", "servo state")}</small>
      </div>
      <div>
        <dt>PWM L</dt>
        <dd>{fmt(data?.power?.esquerda, 0)}%</dd>
        <small>
          {tr("nominal", "nominal")} {fmt(data?.power?.nominal, 0)}%
        </small>
      </div>
      <div>
        <dt>PWM R</dt>
        <dd>{fmt(data?.power?.direita, 0)}%</dd>
        <small>{tr("com direção", "signed")}</small>
      </div>
      <div>
        <dt>{tr("Células", "Cells")}</dt>
        <dd>{(data?.free.length ?? 0) + (data?.walls.length ?? 0)}</dd>
        <small>
          {data?.walls.length ?? 0} {tr("obstáculos", "obstacles")}
        </small>
      </div>
    </dl>
  );

  return (
    <MotionConfig reducedMotion="user">
      <main className="console pageWidth dashboardShell">
        {/* Editorial Minimalist Header */}
        <motion.header
          className="dashboardTop"
          initial={{ opacity: 0, y: 12 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.45, ease: EASE_FLUID }}
        >
          <div>
            <p className="eyebrow">
              <i aria-hidden="true" />
              {tr("Estação de telemetria", "Telemetry station")}
            </p>
            <h1>
              {demo ? (
                <>
                  {tr("Simulação", "Mission")}{" "}
                  <em>{tr("de missão.", "simulation.")}</em>
                </>
              ) : (
                <>
                  {tr("Central", "AgilV")}{" "}
                  <em>{tr("do AgilV.", "control.")}</em>
                </>
              )}
            </h1>
          </div>

          <div className="dashboardTopRight">
            <div className={`statusBeaconPill${statusOnline ? " online" : ""}`}>
              <span className={`liveDot${statusOnline ? " on" : ""}`} />
              <span>
                {demo
                  ? tr("AMBIENTE VIRTUAL", "VIRTUAL ENVIRONMENT")
                  : real
                    ? link
                      ? tr("PI CONECTADO · 400MS", "PI CONNECTED · 400MS")
                      : tr("PI OFFLINE", "PI OFFLINE")
                    : tr("SIMULADOR ATIVO · 2.5HZ", "SIMULATOR ACTIVE · 2.5HZ")}
              </span>
            </div>

            {isRunning && (
              <motion.button
                initial={{ opacity: 0, scale: 0.92 }}
                animate={{ opacity: 1, scale: 1 }}
                whileTap={{ scale: 0.96 }}
                type="button"
                className="emergencyStopPill"
                onClick={() => void send("stop")}
              >
                <span aria-hidden="true">■</span>
                {tr("Parada imediata", "Emergency stop")}
              </motion.button>
            )}
          </div>
        </motion.header>

        {/* Precision Control Toolbar */}
        <motion.div
          className="dashboardToolbar"
          initial={{ opacity: 0, y: 10 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.45, delay: 0.05, ease: EASE_FLUID }}
        >
          <div className="sourceSegmentWrap">
            <span className="toolbarLabel">
              {tr("Fonte de telemetria", "Telemetry source")}
            </span>
            <div className="sourceSegment" role="group" aria-label={tr("Fonte de telemetria", "Telemetry source")}>
              {(
                [
                  ["sim", tr("Simulador local", "Local simulator")],
                  ["pi", "Raspberry Pi"],
                ] as const
              ).map(([id, label]) => (
                <button
                  key={id}
                  type="button"
                  aria-pressed={source === id}
                  onClick={() => changeSource(id)}
                >
                  {source === id && (
                    <motion.span
                      layoutId="source-switch-pill"
                      className="sourceSegmentPill"
                      transition={{ type: "spring", stiffness: 380, damping: 32 }}
                    />
                  )}
                  {label}
                </button>
              ))}
            </div>
          </div>

          <div className="dashboardToolbarActions">
            <a href="/docs/">{tr("Documentação", "Documentation")} ↗</a>
            {!demo && <a href="/setup/">{tr("Setup do Pi", "Pi setup")} ↗</a>}
          </div>
        </motion.div>

        {/* Smooth Expandable Raspberry Pi Connection Config */}
        <AnimatePresence initial={false}>
          {real && (
            <motion.section
              key="pi-connection"
              className="dashboardCard dashboardConnection"
              aria-label={tr("Conexão com o Pi", "Pi connection")}
              initial={{ opacity: 0, height: 0, marginBottom: 0 }}
              animate={{ opacity: 1, height: "auto", marginBottom: 18 }}
              exit={{ opacity: 0, height: 0, marginBottom: 0 }}
              transition={{ duration: 0.32, ease: EASE_FLUID }}
              style={{ overflow: "hidden" }}
            >
              <label>
                {tr("Servidor do Raspberry Pi", "Raspberry Pi server")}
                <input
                  className="serverInput"
                  type="url"
                  inputMode="url"
                  spellCheck={false}
                  autoComplete="off"
                  value={server}
                  placeholder="http://IP_DO_PI:8080"
                  onChange={(e) => setServer(e.target.value)}
                />
              </label>
              <label>
                {tr("Taxa de polling", "Polling rate")}
                <input
                  value="400 ms"
                  readOnly
                  aria-label={tr(
                    "Intervalo de atualização da telemetria",
                    "Telemetry refresh interval",
                  )}
                />
              </label>
              <div className="connectionMetaCol">
                <p className="dashboardConnectionStatus" role="status">
                  <span className={`liveDot${link ? " on" : ""}`} />
                  {connectionMessage}
                </p>
                <p className="connectionHint">
                  {tr(
                    "Comandos via rede local. Telemetria ativa é obrigatória para liberar movimento.",
                    "Local network commands. Live telemetry is required before enabling motion.",
                  )}
                </p>
              </div>
            </motion.section>
          )}
        </AnimatePresence>

        {/* 5-Cell Precision KPI Telemetry Ribbon */}
        <motion.div
          className="dashboardSummary"
          initial={{ opacity: 0, y: 10 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.45, delay: 0.08, ease: EASE_FLUID }}
        >
          <div className="dashboardMetric">
            <span>{tr("Estado", "Status")}</span>
            <strong className="metricWithDot">
              <i className={`liveDot${statusOnline ? " on" : ""}`} />
              {statusOnline
                ? isRunning
                  ? tr("Em execução", "Running")
                  : tr("Pronto", "Ready")
                : tr("Offline", "Offline")}
            </strong>
            <small>{mode ? translate(mode) : "—"}</small>
          </div>

          <div className="dashboardMetric">
            <span>{tr("Pose X / Y / θ", "Pose X / Y / θ")}</span>
            <strong>
              {data?.pose
                ? `${fmt(data.pose[0], 0)} · ${fmt(data.pose[1], 0)}`
                : "—"}
              {data?.pose && <small className="metricUnit"> {fmt(data.pose[2], 0)}°</small>}
            </strong>
            <small>
              cm ·{" "}
              {data?.pose
                ? tr("odometria local", "local odometry")
                : tr("não calibrada", "uncalibrated")}
            </small>
          </div>

          <div className="dashboardMetric">
            <span>{tr("Ultrassom frontal", "Front ultrasonic")}</span>
            <strong style={{ color: frontColor }}>
              {fmt(data?.us.frente.cm, 0)}
              <small className="metricUnit"> cm</small>
            </strong>
            <small>{data?.us.frente.estado ?? tr("sem dados", "no data")}</small>
          </div>

          <div className="dashboardMetric">
            <span>MPU-6050 · ωz</span>
            <strong>
              {fmt(
                data?.imu?.giro_graus_s ? data.imu.giro_graus_s[2] : data?.gyro,
                1,
              )}
              <small className="metricUnit"> °/s</small>
            </strong>
            <small>
              {data?.imu?.temperatura_c != null
                ? `${fmt(data.imu.temperatura_c, 1)} °C · 6-DOF`
                : tr("giroscópio Z", "Z gyroscope")}
            </small>
          </div>

          <div className="dashboardMetric">
            <span>{tr("Mapa espacial", "Spatial map")}</span>
            <strong>
              {(data?.free.length ?? 0) + (data?.walls.length ?? 0)}
              <small className="metricUnit"> {tr("cél", "cells")}</small>
            </strong>
            <small>
              {data?.walls.length ?? 0} {tr("obstáculos", "obstacles")} ·{" "}
              {translate(
                boardMode
                  ? data?.tabuleiro?.fase ?? "pronto"
                  : mission
                    ? fase
                    : "idle",
              )}
            </small>
          </div>
        </motion.div>

        {/* Spring-Animated Navigation Tabs */}
        <nav
          className="dashboardTabs"
          aria-label={tr("Áreas do painel", "Dashboard areas")}
        >
          {tabs.map(([id, label]) => {
            const selected = activeTab === id;
            return (
              <button
                key={id}
                type="button"
                aria-pressed={selected}
                aria-selected={selected}
                onClick={() => setActiveTab(id)}
              >
                {selected && (
                  <motion.span
                    layoutId="dashboard-tab-pill"
                    className="dashboardTabPill"
                    transition={{ type: "spring", stiffness: 380, damping: 32 }}
                  />
                )}
                <span>{label}</span>
              </button>
            );
          })}
        </nav>

        {/* Main Bento Grid Content with Smooth Tab Transition */}
        <motion.div
          key={activeTab}
          className={`dashboardGrid tab-${activeTab}`}
          initial={{ opacity: 0, y: 10 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.28, ease: EASE_FLUID }}
        >
            {activeTab === "overview" && (
              <>
                {/* Row 1: 3D Tactical Map (8 cols) + Operation Deck (4 cols) */}
                <section className="dashboardCard span8 dashboardMapCard">
                  {mapa}
                  {real && (
                    <p className="instrumentNote">
                      {cuboEstimado
                        ? tr(
                            "Cubo desenhado como estimativa: câmera centralizada + ultrassom frontal + pose.",
                            "Cube drawn as estimate: centered camera + front ultrasonic + pose.",
                          )
                        : tr(
                            "A câmera não fornece distância. O cubo físico só aparece quando a estimativa combinada é válida.",
                            "Camera does not provide distance. Physical cube appears only when combined estimate is valid.",
                          )}
                    </p>
                  )}
                </section>

                <section className="dashboardCard span4 dashboardStatusCard">
                  <div className="dashboardCardHead">
                    <div>
                      <h2>{tr("Comando & missão", "Command & mission")}</h2>
                      <p>
                        {tr(
                          "Controle manual, exploração autônoma e garra.",
                          "Manual drive, autonomous exploration and claw.",
                        )}
                      </p>
                    </div>
                  </div>
                  {operacao}
                </section>

                {/* Row 2: Dedicated Sensor Instruments (5 + 4 + 3 = 12 cols) */}
                <section className="dashboardCard span5">
                  <Mpu6050Visualizer
                    data={data}
                    history={history}
                    lang={lang}
                    real={real}
                  />
                </section>

                <section className="dashboardCard span4">
                  <UltrasonicRadar
                    data={data}
                    history={history}
                    lang={lang}
                  />
                </section>

                <section className="dashboardCard span3">
                  <DrivetrainTelemetry data={data} lang={lang} />
                </section>

                {/* Row 3: Visual Perception Full Width Horizontal Card */}
                <section className="dashboardCard span12 dashboardVisionCard">
                  <div className="dashboardCardHead">
                    <div>
                      <h2>{tr("Percepção visual · YOLO", "Visual perception · YOLO")}</h2>
                      <p>
                        {tr(
                          "Stream MJPEG anotado e detecções 2D processadas localmente no notebook.",
                          "Annotated MJPEG stream and 2D detections processed locally on the notebook.",
                        )}
                      </p>
                    </div>
                    <small>{visionState?.modelo ?? "best.pt"}</small>
                  </div>
                  {cameraPanel(true)}
                </section>
              </>
            )}

            {activeTab === "map" && (
              <>
                <section className="dashboardCard span12 dashboardMapCard">
                  <div className="dashboardCardHead">
                    <div>
                      <h2>{tr("Espaço descoberto", "Discovered space")}</h2>
                      <p>
                        {tr(
                          "Gêmeo 3D CAD, planta ortogonal 2D e vista dividida compartilham o mesmo frame de telemetria.",
                          "3D CAD twin, 2D orthogonal plan and split view share the exact same telemetry frame.",
                        )}
                      </p>
                    </div>
                    <small>15 cm / {tr("célula", "cell")}</small>
                  </div>
                  {mapa}
                </section>

                <section className="dashboardCard span6">
                  <div className="dashboardCardHead">
                    <div>
                      <h2>{tr("Qualidade da pose & odometria", "Pose quality & odometry")}</h2>
                      <p>
                        {tr(
                          "Grade relativa à origem (0,0), sem correção global de deriva.",
                          "Origin-relative grid (0,0), without global drift correction.",
                        )}
                      </p>
                    </div>
                  </div>
                  {telemetriaTabela}
                </section>

                <section className="dashboardCard span6">
                  <div className="dashboardCardHead">
                    <div>
                      <h2>{tr("Resumo espacial", "Spatial breakdown")}</h2>
                      <p>
                        {tr(
                          "Cobertura atual de células e estatísticas do trajeto.",
                          "Current cell coverage and trajectory statistics.",
                        )}
                      </p>
                    </div>
                  </div>
                  <ul className="dashboardList">
                    <li>
                      <span>{tr("Células livres observadas", "Observed free cells")}</span>
                      <strong>{data?.free.length ?? 0}</strong>
                    </li>
                    <li>
                      <span>{tr("Obstáculos observados", "Observed obstacles")}</span>
                      <strong>{data?.walls.length ?? 0}</strong>
                    </li>
                    <li>
                      <span>{tr("Pontos no trajeto", "Trail waypoints")}</span>
                      <strong>{data?.path.length ?? 0}</strong>
                    </li>
                    <li>
                      <span>{tr("Estado do objetivo", "Target status")}</span>
                      <strong>
                        {cuboEstimado || data?.cube
                          ? tr("localizado", "located")
                          : tr("não localizado", "not located")}
                      </strong>
                    </li>
                  </ul>
                </section>
              </>
            )}

            {activeTab === "sensors" && (
              <>
                <section className="dashboardCard span7">
                  <Mpu6050Visualizer
                    data={data}
                    history={history}
                    lang={lang}
                    real={real}
                    expanded
                  />
                </section>

                <section className="dashboardCard span5">
                  <UltrasonicRadar
                    data={data}
                    history={history}
                    lang={lang}
                    expanded
                  />
                </section>

                <section className="dashboardCard span5">
                  <DrivetrainTelemetry data={data} lang={lang} expanded />
                </section>

                <section className="dashboardCard span7">
                  <div className="dashboardCardHead">
                    <div>
                      <h2>{tr("Telemetria consolidada", "Consolidated telemetry")}</h2>
                      <p>
                        {tr(
                          "Leituras brutas de atuadores, encoder e ocupação do frame atual.",
                          "Raw actuator, encoder and occupancy readings from the current frame.",
                        )}
                      </p>
                    </div>
                    <small>{real ? "RASPBERRY PI" : "SIMULADOR"}</small>
                  </div>
                  {telemetriaTabela}
                  <p className="instrumentNote">
                    {real
                      ? tr(
                          "Leituras reais do Raspberry Pi. Sensores ausentes ou vencidos permanecem em aberto e nunca são preenchidos com valores simulados.",
                          "Live Raspberry Pi readings. Missing or stale sensors stay blank and are never backfilled with simulated values.",
                        )
                      : tr(
                          "Ambiente de simulação local: aceleração, giro 6-DOF e ecos ultrassônicos são gerados pelo modelo cinemático da arena virtual.",
                          "Local simulation environment: acceleration, 6-DOF gyro and ultrasonic echoes are synthesized by the virtual arena model.",
                        )}
                  </p>
                </section>
              </>
            )}

            {activeTab === "vision" && (
              <>
                <section className="dashboardCard span12 dashboardVisionCard">
                  <div className="dashboardCardHead">
                    <div>
                      <h2>{tr("Visão computacional", "Computer vision")}</h2>
                      <p>
                        {tr(
                          "Captura e inferência YOLO locais processadas no notebook.",
                          "Local capture and YOLO inference running on the notebook.",
                        )}
                      </p>
                    </div>
                    <small>{visionState?.modelo ?? "best.pt"}</small>
                  </div>
                  {cameraPanel(true)}
                </section>

                <section className="dashboardCard span12">
                  <div className="dashboardCardHead">
                    <div>
                      <h2>{tr("Fusão de estimativa do cubo", "Cube estimate fusion")}</h2>
                      <p>
                        {tr(
                          "Critérios operacionais para projetar o alvo no mapa espacial.",
                          "Operational requirements to project the target onto the spatial map.",
                        )}
                      </p>
                    </div>
                  </div>
                  <div className="dashboardNotice">
                    {real
                      ? tr(
                          "Requisitos: cubo centralizado (erro ≤ 0,15), detecção ≤ 1,5 s, ultrassom frontal válido ≤ 0,45 s, pose calibrada e garra aberta. Projeção ao longo do eixo frontal em grade de 15 cm.",
                          "Requirements: centered cube (error ≤ 0.15), detection ≤ 1.5 s, valid front ultrasonic ≤ 0.45 s, calibrated pose and open claw. Projected along the front axis onto the 15 cm grid.",
                        )
                      : tr(
                          "Na simulação, a posição do cubo é geométrica e revelada após observação virtual frontal — não corresponde a uma inferência YOLO real.",
                          "In simulation, cube position is geometric and revealed after virtual frontal line-of-sight — it is not live YOLO inference.",
                        )}
                  </div>
                </section>
              </>
            )}

            {activeTab === "control" && (
              <>
                <section className="dashboardCard span5">
                  <div className="dashboardCardHead">
                    <div>
                      <h2>{tr("Controle do veículo", "Vehicle control")}</h2>
                      <p>
                        {tr(
                          "Passos discretos, acionamento da garra e parada explícita.",
                          "Discrete steps, claw actuation and explicit stop.",
                        )}
                      </p>
                    </div>
                  </div>
                  {operacao}
                </section>

                <section className="dashboardCard span4">
                  <DrivetrainTelemetry data={data} lang={lang} expanded />
                </section>

                <section className="dashboardCard span3">
                  <UltrasonicRadar data={data} history={history} lang={lang} />
                </section>

                <section className="dashboardCard span12">
                  <div className="dashboardCardHead">
                    <div>
                      <h2>{tr("Telemetria detalhada", "Detailed telemetry")}</h2>
                    </div>
                  </div>
                  {telemetriaTabela}
                </section>
              </>
            )}
          </motion.div>

        {/* Minimalist Safety Disclaimer Strip */}
        <footer className="dashboardSafetyStrip">
          <span className="safetyBadge">
            {tr("SEGURANÇA & LIMITES", "SAFETY & LIMITS")}
          </span>
          <p>
            {tr(
              "Protótipo em desenvolvimento. Mantenha o chassi suspenso nos testes iniciais com corte de motores acessível. Nunca ligue ECHO de 5 V diretamente ao GPIO. Ultrassom não mede altura nem volume.",
              "Prototype under development. Keep chassis lifted during initial tests with an accessible motor cutoff. Never wire 5 V ECHO directly to GPIO. Ultrasonic sensing does not measure height or volume.",
            )}
          </p>
        </footer>
      </main>
    </MotionConfig>
  );
}
