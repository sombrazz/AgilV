"use client";
import { motion } from "framer-motion";
import type { Frame, Lang } from "../simulation";

type Props = {
  data: Frame | null;
  lang: Lang;
  expanded?: boolean;
};

function clamp(v: number, min: number, max: number) {
  return Math.max(min, Math.min(max, v));
}

function motionLabel(left: number, right: number, tr: (pt: string, en: string) => string) {
  if (Math.abs(left) < 1 && Math.abs(right) < 1) return tr("REPOUSO", "IDLE");
  if (left > 0 && right > 0) return tr("AVANÇO", "FORWARD");
  if (left < 0 && right < 0) return tr("RÉ", "REVERSE");
  if (left < right) return tr("GIRO ESQ", "PIVOT L");
  if (left > right) return tr("GIRO DIR", "PIVOT R");
  return tr("ATIVO", "ACTIVE");
}

export function DrivetrainTelemetry({ data, lang, expanded = false }: Props) {
  const en = lang === "en";
  const tr = (pt: string, eng: string) => (en ? eng : pt);
  const fmt = (v: number | null | undefined, digits = 0) =>
    v == null
      ? "—"
      : v.toLocaleString(en ? "en" : "pt-BR", { maximumFractionDigits: digits });

  const pwmL = data?.power?.esquerda ?? 0;
  const pwmR = data?.power?.direita ?? 0;
  const nominal = data?.power?.nominal ?? 35;
  const ticks = data?.ticks ?? 0;
  const claw = data?.claw ?? "indefinida";
  const clawLabel =
    claw === "aberta"
      ? tr("Aberta", "Open")
      : claw === "fechada"
        ? tr("Fechada", "Closed")
        : tr("Indefinida", "Unknown");

  const trackState = (val: number) =>
    val > 1 ? "fwd" : val < -1 ? "rev" : "idle";

  const stateTag = motionLabel(pwmL, pwmR, tr);
  const encoderAngle = (ticks % 24) * 15;

  const pwmBars = [
    { key: "L", label: tr("Esteira E", "Left track"), val: pwmL },
    { key: "R", label: tr("Esteira D", "Right track"), val: pwmR },
  ];

  return (
    <div className={`driveModule${expanded ? " isExpanded" : ""}`}>
      <div className="instrumentHeader">
        <div>
          <div className="instrumentTitleRow">
            <h2>{tr("Tração & atuadores", "Drivetrain & actuators")}</h2>
            <span className={`instrumentBadge${Math.abs(pwmL) + Math.abs(pwmR) > 0 ? " isLive" : ""}`}>
              {stateTag}
            </span>
          </div>
          <p className="instrumentSub">
            {tr("Ponte L298N, encoder óptico e garra.", "L298N bridge, optical encoder & claw.")}
          </p>
        </div>
      </div>

      {/* Dual-Track Live Schematic */}
      <div className="driveSchematic">
        <div className={`driveTrack track-${trackState(pwmL)}`}>
          <span className="trackLabel">L</span>
          <div className="trackBelt">
            <div className="trackTreads" />
          </div>
          <strong className="trackPct">{fmt(pwmL, 0)}%</strong>
        </div>

        <div className="driveCore">
          {/* Articulated Claw Graphic */}
          <div className="clawMini" title={`${tr("Garra", "Claw")}: ${clawLabel}`}>
            <svg viewBox="0 0 64 32" aria-hidden="true">
              <motion.path
                d="M22 28 L14 14 L24 6"
                fill="none"
                stroke={claw === "fechada" ? "#f0c875" : "#79dec9"}
                strokeWidth="2.2"
                strokeLinecap="round"
                strokeLinejoin="round"
                style={{ transformOrigin: "22px 28px" }}
                animate={{ rotate: claw === "fechada" ? 18 : claw === "aberta" ? -10 : 0 }}
                transition={{ type: "spring", stiffness: 210, damping: 20 }}
              />
              <motion.path
                d="M42 28 L50 14 L40 6"
                fill="none"
                stroke={claw === "fechada" ? "#f0c875" : "#79dec9"}
                strokeWidth="2.2"
                strokeLinecap="round"
                strokeLinejoin="round"
                style={{ transformOrigin: "42px 28px" }}
                animate={{ rotate: claw === "fechada" ? -18 : claw === "aberta" ? 10 : 0 }}
                transition={{ type: "spring", stiffness: 210, damping: 20 }}
              />
              <rect x="20" y="25" width="24" height="5" rx="1.5" fill="#2c3330" />
            </svg>
            <span>{clawLabel}</span>
          </div>

          <div className="driveCoreMeta">
            <span>L298N</span>
            <small>{tr("nom.", "nom.")} {fmt(nominal, 0)}%</small>
          </div>
        </div>

        <div className={`driveTrack track-${trackState(pwmR)}`}>
          <span className="trackLabel">R</span>
          <div className="trackBelt">
            <div className="trackTreads" />
          </div>
          <strong className="trackPct">{fmt(pwmR, 0)}%</strong>
        </div>
      </div>

      {/* Center-Zero Bi-Directional PWM Gauges */}
      <div className="drivePwmList">
        {pwmBars.map((bar) => {
          const pct = clamp(bar.val / 2, -50, 50);
          const left = pct >= 0 ? 50 : 50 + pct;
          const width = Math.abs(pct);
          const color = bar.val < 0 ? "#f0c875" : "#79dec9";
          return (
            <div className="drivePwmRow" key={bar.key}>
              <div className="drivePwmHead">
                <span>PWM {bar.key}</span>
                <strong>{bar.val > 0 ? `+${fmt(bar.val, 0)}` : fmt(bar.val, 0)}%</strong>
              </div>
              <div className="drivePwmTrack">
                <i className="drivePwmZero" aria-hidden="true" />
                <motion.span
                  className="drivePwmFill"
                  style={{ backgroundColor: color }}
                  initial={false}
                  animate={{ left: `${left}%`, width: `${width}%` }}
                  transition={{ type: "spring", stiffness: 240, damping: 26 }}
                />
              </div>
            </div>
          );
        })}
      </div>

      {/* Optical Slotted Encoder Disc + Pulse Readout */}
      <div className="encoderBox">
        <div className="encoderDiscWrap" aria-hidden="true">
          <svg viewBox="0 0 56 56" className="encoderSvg">
            <circle cx="28" cy="28" r="24" fill="#101412" stroke="rgba(236,232,223,0.16)" strokeWidth="1" />
            <motion.g
              style={{ transformOrigin: "28px 28px" }}
              animate={{ rotate: encoderAngle }}
              transition={{ type: "spring", stiffness: 180, damping: 22 }}
            >
              {Array.from({ length: 12 }, (_, idx) => (
                <rect
                  key={idx}
                  x="26.8"
                  y="7"
                  width="2.4"
                  height="7"
                  rx="1"
                  fill={idx % 3 === 0 ? "#79dec9" : "#4b5752"}
                  transform={`rotate(${idx * 30} 28 28)`}
                />
              ))}
              <circle cx="28" cy="28" r="7" fill="#18201d" stroke="#79dec9" strokeWidth="1" />
            </motion.g>
            {/* Optical fork sensor indicator */}
            <rect x="24" y="1.5" width="8" height="4" rx="1" fill="#ece8df" opacity="0.85" />
          </svg>
        </div>
        <div className="encoderMeta">
          <span>{tr("Encoder óptico", "Optical encoder")}</span>
          <strong>
            {fmt(data?.ticks)} <small>{tr("pulsos", "pulses")}</small>
          </strong>
          <small>
            {data?.path ? `${Math.max(0, data.path.length - 1)} ${tr("passos", "steps")}` : "—"}
          </small>
        </div>
      </div>
    </div>
  );
}
