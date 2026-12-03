"use client";
import { useCallback, useEffect, useRef, useState, type MouseEvent, type PointerEvent, type KeyboardEvent as ReactKeyboardEvent } from "react";
import { AnimatePresence, MotionConfig, motion } from "framer-motion";
import "./dashboard.css";
import { Arena, type DistanceTelemetry } from "./Arena";
import { BoardControls } from "./BoardControls";
import { DrivetrainTelemetry } from "./dashboard/DrivetrainTelemetry";
import {
  Mpu6050Visualizer,
  type TelemetrySample,
} from "./dashboard/Mpu6050Visualizer";
import { UltrasonicRadar } from "./dashboard/UltrasonicRadar";
import { Simulation, type Frame, type Lang, type Mode } from "./simulation";

type DriveKey = "w" | "a" | "s" | "d";

const driveKeys = new Set<DriveKey>(["w", "a", "s", "d"]);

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

function raspberryCameraBase(server: string) {
  try {
    const { hostname } = new URL(apiUrl(server, "/"));
    return `http://${hostname}:8000`;
  } catch {
    return "http://agilz.local:8000";
  }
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

type VisionState = {
  pronto?: boolean;
  erro?: string | null;
  modelo?: string;
  conf?: number;
  somente_cubo?: boolean;
  timestamp?: number;
  idade_s?: number | null;
  largura?: number;
  altura?: number;
  fps_camera?: number;
  fps_deteccao?: number;
  deteccoes?: VisionDetection[];
  pistas?: VisionDetection[];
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
type CameraMode = "yolo" | "fpv";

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
  const [visionConfPct, setVisionConfPct] = useState(70);
  const [cameraMode, setCameraMode] = useState<CameraMode>("yolo");
  const [cameraOn, setCameraOn] = useState(false);
  const [cameraLoaded, setCameraLoaded] = useState(false);
  const [cameraNonce, setCameraNonce] = useState(0);
  const [visionState, setVisionState] = useState<VisionState | null>(null);
  const [visionError, setVisionError] = useState("");
  const [activeKey, setActiveKey] = useState<string | null>(null);
  const [heldDrive, setHeldDrive] = useState<DriveKey | null>(null);
  const [calOpen, setCalOpen] = useState(false);
  const [encCalOpen, setEncCalOpen] = useState(false);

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
  const [distanceInfo, setDistanceInfo] = useState<DistanceTelemetry | null>({
    traveledCm: 0,
    straightCm: 0,
    originCm: [0, 0],
    deltaTicks: 0,
    cmPerPulse: 1.25,
    zeroed: false,
  });
  const [link, setLink] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [activeTab, setActiveTab] = useState<TabId>("overview");

  const req = useRef(false);
  const generation = useRef(0);
  const picked = useRef(false);
  const keyFlashTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const heldDriveRef = useRef<DriveKey | null>(null);
  const holdGenRef = useRef(0);
  const holdTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const holdAbortRef = useRef<AbortController | null>(null);
  const holdInFlightRef = useRef(false);
  const holdFallbackRef = useRef(false);
  const stopEchoTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const lockedRef = useRef(false);
  const driveDisabledRef = useRef(false);
  const dataRef = useRef<Frame | null>(data);
  const tripRef = useRef<{
    integratedCm: number;
    baseDistanceCm: number;
    originCm: [number, number];
    baseTicks: number | null;
    lastPose: [number, number, number] | null;
    lastServerDistanceCm: number | null;
    lastPathLen: number;
    zeroed: boolean;
  }>({
    integratedCm: 0,
    baseDistanceCm: 0,
    originCm: [0, 0],
    baseTicks: null,
    lastPose: null,
    lastServerDistanceCm: null,
    lastPathLen: 1,
    zeroed: false,
  });

  const resetTripState = useCallback((clearUi: boolean) => {
    tripRef.current = {
      integratedCm: 0,
      baseDistanceCm: 0,
      originCm: [0, 0],
      baseTicks: null,
      lastPose: null,
      lastServerDistanceCm: null,
      lastPathLen: 0,
      zeroed: false,
    };
    dataRef.current = null;
    if (clearUi) setDistanceInfo(null);
  }, []);

  const pushFrame = useCallback((frame: Frame) => {
    dataRef.current = frame;
    const trip = tripRef.current;
    const pose = frame.pose;
    const serverDist =
      typeof frame.distance_cm === "number" && Number.isFinite(frame.distance_cm)
        ? frame.distance_cm
        : null;
    const serverOdomTicks =
      typeof frame.odometer_ticks === "number" && Number.isFinite(frame.odometer_ticks)
        ? frame.odometer_ticks
        : null;
    const cmPerPulse =
      typeof frame.cm_por_pulso === "number" && Number.isFinite(frame.cm_por_pulso)
        ? frame.cm_por_pulso
        : null;

    const mapReset =
      (serverDist !== null &&
        trip.lastServerDistanceCm !== null &&
        serverDist + 0.5 < trip.lastServerDistanceCm) ||
      (serverDist === null && trip.lastPathLen > 1 && frame.path.length <= 1);

    if (mapReset) {
      trip.integratedCm = 0;
      trip.baseDistanceCm = 0;
      trip.originCm = pose ? [pose[0], pose[1]] : [0, 0];
      trip.baseTicks = frame.ticks;
      trip.zeroed = false;
    }

    if (trip.baseTicks === null) {
      trip.baseTicks = frame.ticks;
    }

    if (pose && trip.lastPose) {
      const stepCm = Math.hypot(pose[0] - trip.lastPose[0], pose[1] - trip.lastPose[1]);
      if (stepCm >= 0.01 && stepCm < 200) {
        trip.integratedCm += stepCm;
      }
    }

    trip.lastPose = pose ? [pose[0], pose[1], pose[2]] : null;
    trip.lastServerDistanceCm = serverDist;
    trip.lastPathLen = frame.path.length;

    const rawTotalCm = serverDist !== null ? serverDist : trip.integratedCm;
    const traveledCm = Math.max(0, rawTotalCm - trip.baseDistanceCm);
    const straightCm = pose
      ? Math.hypot(pose[0] - trip.originCm[0], pose[1] - trip.originCm[1])
      : 0;
    const deltaTicks = trip.zeroed
      ? Math.max(0, frame.ticks - (trip.baseTicks ?? frame.ticks))
      : serverOdomTicks !== null
        ? Math.max(0, serverOdomTicks)
        : Math.max(0, frame.ticks - (trip.baseTicks ?? frame.ticks));

    setDistanceInfo({
      traveledCm,
      straightCm,
      originCm: [trip.originCm[0], trip.originCm[1]],
      deltaTicks,
      cmPerPulse,
      zeroed: trip.zeroed,
    });

    setData(frame);
    setHistory((prev) => {
      const next = [...prev, toSample(frame)];
      return next.length > MAX_HISTORY ? next.slice(next.length - MAX_HISTORY) : next;
    });
  }, []);

  const resetDistance = useCallback(() => {
    const frame = dataRef.current;
    const trip = tripRef.current;
    const serverDist =
      frame && typeof frame.distance_cm === "number" && Number.isFinite(frame.distance_cm)
        ? frame.distance_cm
        : null;
    const rawTotalCm = serverDist !== null ? serverDist : trip.integratedCm;
    const originCm: [number, number] = frame?.pose
      ? [frame.pose[0], frame.pose[1]]
      : [0, 0];
    trip.baseDistanceCm = rawTotalCm;
    trip.baseTicks = frame ? frame.ticks : trip.baseTicks;
    trip.originCm = originCm;
    trip.zeroed = true;
    const cmPerPulse =
      frame && typeof frame.cm_por_pulso === "number" && Number.isFinite(frame.cm_por_pulso)
        ? frame.cm_por_pulso
        : null;
    setDistanceInfo({
      traveledCm: 0,
      straightCm: 0,
      originCm,
      deltaTicks: 0,
      cmPerPulse,
      zeroed: true,
    });
  }, []);

  useEffect(() => {
    try {
      const storedServer = localStorage.getItem("agilv.pi") ?? "";
      const storedVision = localStorage.getItem("agilv.vision") ?? "";
      const storedCameraMode = localStorage.getItem("agilv.cameraMode");
      if (storedCameraMode === "fpv") setCameraMode("fpv");
      if (storedServer) setServer(storedServer);
      const oldDirectStream =
        apiUrl(storedVision, "") === raspberryCameraBase(storedServer);
      if (oldDirectStream && storedCameraMode === null) {
        setCameraMode("fpv");
      }
      if (
        storedVision && !oldDirectStream &&
        !/^(https?:\/\/)?(localhost|127\.0\.0\.1):8000\/?$/i.test(storedVision.trim())
      ) {
        setVision(storedVision);
      }
      const storedConf = Number(localStorage.getItem("agilv.visionConf"));
      if (Number.isFinite(storedConf) && storedConf >= 10 && storedConf <= 99) {
        setVisionConfPct(Math.round(storedConf));
      }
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
    if (!prefsReady) return;
    try {
      localStorage.setItem("agilv.visionConf", String(visionConfPct));
      localStorage.setItem("agilv.cameraMode", cameraMode);
    } catch {}
  }, [cameraMode, visionConfPct, prefsReady]);

  useEffect(() => {
    if (!prefsReady || source !== "pi" || cameraMode !== "yolo") return;
    const base = vision.trim() || "http://localhost:8090";
    const conf = Number((visionConfPct / 100).toFixed(2));
    const abort = new AbortController();
    const timer = setTimeout(() => {
      void fetch(apiUrl(base, "/config"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ conf }),
        signal: AbortSignal.any([abort.signal, AbortSignal.timeout(2000)]),
      }).catch(() => {});
    }, 120);
    return () => {
      clearTimeout(timer);
      abort.abort();
    };
  }, [prefsReady, source, vision, cameraOn, cameraMode, cameraNonce, visionConfPct]);

  useEffect(() => {
    if (!prefsReady || !cameraOn || source !== "pi" || cameraMode !== "yolo") {
      setVisionState(null);
      return;
    }
    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    setVisionState(null);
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
        if (result.status === 404) {
          if (active) {
            setVisionState({
              pronto: false,
              modelo: "MJPEG direto",
              deteccoes: [],
            });
            setVisionError("");
          }
          if (active) timer = setTimeout(poll, 2500);
          return;
        }
        const state = (await result.json().catch(() => null)) as
          | VisionState
          | null;
        if (!result.ok || !state) throw Error(state?.erro || "vision");
        if (active) {
          const stale = state.idade_s != null && state.idade_s > 3;
          setVisionState(
            stale ? { ...state, pronto: false, deteccoes: [], pistas: [] } : state,
          );
          setVisionError(state.erro || (stale ? "stale" : ""));
          if (!stale && state.pronto && server.trim()) {
            void fetch(apiUrl(server, "/api/visao"), {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({
                pronto: true,
                largura: state.largura,
                altura: state.altura,
                conf: state.conf,
                deteccoes: state.deteccoes ?? [],
                pistas: state.pistas ?? [],
              }),
              signal: AbortSignal.any([abort.signal, AbortSignal.timeout(1200)]),
            }).catch(() => {});
          }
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
  }, [cameraOn, cameraMode, source, vision, server, prefsReady]);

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
      resetTripState(false);
      const first = sim.current!.frame();
      pushFrame(first);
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
    resetTripState(true);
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
        resetTripState(true);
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
  }, [source, server, prefsReady, pushFrame, resetTripState]);

  function changeSource(next: "sim" | "pi") {
    if (source === next) return;
    stopHold(true);
    picked.current = true;
    generation.current++;
    req.current = false;
    setBusy(false);
    setError("");
    setPollError("");
    sim.current!.command("stop");
    resetTripState(true);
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
  const imuCal = data?.imu_cal ?? null;
  const calActive = !!imuCal?.ativa;
  const encCal = data?.encoder_cal ?? null;
  const encCalActive = !!encCal?.ativa;
  const straightHold = imuCal ? imuCal.estabilizar_reto : true;
  const locked = real && (!link || busy || !!data?.busy);
  const driveDisabled =
    real && (!link || calActive || encCalActive || (!heldDrive && (busy || !!data?.busy)));
  const mode = data?.mode;
  const mission = mode === "missao";
  const boardMode =
    real && !!data?.tabuleiro && (mode === "tabuleiro" || mode === "assistido");

  lockedRef.current = locked;
  driveDisabledRef.current = driveDisabled;

  const stopHold = useCallback(
    (sendStop = true) => {
      const wasHeld = heldDriveRef.current !== null;
      const hadInFlight = holdInFlightRef.current;
      heldDriveRef.current = null;
      setHeldDrive(null);
      setActiveKey((prev) =>
        prev && driveKeys.has(prev as DriveKey) ? null : prev,
      );
      holdGenRef.current += 1;
      if (holdTimerRef.current) {
        clearTimeout(holdTimerRef.current);
        holdTimerRef.current = null;
      }
      if (stopEchoTimerRef.current) {
        clearTimeout(stopEchoTimerRef.current);
        stopEchoTimerRef.current = null;
      }
      if (holdAbortRef.current) {
        holdAbortRef.current.abort();
        holdAbortRef.current = null;
      }
      holdInFlightRef.current = false;
      if (!wasHeld) return;
      if (source === "sim") {
        sim.current!.command("stop");
        pushFrame(sim.current!.frame());
        return;
      }
      if (sendStop && link) {
        const stopGen = holdGenRef.current;
        const postStop = () =>
          void fetch(apiUrl(server, "/api/comando"), {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ command: "stop" }),
            keepalive: true,
          }).catch(() => {});
        postStop();
        if (hadInFlight) {
          stopEchoTimerRef.current = setTimeout(() => {
            stopEchoTimerRef.current = null;
            if (holdGenRef.current === stopGen) postStop();
          }, 90);
        }
      }
    },
    [source, link, server, pushFrame],
  );

  const startHold = useCallback(
    (dir: DriveKey) => {
      if (mode !== "manual" || driveDisabledRef.current) return;
      if (heldDriveRef.current === dir) return;

      if (holdTimerRef.current) {
        clearTimeout(holdTimerRef.current);
        holdTimerRef.current = null;
      }
      if (stopEchoTimerRef.current) {
        clearTimeout(stopEchoTimerRef.current);
        stopEchoTimerRef.current = null;
      }
      if (holdAbortRef.current) {
        holdAbortRef.current.abort();
        holdAbortRef.current = null;
      }

      setError("");
      heldDriveRef.current = dir;
      setHeldDrive(dir);
      setActiveKey(dir);
      const holdGen = ++holdGenRef.current;

      if (source === "sim") {
        const stepSim = () => {
          if (holdGenRef.current !== holdGen) return;
          sim.current!.command(dir);
          pushFrame(sim.current!.frame());
          holdTimerRef.current = setTimeout(stepSim, 210);
        };
        stepSim();
        return;
      }

      const commandUrl = apiUrl(server, "/api/comando");
      const gen = generation.current;

      const pump = async () => {
        if (holdGenRef.current !== holdGen || gen !== generation.current) return;
        const controller = new AbortController();
        holdAbortRef.current = controller;
        holdInFlightRef.current = true;
        const useFallback = holdFallbackRef.current;
        const payload = useFallback ? dir : `segurar ${dir}`;
        let nextDelay = useFallback ? 260 : 170;

        try {
          const r = await fetch(commandUrl, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ command: payload }),
            signal: AbortSignal.any([
              controller.signal,
              AbortSignal.timeout(1500),
            ]),
          });
          if (holdGenRef.current !== holdGen || gen !== generation.current)
            return;
          if (!r.ok) {
            const obj = await r.json().catch(() => null);
            const msg = String(obj?.error || "Comando recusado.");
            if (!useFallback && r.status === 409 && /indispon/i.test(msg)) {
              holdFallbackRef.current = true;
              holdInFlightRef.current = false;
              holdAbortRef.current = null;
              void pump();
              return;
            }
            if (useFallback && r.status === 409 && /ocupado/i.test(msg)) {
              nextDelay = 120;
            } else {
              setError(msg);
              stopHold(false);
              return;
            }
          }
        } catch (e) {
          if (holdGenRef.current !== holdGen || gen !== generation.current)
            return;
          const err = e as Error;
          if (err.name === "AbortError") return;
          setError(
            err.name === "TimeoutError"
              ? tr(
                  "O servidor demorou a responder. Confira o estado antes de repetir.",
                  "The server took too long. Check the state before retrying.",
                )
              : err.message,
          );
          stopHold(false);
          return;
        } finally {
          if (holdAbortRef.current === controller) {
            holdAbortRef.current = null;
          }
          if (holdGenRef.current === holdGen) {
            holdInFlightRef.current = false;
          }
        }

        if (holdGenRef.current === holdGen && gen === generation.current) {
          holdTimerRef.current = setTimeout(() => {
            holdTimerRef.current = null;
            void pump();
          }, nextDelay);
        }
      };

      void pump();
    },
    [mode, source, server, tr, pushFrame, stopHold],
  );

  useEffect(() => {
    holdFallbackRef.current = false;
  }, [source, server]);

  useEffect(() => {
    if (mode !== "manual" || (real && !link)) {
      stopHold(real && link);
    }
  }, [mode, real, link, stopHold]);

  useEffect(() => {
    return () => stopHold(true);
  }, [stopHold]);

  const fmt = (v: number | null | undefined, places = 0) => {
    if (v == null) return "—";
    const eps = places === 0 ? 0.5 : 0.5 * Math.pow(10, -places);
    const clean = Math.abs(v) < eps ? 0 : v;
    return clean.toLocaleString(en ? "en" : "pt-BR", {
      maximumFractionDigits: places,
    });
  };

  useEffect(() => {
    if (mode !== "manual") return;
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
      if (driveKeys.has(lower as DriveKey)) {
        if (driveDisabledRef.current) return;
        event.preventDefault();
        startHold(lower as DriveKey);
        return;
      }
      if (lockedRef.current) return;
      const command = manualKeys.get(lower);
      if (!command) return;
      event.preventDefault();
      setActiveKey(lower);
      if (keyFlashTimer.current) clearTimeout(keyFlashTimer.current);
      keyFlashTimer.current = setTimeout(() => setActiveKey(null), 200);
      void send(command);
    };
    const onKeyUp = (event: KeyboardEvent) => {
      const lower = event.key.toLowerCase();
      if (heldDriveRef.current === lower) {
        event.preventDefault();
        stopHold();
      }
    };
    const onBlur = () => stopHold();
    const onVisibility = () => {
      if (document.hidden) stopHold();
    };
    window.addEventListener("keydown", onKeyDown);
    window.addEventListener("keyup", onKeyUp);
    window.addEventListener("blur", onBlur);
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      window.removeEventListener("keyup", onKeyUp);
      window.removeEventListener("blur", onBlur);
      document.removeEventListener("visibilitychange", onVisibility);
      if (keyFlashTimer.current) clearTimeout(keyFlashTimer.current);
    };
  }, [mode, send, startHold, stopHold]);

  const driveButtonProps = (dir: DriveKey) => ({
    disabled: driveDisabled,
    onPointerDown: (e: PointerEvent<HTMLButtonElement>) => {
      if (e.button !== 0 || driveDisabled) return;
      e.preventDefault();
      try {
        e.currentTarget.setPointerCapture?.(e.pointerId);
      } catch {}
      startHold(dir);
    },
    onPointerUp: (e: PointerEvent<HTMLButtonElement>) => {
      try {
        if (e.currentTarget.hasPointerCapture?.(e.pointerId)) {
          e.currentTarget.releasePointerCapture(e.pointerId);
        }
      } catch {}
      stopHold();
    },
    onPointerCancel: () => stopHold(),
    onLostPointerCapture: () => stopHold(),
    onContextMenu: (e: MouseEvent<HTMLButtonElement>) => e.preventDefault(),
    onKeyDown: (e: ReactKeyboardEvent<HTMLButtonElement>) => {
      if ((e.key === "Enter" || e.key === " ") && !e.repeat) {
        e.preventDefault();
        startHold(dir);
      }
    },
    onKeyUp: (e: ReactKeyboardEvent<HTMLButtonElement>) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        stopHold();
      }
    },
    onBlur: () => {
      if (heldDriveRef.current === dir) stopHold();
    },
  });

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

  const fpv = cameraMode === "fpv";
  const visionBase = vision.trim() || "http://localhost:8090";
  const piCameraBase = raspberryCameraBase(server);
  const streamUrl = cameraOn
    ? fpv
      ? apiUrl(piCameraBase, "/stream.mjpg")
      : apiUrl(visionBase, "/stream.mjpg") + "?t=" + cameraNonce
    : "";
  const visionConfThreshold = visionConfPct / 100;
  const visionDetections = !fpv && visionState?.pronto
    ? (visionState.deteccoes ?? []).filter(
        (item) =>
          [item.forma, item.classe_original].some((classe) =>
            ["cube", "cubo"].includes(classe?.toLowerCase() ?? ""),
          ) && item.confianca > visionConfThreshold,
      )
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
    !(boardMode && data?.tabuleiro?.localizacao === "paredes") &&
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
        ? fpv
          ? tr(
              "O vídeo do Raspberry não abriu. Confira o endereço do Pi e se a câmera está ativa na porta 8000.",
              "Could not open the Raspberry Pi video. Check the Pi address and whether the camera is running on port 8000.",
            )
          : tr(
              "Não foi possível abrir o vídeo. Confira se o servidor de visão está ativo.",
              "Could not open the video. Check whether the vision server is running.",
            )
        : visionError === "timeout"
          ? tr(
              "O servidor de visão não respondeu a tempo.",
              "The vision server did not respond in time.",
            )
          : visionError ||
            (fpv
              ? tr("Conectando à câmera do Raspberry...", "Connecting to the Raspberry Pi camera...")
              : tr("Conectando à câmera e ao modelo best.pt...", "Connecting to the camera and best.pt model..."));

  const fase = data?.exploracao?.fase ?? data?.phase ?? "idle";
  const modes: Mode[] = ["manual"];
  if (real) modes.push("assistido");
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

  const activeMissionPhases = new Set([
    "explorando",
    "search",
    "align",
    "coletando",
    "indo_ao_bloco",
    "return",
    "transportando",
    "soltando",
  ]);
  const isRunning = real
    ? link && (busy || !!data?.busy || heldDrive !== null)
    : activeMissionPhases.has(fase);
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
    { id: "alvo", label: tr("Alvo & Coleta", "Target & Grab") },
    { id: "retorno", label: tr("Origem (0,0)", "Origin (0,0)") },
  ];
  const missionStepIndex =
    fase === "done" ||
    fase === "entregue" ||
    fase === "sem_passagens" ||
    fase === "limite_exploracao"
      ? 4
      : fase === "return" || fase === "transportando" || fase === "soltando"
        ? 3
        : fase === "align" ||
            fase === "coletando" ||
            fase === "indo_ao_bloco" ||
            Boolean(data?.cube || cuboEstimado)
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

  function changeCameraMode(next: CameraMode) {
    if (cameraMode === next) return;
    setCameraMode(next);
    setCameraLoaded(false);
    setVisionState(null);
    setVisionError("");
    setCameraNonce(Date.now());
  }

  const mapa = (
    <Arena
      data={data}
      lang={lang}
      distance={distanceInfo}
      onResetDistance={resetDistance}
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
              key={`${cameraMode}:${cameraNonce}:${streamUrl}`}
              src={streamUrl}
              alt={fpv
                ? tr("Vídeo FPV do Raspberry", "Raspberry Pi FPV video")
                : tr("Vídeo anotado pela visão no notebook", "Video annotated by notebook vision")}
              onLoad={() => {
                setCameraLoaded(true);
                setVisionError("");
              }}
              onError={() => {
                setCameraLoaded(false);
                setVisionError("stream");
              }}
            />
            {!cameraLoaded && (fpv || !visionState?.pronto) && (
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
                  ? fpv
                    ? tr("Ative a câmera para ver o vídeo direto do Raspberry.", "Start the camera to view video directly from the Raspberry Pi.")
                    : tr(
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
          <span className={`camLiveTag${cameraLoaded ? " on" : ""}`}>
            {cameraLoaded ? tr("AO VIVO", "LIVE") : cameraOn ? tr("SEM VÍDEO", "NO VIDEO") : tr("INATIVA", "OFF")}
          </span>
          <span>{fpv ? "FPV" : visionState?.modelo ?? "best.pt"}</span>
          {!fpv && (
            <>
              <span>{fmt(visionState?.fps_camera, 1)} FPS</span>
              <span>{fmt(visionState?.fps_deteccao, 1)} YOLO</span>
            </>
          )}
        </div>
      </div>

      <div className="visionSidebar">
        <div className="cameraTools">
          <div className="visionPresetRow" role="group" aria-label={tr("Modo da câmera", "Camera mode")}>
            <button
              type="button"
              className={fpv ? "dashBtn" : "dashBtn primary"}
              aria-pressed={!fpv}
              onClick={() => changeCameraMode("yolo")}
            >
              YOLO
            </button>
            <button
              type="button"
              className={fpv ? "dashBtn primary" : "dashBtn"}
              aria-pressed={fpv}
              onClick={() => changeCameraMode("fpv")}
            >
              FPV
            </button>
          </div>
          {!fpv && (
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
          )}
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
          {fpv && <small>{tr("Câmera do Raspberry", "Raspberry Pi camera")} · {piCameraBase}</small>}
        </div>

        {!fpv && <div className="visionConfControl">
          <div className="visionConfHead">
            <label htmlFor="vision-conf-slider">
              {tr("Certeza mínima · Cubo", "Min confidence · Cube")}
            </label>
            <strong className="visionConfBadge">&gt; {visionConfPct}%</strong>
          </div>
          <input
            id="vision-conf-slider"
            type="range"
            className="visionConfSlider"
            min={10}
            max={99}
            step={1}
            value={visionConfPct}
            aria-label={tr(
              "Porcentagem mínima de certeza para detectar cubo",
              "Minimum confidence percentage to detect a cube",
            )}
            onChange={(e) => setVisionConfPct(Number(e.target.value))}
          />
          <div className="visionConfScale">
            <span>10%</span>
            <span>50%</span>
            <span>90%</span>
            <span>99%</span>
          </div>
          <p className="visionConfHint">
            {tr(
              `Cubos > ${visionConfPct}% confirmam direto; piscadas ≥ 28% (~1 m) fazem o AGV dar uma checadinha na missão.`,
              `Cubes > ${visionConfPct}% confirm directly; blinks ≥ 28% (~1 m) trigger a quick glance during missions.`,
            )}
          </p>
        </div>}

        {visionError && (
          <p className="dashboardNotice error" role="alert">
            {visionMessage}
          </p>
        )}

        {!fpv && <div className="visionDetectionsBlock">
          <span className="visionSubLabel">
            {tr(
              `Cubos detectados (> ${visionConfPct}%)`,
              `Detected cubes (> ${visionConfPct}%)`,
            )}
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
              <p className="visionEmptyNote">
                {tr(
                  `Nenhum cubo detectado (> ${visionConfPct}%) no quadro atual.`,
                  `No cube detected (> ${visionConfPct}%) in current frame.`,
                )}
              </p>
            )}
          </div>
          <p className="instrumentNote">
            {tr(
              "Classes e confiança são observações 2D — não fornecem profundidade 3D direta.",
              "Classes and confidence are 2D observations — not direct 3D depth.",
            )}
          </p>
        </div>}
      </div>
    </div>
  );

  const imuStage = imuCal?.etapa ?? "inativa";
  const imuWizardVisible = calOpen || calActive || imuStage === "concluida" || imuStage === "erro";
  const imuAxisLabel = ["X", "Y", "Z"][imuCal?.eixo_giro ?? 2] ?? "Z";

  const imuPanel = (
    <div className="imuAssistPanel">
      <div className="imuAssistHeader">
        <div className="imuAssistMeta">
          <span className="imuAssistTitle">
            {tr("Estabilização & Calibração MPU-6050", "MPU-6050 Heading Hold & Calibration")}
          </span>
          <div className="imuAssistBadges">
            <span className={`imuBadge${imuCal?.calibrado ? " isCalibrated" : ""}`}>
              {imuCal?.calibrado
                ? `${tr("CALIBRADO", "CALIBRATED")} · ${imuAxisLabel} (${(imuCal.sinal_giro ?? 1) > 0 ? "+" : "-"}1)`
                : tr("NÃO CALIBRADO", "UNCALIBRATED")}
            </span>
            {imuCal?.rumo_alvo != null && (
              <span className="imuBadge isLock">
                {tr("ALVO", "TARGET")} {fmt(imuCal.rumo_alvo, 0)}°
              </span>
            )}
          </div>
        </div>
        <div className="imuAssistHeaderActions">
          <button
            type="button"
            className={`dashBtn imuToggleBtn${straightHold ? " isActive" : ""}`}
            disabled={locked || calActive}
            aria-pressed={straightHold}
            onClick={() => void send(straightHold ? "imu_reto_off" : "imu_reto_on")}
          >
            {tr("Linha reta MPU", "MPU straight")}: {straightHold ? "ON" : "OFF"}
          </button>
          <button
            type="button"
            className="dashBtn imuCalToggleBtn"
            disabled={real && !link}
            aria-expanded={imuWizardVisible}
            onClick={() => setCalOpen((open) => !open)}
          >
            {tr("Calibrar MPU", "Calibrate MPU")}
          </button>
        </div>
      </div>

      {imuWizardVisible && (
        <div className="imuWizard">
          <ol className="imuStepsRow" aria-label={tr("Etapas de calibração", "Calibration steps")}>
            <li
              className={
                imuStage === "repouso"
                  ? "active"
                  : imuStage === "girar_esquerda" || imuStage === "concluida"
                    ? "done"
                    : undefined
              }
            >
              <span>1. {tr("Repouso plano", "Flat stillness")}</span>
            </li>
            <li
              className={
                imuStage === "girar_esquerda"
                  ? "active"
                  : imuStage === "concluida"
                    ? "done"
                    : undefined
              }
            >
              <span>2. {tr("Giro 90° esq.", "90° left turn")}</span>
            </li>
          </ol>

          <p className="imuWizardInstruction" role="status">
            {imuCal?.instrucao ||
              tr(
                "Coloque o AGV em superfície plana e inicie a auto-calibração guiada (estilo drone).",
                "Place the AGV on a flat surface and start the guided drone-style auto-calibration.",
              )}
          </p>

          {(calActive || imuStage === "concluida") && (
            <div className="imuProgressWrap">
              <div className="imuProgressTrack">
                <div
                  className="imuProgressFill"
                  style={{ width: `${Math.max(0, Math.min(100, imuCal?.progresso ?? 0))}%` }}
                />
              </div>
              <div className="imuProgressMeta">
                <span>{imuCal?.progresso ?? 0}%</span>
                {imuStage === "girar_esquerda" && (
                  <span>
                    {tr("Ângulo detectado", "Detected angle")}: {fmt(imuCal?.angulo_detectado, 1)}°
                  </span>
                )}
              </div>
            </div>
          )}

          <div className="imuWizardActions">
            {calActive ? (
              <button
                type="button"
                className="dashBtn danger"
                disabled={real && !link}
                onClick={() => void send("calibrar_imu_cancelar")}
              >
                {tr("Cancelar", "Cancel")}
              </button>
            ) : (
              <>
                <button
                  type="button"
                  className="dashBtn primary"
                  disabled={locked}
                  onClick={() => {
                    setCalOpen(true);
                    void send("calibrar_imu");
                  }}
                >
                  {tr("Auto-calibrar (2 passos)", "Auto-calibrate (2 steps)")}
                </button>
                <button
                  type="button"
                  className="dashBtn"
                  disabled={locked}
                  onClick={() => {
                    setCalOpen(true);
                    void send("calibrar_imu_rapido");
                  }}
                >
                  {tr("Zerar parado (2s)", "Quick zero (2s)")}
                </button>
              </>
            )}
          </div>
        </div>
      )}
    </div>
  );

  const encStage = encCal?.etapa ?? "inativa";
  const encScale = encCal?.cm_por_pulso ?? data?.cm_por_pulso ?? null;
  const encWizardVisible =
    encCalOpen || encCalActive || encStage === "concluida" || encStage === "erro";

  const encoderPanel = (
    <div className="imuAssistPanel">
      <div className="imuAssistHeader">
        <div className="imuAssistMeta">
          <span className="imuAssistTitle">
            {tr(
              "Auto-calibração do Encoder · Ultrassom",
              "Encoder Auto-Calibration · Ultrasonic",
            )}
          </span>
          <div className="imuAssistBadges">
            <span className={`imuBadge${encScale != null ? " isCalibrated" : ""}`}>
              {encScale != null
                ? `${tr("CALIBRADO", "CALIBRATED")} · ${fmt(encScale, 2)} cm/p`
                : tr("NÃO CALIBRADO", "UNCALIBRATED")}
            </span>
            {encCal?.variacao_cm != null && (encCalActive || encStage === "concluida") && (
              <span className="imuBadge isLock">
                Δ {fmt(encCal.variacao_cm, 1)} cm · {encCal.pulsos}p
              </span>
            )}
          </div>
        </div>
        <div className="imuAssistHeaderActions">
          <button
            type="button"
            className="dashBtn imuCalToggleBtn"
            disabled={real && !link}
            aria-expanded={encWizardVisible}
            onClick={() => {
              if (encWizardVisible && !encCalActive) {
                setEncCalOpen(false);
                if (encStage === "concluida" || encStage === "erro") {
                  void send("calibrar_encoder_cancelar");
                }
              } else {
                setEncCalOpen((open) => !open);
              }
            }}
          >
            {tr("Calibrar encoder", "Calibrate encoder")}
          </button>
        </div>
      </div>

      {encWizardVisible && (
        <div className="imuWizard">
          <ol
            className="imuStepsRow steps3"
            aria-label={tr("Etapas de calibração do encoder", "Encoder calibration steps")}
          >
            <li
              className={
                encStage === "preparando" || encStage === "medindo_inicio"
                  ? "active"
                  : encStage === "movendo" ||
                      encStage === "medindo_fim" ||
                      encStage === "concluida"
                    ? "done"
                    : undefined
              }
            >
              <span>1. {tr("Eco inicial (d₀)", "Start echo (d₀)")}</span>
            </li>
            <li
              className={
                encStage === "movendo"
                  ? "active"
                  : encStage === "medindo_fim" || encStage === "concluida"
                    ? "done"
                    : undefined
              }
            >
              <span>2. {tr("Avanço reto", "Straight drive")}</span>
            </li>
            <li
              className={
                encStage === "medindo_fim"
                  ? "active"
                  : encStage === "concluida"
                    ? "done"
                    : undefined
              }
            >
              <span>3. {tr("Eco final & salvar", "End echo & save")}</span>
            </li>
          </ol>

          <p className="imuWizardInstruction" role="status">
            {encCal?.instrucao ||
              tr(
                "Aponte o AGV no chão de frente (60–160 cm) para uma parede plana e livre. Ele abrirá a garra, medirá d₀, avançará reto e salvará cm/pulso automaticamente.",
                "Point the AGV straight at a flat unobstructed wall (60–160 cm away). It will open the claw, measure d₀, drive straight, and save cm/pulse automatically.",
              )}
          </p>

          {(encCalActive || encStage === "concluida" || encStage === "erro") && (
            <div className="imuProgressWrap">
              <div className="imuProgressTrack">
                <div
                  className={`imuProgressFill${encStage === "erro" ? " isError" : ""}`}
                  style={{
                    width: `${Math.max(0, Math.min(100, encCal?.progresso ?? 0))}%`,
                  }}
                />
              </div>
              <div className="imuProgressMeta">
                <span>
                  {encCal?.d0_cm != null ? `d₀ ${fmt(encCal.d0_cm, 1)} cm` : `${encCal?.progresso ?? 0}%`}
                  {encCal?.d_atual_cm != null ? ` · US-F ${fmt(encCal.d_atual_cm, 1)} cm` : ""}
                </span>
                <span>
                  {encCal?.variacao_cm != null
                    ? `Δd ${fmt(encCal.variacao_cm, 1)} cm · ${encCal.pulsos}p`
                    : `${encCal?.progresso ?? 0}%`}
                </span>
              </div>
            </div>
          )}

          <div className="imuWizardActions">
            {encCalActive ? (
              <button
                type="button"
                className="dashBtn danger"
                disabled={real && !link}
                onClick={() => void send("calibrar_encoder_cancelar")}
              >
                {tr("Cancelar", "Cancel")}
              </button>
            ) : (
              <button
                type="button"
                className="dashBtn primary"
                disabled={locked || calActive}
                onClick={() => {
                  setEncCalOpen(true);
                  void send("calibrar_encoder");
                }}
              >
                {tr("Auto-calibrar pelo ultrassom", "Auto-calibrate via ultrasonic")}
              </button>
            )}
          </div>
        </div>
      )}
    </div>
  );

  const operacao = (
    <div className="operationDeck">
      {/* Mode segmented selector */}
      <div className="modeSelector" role="group" aria-label={tr("Modo de operação", "Operating mode")}>
        {modes.map((item) => {
          const active = currentModeValue === item;
          const boardUnavailable = item === "assistido" && !data?.tabuleiro;
          return (
            <button
              key={item}
              type="button"
              disabled={locked || boardUnavailable}
              title={boardUnavailable ? tr(
                "O Assistido precisa da telemetria do tabuleiro no Raspberry Pi.",
                "Assisted mode requires board telemetry from the Raspberry Pi.",
              ) : undefined}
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
            <span
              className={`missionPulseDot${activeMissionPhases.has(fase) ? " active" : ""}`}
            />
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
              "Explora o ambiente desconhecido a partir de (0,0), localiza o cubo pela visão, coleta com a garra e retorna à origem (0,0).",
              "Explores the unknown environment from (0,0), spots the cube via vision, grabs it with the claw, and returns to origin (0,0).",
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
          {real && !visionState?.pronto && (
            <p className="dashboardNotice">
              {tr(
                "Mantenha o servidor YOLO (:8090) ativo para que o AGV detecte o cubo durante a missão.",
                "Keep the YOLO server (:8090) running so the AGV can detect the cube during the mission.",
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
                activeMissionPhases.has(fase) ||
                (real && !data?.exploracao?.pronto)
              }
              onClick={() => {
                if (real && !cameraOn) {
                  setCameraLoaded(false);
                  setVisionError("");
                  setCameraNonce(Date.now());
                  setCameraOn(true);
                }
                void send("start");
              }}
            >
              {tr("Iniciar missão", "Start mission")}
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
              <kbd>W</kbd><kbd>A</kbd><kbd>S</kbd><kbd>D</kbd> {tr("segurar para mover", "hold to drive")}
            </span>
            <span>
              <kbd>Q</kbd><kbd>E</kbd> {tr("garra", "claw")}
            </span>
          </div>

          <div className="tactileDpad">
            <motion.button
              whileTap={{ scale: 0.94 }}
              type="button"
              className={`padBtn pad-w${activeKey === "w" || heldDrive === "w" ? " isKeyActive" : ""}`}
              aria-label={tr("Frente", "Forward")}
              aria-keyshortcuts="W"
              aria-pressed={heldDrive === "w"}
              {...driveButtonProps("w")}
            >
              <span>↑</span>
              <small>W</small>
            </motion.button>

            <motion.button
              whileTap={{ scale: 0.94 }}
              type="button"
              className={`padBtn pad-a${activeKey === "a" || heldDrive === "a" ? " isKeyActive" : ""}`}
              aria-label={tr("Esquerda", "Left")}
              aria-keyshortcuts="A"
              aria-pressed={heldDrive === "a"}
              {...driveButtonProps("a")}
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
              onClick={() => {
                stopHold(false);
                void send("stop");
              }}
            >
              <span>■</span>
              <small>STOP</small>
            </motion.button>

            <motion.button
              whileTap={{ scale: 0.94 }}
              type="button"
              className={`padBtn pad-d${activeKey === "d" || heldDrive === "d" ? " isKeyActive" : ""}`}
              aria-label={tr("Direita", "Right")}
              aria-keyshortcuts="D"
              aria-pressed={heldDrive === "d"}
              {...driveButtonProps("d")}
            >
              <span>→</span>
              <small>D</small>
            </motion.button>

            <motion.button
              whileTap={{ scale: 0.94 }}
              type="button"
              className={`padBtn pad-s${activeKey === "s" || heldDrive === "s" ? " isKeyActive" : ""}`}
              aria-label={tr("Ré", "Reverse")}
              aria-keyshortcuts="S"
              aria-pressed={heldDrive === "s"}
              {...driveButtonProps("s")}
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

          {imuPanel}
          {encoderPanel}
        </div>
      )}

      {real && mode === "manual" && (
        <p className="dashboardNotice error">
          {tr(
            "Manual move sem a proteção dos ultrassons. Solte o botão para parar os motores. Chassi suspenso no primeiro teste.",
            "Manual drive bypasses ultrasonic protection. Release the button to stop the motors. Keep chassis lifted for the first test.",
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
                onClick={() => {
                  stopHold(false);
                  void send("stop");
                }}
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
                      <h2>{tr("Câmera do AGV", "AGV camera")}</h2>
                    </div>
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
                  {encoderPanel}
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
                  {imuPanel}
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
                  {encoderPanel}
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
                      <h2>{tr("Câmera do AGV", "AGV camera")}</h2>
                    </div>
                  </div>
                  {cameraPanel(true)}
                </section>

                {!fpv && <section className="dashboardCard span12">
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
                </section>}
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
                          "Segure para mover, acione a garra ou pare imediatamente.",
                          "Hold to drive, actuate the claw or stop immediately.",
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
