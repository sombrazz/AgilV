"use client";
import dynamic from "next/dynamic";
import { motion } from "framer-motion";
import { useState } from "react";
import type { Frame, Lang } from "../simulation";

const Mpu6050Canvas = dynamic(() => import("./Mpu6050Canvas"), {
  ssr: false,
  loading: () => <div className="mpuCanvasLoading">MPU-6050 3D…</div>,
});

export type TelemetrySample = {
  t: number;
  gyroZ: number;
  ax: number | null;
  ay: number | null;
  az: number | null;
  usFront: number | null;
  usLeft: number | null;
  usRight: number | null;
};

type Props = {
  data: Frame | null;
  history: TelemetrySample[];
  lang: Lang;
  real: boolean;
  expanded?: boolean;
};

function clamp(v: number, min: number, max: number) {
  return Math.max(min, Math.min(max, v));
}

function normalizeDeg(deg: number) {
  return ((deg % 360) + 360) % 360;
}

function buildSparkPath(
  values: (number | null)[],
  width: number,
  height: number,
  minVal: number,
  maxVal: number,
) {
  const valid = values
    .map((v, i) => ({ v, i }))
    .filter((item): item is { v: number; i: number } => item.v !== null);
  if (valid.length < 2) return "";
  const span = Math.max(1e-4, maxVal - minVal);
  const count = Math.max(values.length - 1, 1);
  return valid
    .map(({ v, i }, idx) => {
      const x = (i / count) * width;
      const norm = clamp((v - minVal) / span, 0, 1);
      const y = height - norm * (height - 8) - 4;
      return `${idx === 0 ? "M" : "L"}${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join(" ");
}

function AttitudeFallbackSvg({
  yawDeg,
  pitchDeg,
  rollDeg,
  gyroZ,
}: {
  yawDeg: number;
  pitchDeg: number;
  rollDeg: number;
  gyroZ: number;
}) {
  const pitchShift = clamp(pitchDeg * 1.4, -28, 28);
  return (
    <svg className="mpuFallbackSvg" viewBox="0 0 220 180" aria-hidden="true">
      <defs>
        <clipPath id="mpu-horizon-clip">
          <circle cx="110" cy="90" r="64" />
        </clipPath>
      </defs>
      <circle
        cx="110"
        cy="90"
        r="74"
        fill="none"
        stroke="rgba(236,232,223,0.12)"
        strokeWidth="1"
        strokeDasharray="3 4"
      />
      <g transform={`rotate(${-yawDeg} 110 90)`}>
        <polygon points="110,10 106,18 114,18" fill="#79dec9" />
      </g>
      <g clipPath="url(#mpu-horizon-clip)">
        <rect x="40" y="20" width="140" height="140" fill="#0e1615" />
        <g transform={`rotate(${rollDeg} 110 90) translate(0 ${pitchShift})`}>
          <rect x="20" y="90" width="180" height="90" fill="#182723" />
          <line x1="30" y1="90" x2="190" y2="90" stroke="#79dec9" strokeWidth="1.2" />
          <line x1="86" y1="72" x2="134" y2="72" stroke="rgba(236,232,223,0.35)" strokeWidth="0.8" />
          <line x1="86" y1="108" x2="134" y2="108" stroke="rgba(236,232,223,0.35)" strokeWidth="0.8" />
        </g>
      </g>
      <circle cx="110" cy="90" r="64" fill="none" stroke="rgba(121,222,201,0.38)" strokeWidth="1.2" />
      <path d="M84 90 H102 M118 90 H136 M110 85 V95" stroke="#ece8df" strokeWidth="1.4" />
      <text x="110" y="172" textAnchor="middle" fill="#8f9a94" fontSize="9" fontFamily="var(--mono)">
        ωz {gyroZ.toFixed(1)}°/s
      </text>
    </svg>
  );
}

export function Mpu6050Visualizer({
  data,
  history,
  lang,
  real,
  expanded = false,
}: Props) {
  const en = lang === "en";
  const tr = (pt: string, eng: string) => (en ? eng : pt);
  const [channel, setChannel] = useState<"gyro" | "accel">("gyro");

  const imu = data?.imu ?? null;
  const hasSixDof = !!imu && Array.isArray(imu.acel_g) && Array.isArray(imu.giro_graus_s);
  const gyroZ = hasSixDof ? imu.giro_graus_s[2] : (data?.gyro ?? 0);
  const accel = hasSixDof ? imu.acel_g : null;

  const pitchDeg = accel
    ? (Math.atan2(accel[0], Math.sqrt(accel[1] * accel[1] + accel[2] * accel[2])) * 180) /
      Math.PI
    : 0;
  const rollDeg = accel ? (Math.atan2(accel[1], accel[2]) * 180) / Math.PI : 0;
  const yawDeg = data?.pose ? normalizeDeg(data.pose[2]) : 0;

  const fmt = (v: number | null | undefined, digits = 2) => {
    if (v == null) return "—";
    const clean = Math.abs(v) < 0.005 ? 0 : v;
    return clean.toLocaleString(en ? "en" : "pt-BR", {
      minimumFractionDigits: digits,
      maximumFractionDigits: digits,
    });
  };

  const gyroValues = history.map((s) => s.gyroZ);
  const axValues = history.map((s) => s.ax);
  const ayValues = history.map((s) => s.ay);
  const azValues = history.map((s) => s.az);

  const waveW = 280;
  const waveH = expanded ? 104 : 74;
  const gyroPath = buildSparkPath(gyroValues, waveW, waveH, -140, 140);
  const axPath = buildSparkPath(axValues, waveW, waveH, -1.7, 1.7);
  const ayPath = buildSparkPath(ayValues, waveW, waveH, -1.7, 1.7);
  const azPath = buildSparkPath(azValues, waveW, waveH, -0.5, 2.1);

  const activeModeTag = !data
    ? tr("OFFLINE", "OFFLINE")
    : real
      ? hasSixDof
        ? "I²C 0x68 · 6-DOF"
        : tr("I²C 0x68 · EIXO Z", "I²C 0x68 · Z-AXIS")
      : "SIM · GY-521 6-DOF";

  const axisRows: {
    code: string;
    value: number | null;
    unit: string;
    max: number;
    color: string;
  }[] = [
    {
      code: "GX",
      value: hasSixDof ? imu.giro_graus_s[0] : null,
      unit: "°/s",
      max: 120,
      color: "#e68875",
    },
    {
      code: "GY",
      value: hasSixDof ? imu.giro_graus_s[1] : null,
      unit: "°/s",
      max: 120,
      color: "#9fd6c2",
    },
    {
      code: "GZ",
      value: data ? gyroZ : null,
      unit: "°/s",
      max: 120,
      color: "#79dec9",
    },
    {
      code: "AX",
      value: accel ? accel[0] : null,
      unit: "g",
      max: 1.5,
      color: "#e68875",
    },
    {
      code: "AY",
      value: accel ? accel[1] : null,
      unit: "g",
      max: 1.5,
      color: "#9fd6c2",
    },
    {
      code: "AZ",
      value: accel ? accel[2] : null,
      unit: "g",
      max: 1.5,
      color: "#f0c875",
    },
  ];

  return (
    <div className={`mpuModule${expanded ? " isExpanded" : ""}`}>
      <div className="mpuHeader">
        <div>
          <div className="instrumentTitleRow">
            <h2>MPU-6050 · IMU</h2>
            <span className={`instrumentBadge${data ? " isLive" : ""}`}>
              {activeModeTag}
            </span>
          </div>
          <p className="instrumentSub">
            {tr(
              "Atitude inercial, velocidade angular Z e aceleração linear (GY-521).",
              "Inertial attitude, Z angular velocity and linear acceleration (GY-521).",
            )}
          </p>
        </div>
        {imu?.temperatura_c != null && (
          <div className="mpuTempPill" title={tr("Temperatura interna do die MPU-6050", "MPU-6050 internal die temperature")}>
            <span>DIE</span>
            <strong>{fmt(imu.temperatura_c, 1)}°C</strong>
          </div>
        )}
      </div>

      <div className="mpuBody">
        {/* Interactive 3D GY-521 PCB Stage */}
        <div className="mpuStageWrap">
          <div className="mpuStageCorner tl" aria-hidden="true" />
          <div className="mpuStageCorner tr" aria-hidden="true" />
          <div className="mpuStageCorner bl" aria-hidden="true" />
          <div className="mpuStageCorner br" aria-hidden="true" />

          <div className="mpuCanvasBox" aria-label={tr("Representação 3D do módulo MPU-6050", "3D representation of MPU-6050 module")}>
            <Mpu6050Canvas
              yawDeg={yawDeg}
              pitchDeg={pitchDeg}
              rollDeg={rollDeg}
              gyroZ={gyroZ}
              accel={accel}
              active={!!data}
              hasSixDof={hasSixDof}
              fallback={
                <AttitudeFallbackSvg
                  yawDeg={yawDeg}
                  pitchDeg={pitchDeg}
                  rollDeg={rollDeg}
                  gyroZ={gyroZ}
                />
              }
            />
          </div>

          <div className="mpuStageHudTop">
            <span className="axisChip x">+X</span>
            <span className="axisChip y">+Y</span>
            <span className="axisChip z">+Z</span>
          </div>

          <div className="mpuAttitudeBar">
            <div>
              <span>YAW θ</span>
              <strong>{data?.pose ? `${fmt(yawDeg, 0)}°` : "—"}</strong>
            </div>
            <div>
              <span>PITCH</span>
              <strong>{hasSixDof ? `${fmt(pitchDeg, 1)}°` : "—"}</strong>
            </div>
            <div>
              <span>ROLL</span>
              <strong>{hasSixDof ? `${fmt(rollDeg, 1)}°` : "—"}</strong>
            </div>
          </div>
        </div>

        {/* Right / Bottom Live Waveforms & 6-DOF Axis Vector Bars */}
        <div className="mpuTelemetryCol">
          {/* Live Oscilloscope Waveform */}
          <div className="mpuWavePanel">
            <div className="mpuWaveHead">
              <span>
                {channel === "gyro"
                  ? tr("Oscilograma · Giro Z (°/s)", "Oscilloscope · Gyro Z (°/s)")
                  : tr("Oscilograma · Aceleração XYZ (g)", "Oscilloscope · Accel XYZ (g)")}
              </span>
              <div className="miniSwitch" role="group" aria-label={tr("Canal do gráfico", "Chart channel")}>
                <button
                  type="button"
                  aria-pressed={channel === "gyro"}
                  onClick={() => setChannel("gyro")}
                >
                  GYRO
                </button>
                <button
                  type="button"
                  aria-pressed={channel === "accel"}
                  disabled={!hasSixDof}
                  onClick={() => setChannel("accel")}
                >
                  ACCEL
                </button>
              </div>
            </div>

            <div className="mpuWaveViewport">
              <svg
                viewBox={`0 0 ${waveW} ${waveH}`}
                preserveAspectRatio="none"
                aria-hidden="true"
              >
                <defs>
                  <linearGradient id="mpu-gyro-fill" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor="#79dec9" stopOpacity="0.22" />
                    <stop offset="100%" stopColor="#79dec9" stopOpacity="0" />
                  </linearGradient>
                </defs>
                {/* Reference grid lines */}
                <line
                  x1="0"
                  y1={waveH / 2}
                  x2={waveW}
                  y2={waveH / 2}
                  stroke="rgba(236,232,223,0.14)"
                  strokeDasharray="3 4"
                  strokeWidth="0.9"
                />
                <line
                  x1="0"
                  y1={waveH * 0.22}
                  x2={waveW}
                  y2={waveH * 0.22}
                  stroke="rgba(236,232,223,0.06)"
                  strokeWidth="0.7"
                />
                <line
                  x1="0"
                  y1={waveH * 0.78}
                  x2={waveW}
                  y2={waveH * 0.78}
                  stroke="rgba(236,232,223,0.06)"
                  strokeWidth="0.7"
                />

                {channel === "gyro" && gyroPath && (
                  <>
                    <path
                      d={`${gyroPath} L${waveW},${waveH / 2} L0,${waveH / 2} Z`}
                      fill="url(#mpu-gyro-fill)"
                    />
                    <path
                      d={gyroPath}
                      fill="none"
                      stroke="#79dec9"
                      strokeWidth="1.6"
                      strokeLinejoin="round"
                      strokeLinecap="round"
                    />
                  </>
                )}

                {channel === "accel" && hasSixDof && (
                  <>
                    {axPath && (
                      <path
                        d={axPath}
                        fill="none"
                        stroke="#e68875"
                        strokeWidth="1.35"
                        strokeLinejoin="round"
                      />
                    )}
                    {ayPath && (
                      <path
                        d={ayPath}
                        fill="none"
                        stroke="#79dec9"
                        strokeWidth="1.35"
                        strokeLinejoin="round"
                      />
                    )}
                    {azPath && (
                      <path
                        d={azPath}
                        fill="none"
                        stroke="#f0c875"
                        strokeWidth="1.35"
                        strokeLinejoin="round"
                      />
                    )}
                  </>
                )}
              </svg>
              <div className="mpuWaveValue">
                {channel === "gyro"
                  ? `${fmt(data ? gyroZ : null, 1)} °/s`
                  : accel
                    ? `|a| ${fmt(Math.hypot(accel[0], accel[1], accel[2]), 2)} g`
                    : "—"}
              </div>
            </div>
          </div>

          {/* 6-Axis Center-Zero Vector Gauges */}
          <div className="mpuAxesGrid">
            {axisRows.map((axis) => {
              const pct =
                axis.value == null
                  ? 0
                  : clamp((axis.value / axis.max) * 50, -50, 50);
              const left = pct >= 0 ? 50 : 50 + pct;
              const width = Math.abs(pct);
              return (
                <div className="mpuAxisRow" key={axis.code}>
                  <span className="mpuAxisCode">{axis.code}</span>
                  <div className="mpuAxisTrack">
                    <i className="mpuAxisCenter" aria-hidden="true" />
                    <motion.span
                      className="mpuAxisFill"
                      style={{ backgroundColor: axis.color }}
                      initial={false}
                      animate={{ left: `${left}%`, width: `${width}%` }}
                      transition={{ type: "spring", stiffness: 260, damping: 28 }}
                    />
                  </div>
                  <strong className="mpuAxisVal">
                    {axis.value == null ? "—" : fmt(axis.value, axis.unit === "g" ? 2 : 1)}
                    <small>{axis.value != null ? axis.unit : ""}</small>
                  </strong>
                </div>
              );
            })}
          </div>

          {expanded && (
            <div className="mpuSpecsStrip">
              <div>
                <span>BUS</span>
                <strong>I²C · 0x68</strong>
              </div>
              <div>
                <span>FS GYRO</span>
                <strong>±250 °/s</strong>
              </div>
              <div>
                <span>FS ACCEL</span>
                <strong>±2 g</strong>
              </div>
              <div>
                <span>|a| MAG</span>
                <strong>
                  {accel
                    ? `${fmt(Math.hypot(accel[0], accel[1], accel[2]), 2)} g`
                    : "—"}
                </strong>
              </div>
            </div>
          )}

          {real && data && !hasSixDof && (
            <p className="instrumentNote">
              {tr(
                "API do Pi envia atualmente apenas o eixo Z (gyro). Eixos AX/AY/AZ e pitch/roll aguardam publicação 6-DOF.",
                "Pi API currently publishes Z-axis gyro only. AX/AY/AZ and pitch/roll await 6-DOF stream.",
              )}
            </p>
          )}
        </div>
      </div>
    </div>
  );
}
