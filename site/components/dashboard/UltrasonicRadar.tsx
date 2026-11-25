"use client";
import { motion } from "framer-motion";
import type { Frame, Lang } from "../simulation";
import type { TelemetrySample } from "./Mpu6050Visualizer";

type Props = {
  data: Frame | null;
  history: TelemetrySample[];
  lang: Lang;
  expanded?: boolean;
};

const MAX_CM = 200;

function zoneColor(cm: number | null, ok: boolean) {
  if (!ok || cm == null) return "rgba(155, 174, 165, 0.24)";
  if (cm <= 18) return "#e68875";
  if (cm <= 45) return "#f0c875";
  return "#79dec9";
}

function zoneTag(cm: number | null, ok: boolean, tr: (pt: string, en: string) => string) {
  if (!ok || cm == null) return tr("LIVRE / SEM ECO", "CLEAR / NO ECHO");
  if (cm <= 18) return tr("CRÍTICO", "CRITICAL");
  if (cm <= 45) return tr("ATENÇÃO", "CAUTION");
  return tr("NOMINAL", "NOMINAL");
}

function conePath(
  cx: number,
  cy: number,
  angleDeg: number,
  halfSpreadDeg: number,
  radius: number,
) {
  const a1 = ((angleDeg - halfSpreadDeg) * Math.PI) / 180;
  const a2 = ((angleDeg + halfSpreadDeg) * Math.PI) / 180;
  const x1 = cx + Math.cos(a1) * radius;
  const y1 = cy + Math.sin(a1) * radius;
  const x2 = cx + Math.cos(a2) * radius;
  const y2 = cy + Math.sin(a2) * radius;
  return `M${cx.toFixed(1)},${cy.toFixed(1)} L${x1.toFixed(1)},${y1.toFixed(1)} A${radius.toFixed(1)},${radius.toFixed(1)} 0 0,1 ${x2.toFixed(1)},${y2.toFixed(1)} Z`;
}

function arcPath(
  cx: number,
  cy: number,
  angleDeg: number,
  halfSpreadDeg: number,
  radius: number,
) {
  const a1 = ((angleDeg - halfSpreadDeg) * Math.PI) / 180;
  const a2 = ((angleDeg + halfSpreadDeg) * Math.PI) / 180;
  const x1 = cx + Math.cos(a1) * radius;
  const y1 = cy + Math.sin(a1) * radius;
  const x2 = cx + Math.cos(a2) * radius;
  const y2 = cy + Math.sin(a2) * radius;
  return `M${x1.toFixed(1)},${y1.toFixed(1)} A${radius.toFixed(1)},${radius.toFixed(1)} 0 0,1 ${x2.toFixed(1)},${y2.toFixed(1)}`;
}

function miniSpark(values: (number | null)[], w: number, h: number) {
  const pts = values
    .map((v, i) => ({ v, i }))
    .filter((p): p is { v: number; i: number } => p.v != null);
  if (pts.length < 2) return "";
  const count = Math.max(values.length - 1, 1);
  return pts
    .map(({ v, i }, idx) => {
      const x = (i / count) * w;
      const y = h - Math.min(1, Math.max(0, v / MAX_CM)) * (h - 4) - 2;
      return `${idx === 0 ? "M" : "L"}${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join(" ");
}

export function UltrasonicRadar({ data, history, lang, expanded = false }: Props) {
  const en = lang === "en";
  const tr = (pt: string, eng: string) => (en ? eng : pt);
  const fmt = (v: number | null | undefined, digits = 0) =>
    v == null
      ? "—"
      : v.toLocaleString(en ? "en" : "pt-BR", { maximumFractionDigits: digits });

  const cx = 160;
  const cy = 152;
  const maxR = 114;
  const minR = 26;

  const toRadius = (cm: number | null, ok: boolean) => {
    if (!ok || cm == null) return maxR;
    return minR + (Math.min(cm, MAX_CM) / MAX_CM) * (maxR - minR);
  };

  const sensors = [
    {
      key: "frente" as const,
      code: "US-F",
      label: tr("Frente", "Front"),
      angle: -90,
      reading: data?.us.frente ?? null,
      series: history.map((h) => h.usFront),
      labelPos: [160, 22] as const,
    },
    {
      key: "esquerda" as const,
      code: "US-L",
      label: tr("Esquerda", "Left"),
      angle: 180,
      reading: data?.us.esquerda ?? null,
      series: history.map((h) => h.usLeft),
      labelPos: [36, 152] as const,
    },
    {
      key: "direita" as const,
      code: "US-R",
      label: tr("Direita", "Right"),
      angle: 0,
      reading: data?.us.direita ?? null,
      series: history.map((h) => h.usRight),
      labelPos: [284, 152] as const,
    },
  ];

  const clawClosed = data?.claw === "fechada";
  const nearestCm = sensors
    .map((s) => (s.reading?.estado === "ok" ? s.reading.cm : null))
    .filter((v): v is number => v != null)
    .reduce<number | null>((acc, v) => (acc == null ? v : Math.min(acc, v)), null);

  return (
    <div className={`radarModule${expanded ? " isExpanded" : ""}`}>
      <div className="instrumentHeader">
        <div>
          <div className="instrumentTitleRow">
            <h2>{tr("Campo ultrassônico", "Ultrasonic field")}</h2>
            <span className={`instrumentBadge${data ? " isLive" : ""}`}>
              3× HC-SR04
            </span>
          </div>
          <p className="instrumentSub">
            {tr(
              "Varredura acústica relativa ao chassi · alcance exibido até 200 cm.",
              "Chassis-relative acoustic sweep · displayed range up to 200 cm.",
            )}
          </p>
        </div>
        <div className="radarMinPill">
          <span>MIN</span>
          <strong
            style={{
              color:
                nearestCm == null
                  ? "#8e8b84"
                  : zoneColor(nearestCm, true),
            }}
          >
            {nearestCm == null ? "—" : `${fmt(nearestCm, 0)} cm`}
          </strong>
        </div>
      </div>

      <div className="radarLayout">
        <div className="radarViewport">
          <svg
            viewBox="0 0 320 232"
            className="radarSvg"
            role="img"
            aria-label={tr(
              "Radar ultrassônico frontal, esquerdo e direito do AgilV",
              "AgilV front, left and right ultrasonic radar",
            )}
          >
            <defs>
              <radialGradient id="radar-bg-glow" cx="50%" cy="66%" r="54%">
                <stop offset="0%" stopColor="rgba(121, 222, 201, 0.08)" />
                <stop offset="100%" stopColor="rgba(121, 222, 201, 0)" />
              </radialGradient>
            </defs>

            <rect width="320" height="232" fill="url(#radar-bg-glow)" />

            {/* Concentric calibrated range rings */}
            {[50, 100, 150, 200].map((cm) => {
              const r = minR + (cm / MAX_CM) * (maxR - minR);
              return (
                <g key={cm}>
                  <circle
                    cx={cx}
                    cy={cy}
                    r={r}
                    fill="none"
                    stroke="rgba(236,232,223,0.085)"
                    strokeWidth="0.9"
                    strokeDasharray={cm === 200 ? "3 4" : undefined}
                  />
                  <text
                    x={cx + r * 0.707 + 3}
                    y={cy - r * 0.707 - 2}
                    fill="#676f6a"
                    fontSize="7.5"
                    fontFamily="var(--mono)"
                  >
                    {cm}
                  </text>
                </g>
              );
            })}

            {/* Axis crosshairs */}
            <line
              x1={cx - maxR - 10}
              y1={cy}
              x2={cx + maxR + 10}
              y2={cy}
              stroke="rgba(236,232,223,0.07)"
              strokeWidth="0.8"
            />
            <line
              x1={cx}
              y1={cy - maxR - 10}
              x2={cx}
              y2={cy + 46}
              stroke="rgba(236,232,223,0.07)"
              strokeWidth="0.8"
            />

            {/* Three directional HC-SR04 cones */}
            {sensors.map((sensor) => {
              const ok = sensor.reading?.estado === "ok" && sensor.reading.cm != null;
              const cm = sensor.reading?.cm ?? null;
              const radius = toRadius(cm, ok);
              const color = zoneColor(cm, ok);
              const isFrontBlockedByClaw =
                sensor.key === "frente" && clawClosed;
              return (
                <g key={sensor.key}>
                  {/* Max sensor field cone */}
                  <path
                    d={conePath(cx, cy, sensor.angle, 16, maxR)}
                    fill="rgba(236,232,223,0.02)"
                    stroke="rgba(236,232,223,0.07)"
                    strokeWidth="0.7"
                    strokeDasharray="2 3"
                  />
                  {/* Live measured acoustic cone */}
                  <motion.path
                    d={conePath(cx, cy, sensor.angle, 15, radius)}
                    fill={color}
                    fillOpacity={ok ? 0.16 : 0.04}
                    stroke={color}
                    strokeOpacity={ok ? 0.45 : 0.16}
                    strokeWidth="0.9"
                    initial={false}
                    animate={{ opacity: isFrontBlockedByClaw ? 0.35 : 1 }}
                    transition={{ duration: 0.35 }}
                  />
                  {/* Echo impact arc */}
                  {ok && (
                    <path
                      d={arcPath(cx, cy, sensor.angle, 15.5, radius)}
                      fill="none"
                      stroke={color}
                      strokeWidth="2.6"
                      strokeLinecap="round"
                    />
                  )}
                  {/* Subtle animated sonar wave arc */}
                  {ok && !isFrontBlockedByClaw && (
                    <path
                      className="radarPulseArc"
                      d={arcPath(cx, cy, sensor.angle, 13, Math.max(minR + 6, radius * 0.65))}
                      fill="none"
                      stroke={color}
                      strokeWidth="1"
                      strokeOpacity="0.45"
                    />
                  )}
                  {/* Sensor distance callout */}
                  <text
                    x={sensor.labelPos[0]}
                    y={sensor.labelPos[1]}
                    textAnchor="middle"
                    fill={ok ? "#ece8df" : "#6c736e"}
                    fontSize="9.5"
                    fontFamily="var(--mono)"
                  >
                    {sensor.code} · {ok ? `${fmt(cm, 0)}cm` : "—"}
                  </text>
                </g>
              );
            })}

            {/* Top-down AgilV Tracked Chassis Silhouette */}
            <g transform={`translate(${cx} ${cy})`}>
              {/* Left & right tracks */}
              <rect
                x="-19"
                y="-17"
                width="7"
                height="34"
                rx="2"
                fill="#1d2220"
                stroke="#5b6660"
                strokeWidth="1"
              />
              <rect
                x="12"
                y="-17"
                width="7"
                height="34"
                rx="2"
                fill="#1d2220"
                stroke="#5b6660"
                strokeWidth="1"
              />
              {/* Main chassis body */}
              <rect
                x="-11.5"
                y="-14"
                width="23"
                height="28"
                rx="2.5"
                fill="#0f1513"
                stroke="#79dec9"
                strokeWidth="1.15"
              />
              {/* Forward direction chevron */}
              <path
                d="M-4 2 L0 -5 L4 2"
                fill="none"
                stroke="#79dec9"
                strokeWidth="1.2"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
              {/* Animated articulated front claw jaws */}
              <motion.path
                d="M-8 -14 L-10 -24 L-5 -27"
                fill="none"
                stroke="#ece8df"
                strokeWidth="1.6"
                strokeLinecap="round"
                strokeLinejoin="round"
                style={{ transformOrigin: "-8px -14px" }}
                animate={{ rotate: clawClosed ? 22 : -8 }}
                transition={{ type: "spring", stiffness: 220, damping: 22 }}
              />
              <motion.path
                d="M8 -14 L10 -24 L5 -27"
                fill="none"
                stroke="#ece8df"
                strokeWidth="1.6"
                strokeLinecap="round"
                strokeLinejoin="round"
                style={{ transformOrigin: "8px -14px" }}
                animate={{ rotate: clawClosed ? -22 : 8 }}
                transition={{ type: "spring", stiffness: 220, damping: 22 }}
              />
            </g>
          </svg>
        </div>

        {/* Per-channel diagnostic strips */}
        <div className="radarChannels">
          {sensors.map((s) => {
            const ok = s.reading?.estado === "ok" && s.reading.cm != null;
            const cm = s.reading?.cm ?? null;
            const color = zoneColor(cm, ok);
            const fillPct = ok && cm != null ? Math.min(100, (cm / MAX_CM) * 100) : 0;
            const spark = expanded ? miniSpark(s.series, 84, 22) : "";
            return (
              <div className="radarChannelRow" key={s.key}>
                <div className="radarChannelTop">
                  <span className="radarChannelName">
                    <i>{s.code}</i> {s.label}
                  </span>
                  <span className="radarChannelStatus">
                    {zoneTag(cm, ok, tr)}
                    {s.reading?.idade_s != null && ` · ${fmt(s.reading.idade_s, 2)}s`}
                  </span>
                  <strong className="radarChannelVal">
                    {cm == null ? "—" : fmt(cm, 0)}
                    <small>{cm != null ? " cm" : ""}</small>
                  </strong>
                </div>
                <div className="radarBarWrap">
                  <div className="radarBarTrack">
                    <i className="radarThreshold t1" aria-hidden="true" />
                    <i className="radarThreshold t2" aria-hidden="true" />
                    <motion.span
                      className="radarBarFill"
                      style={{ backgroundColor: color }}
                      initial={false}
                      animate={{ width: `${fillPct}%` }}
                      transition={{ type: "spring", stiffness: 210, damping: 26 }}
                    />
                  </div>
                  {expanded && spark && (
                    <svg className="radarMiniSpark" viewBox="0 0 84 22" aria-hidden="true">
                      <path
                        d={spark}
                        fill="none"
                        stroke={color}
                        strokeWidth="1.25"
                        strokeLinejoin="round"
                      />
                    </svg>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
