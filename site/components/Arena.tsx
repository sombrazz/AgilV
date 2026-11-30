"use client";
import { useState } from "react";
import dynamic from "next/dynamic";
import { motion } from "framer-motion";
import type { Cell, Frame, Lang } from "./simulation";

const Map3D = dynamic(() => import("./Map3D"), {
  ssr: false,
  loading: () => (
    <div className="arena3d arenaView3d arenaViewLoading" role="status">
      3D CAD…
    </div>
  ),
});

type ViewMode = "3d" | "2d" | "split";
type CubeFrame = Frame & { cube_source?: string | null };
export type DistanceTelemetry = {
  traveledCm: number;
  straightCm: number;
  originCm: [number, number];
  deltaTicks: number;
  cmPerPulse: number | null;
  zeroed: boolean;
};
type ArenaProps = {
  data: Frame | null;
  lang: Lang;
  cube?: Cell | null;
  cubeLabel?: string;
  cubeEstimated?: boolean;
  distance?: DistanceTelemetry | null;
  onResetDistance?: () => void;
};
type Map2DProps = {
  data: Frame | null;
  cube: Cell | null;
  cubeLabel: string;
  cubeEstimated: boolean;
  lang: Lang;
  trail: boolean;
  distance?: DistanceTelemetry | null;
  isometric?: boolean;
  defineGrid?: boolean;
};

const WIDTH = 680;
const HEIGHT = 420;
const GRID_ID = "agilv-arena-grid";
const EMPTY_LABEL = "";

function formatCm(value: number, en: boolean) {
  return `${value.toLocaleString(en ? "en" : "pt-BR", {
    minimumFractionDigits: 1,
    maximumFractionDigits: 1,
  })} cm`;
}

function cellKey([x, y]: Cell) {
  return `${x},${y}`;
}

function polygonPoints(points: Cell[]) {
  return points.map((point) => point.map((v) => v.toFixed(1)).join(",")).join(" ");
}

function beamColor(cm: number | null, ok: boolean) {
  if (!ok || cm == null) return "rgba(121, 222, 201, 0.16)";
  if (cm <= 18) return "#e68875";
  if (cm <= 45) return "#f0c875";
  return "#79dec9";
}

function IsoPrism({
  base,
  lift,
  prefix,
  estimated = false,
}: {
  base: Cell[];
  lift: number;
  prefix: "arena2Wall" | "arena2Cube";
  estimated?: boolean;
}) {
  const top = base.map(([x, y]) => [x, y - lift] as Cell);
  const faces = base
    .map((point, index) => {
      const next = base[(index + 1) % base.length];
      return {
        points: [point, next, top[(index + 1) % base.length], top[index]],
        depth: (point[1] + next[1]) / 2,
      };
    })
    .sort((a, b) => b.depth - a.depth)
    .slice(0, 2);
  return (
    <g>
      {faces.map((face, index) => (
        <polygon
          key={index}
          className={`${prefix}Side ${prefix}Side${index}`}
          points={polygonPoints(face.points)}
        />
      ))}
      <polygon
        className={`${prefix}Top${estimated ? " arena2Estimated" : ""}`}
        points={polygonPoints(top)}
      />
    </g>
  );
}

function Arena2D({
  data,
  cube,
  cubeLabel,
  cubeEstimated,
  lang,
  trail,
  distance = null,
  isometric = false,
  defineGrid = true,
}: Map2DProps) {
  const en = lang === "en";
  const pose = data?.pose ?? null;
  const anchors: Cell[] = data
    ? [[0, 0], ...data.free, ...data.walls, ...data.path]
    : [];
  if (cube) anchors.push(cube);
  if (pose) anchors.push([pose[0] / 15, pose[1] / 15]);
  if (distance?.zeroed) {
    anchors.push([distance.originCm[0] / 15, distance.originCm[1] / 15]);
  }
  if (!anchors.length) anchors.push([-4, -3], [4, 3]);

  const cellBounds = anchors.reduce(
    (bounds, [x, y]) => ({
      minX: Math.min(bounds.minX, x),
      maxX: Math.max(bounds.maxX, x),
      minY: Math.min(bounds.minY, y),
      maxY: Math.max(bounds.maxY, y),
    }),
    { minX: Infinity, maxX: -Infinity, minY: Infinity, maxY: -Infinity },
  );
  const corners = anchors.flatMap(([x, y]): Cell[] => [
    [x - 0.5, y - 0.5],
    [x + 0.5, y - 0.5],
    [x + 0.5, y + 0.5],
    [x - 0.5, y + 0.5],
  ]);
  const raw = ([x, y]: Cell): Cell =>
    isometric ? [(x - y) * 0.72, -(x + y) * 0.43] : [x, -y];
  const projected = corners.map(raw);
  const rawBounds = projected.reduce(
    (bounds, [x, y]) => ({
      minX: Math.min(bounds.minX, x),
      maxX: Math.max(bounds.maxX, x),
      minY: Math.min(bounds.minY, y),
      maxY: Math.max(bounds.maxY, y),
    }),
    { minX: Infinity, maxX: -Infinity, minY: Infinity, maxY: -Infinity },
  );
  const rawWidth = Math.max(rawBounds.maxX - rawBounds.minX, 5);
  const rawHeight = Math.max(rawBounds.maxY - rawBounds.minY, 4);
  const scale = Math.min(
    54,
    (WIDTH - 68) / rawWidth,
    (HEIGHT - 68 - (isometric ? 18 : 0)) / rawHeight,
  );
  const middleX = (rawBounds.minX + rawBounds.maxX) / 2;
  const middleY = (rawBounds.minY + rawBounds.maxY) / 2;
  const wallLift = isometric ? Math.min(18, scale * 0.72) : 0;
  const xy = (x: number, y: number): Cell => {
    const point = raw([x, y]);
    return [
      WIDTH / 2 + (point[0] - middleX) * scale,
      HEIGHT / 2 + (point[1] - middleY) * scale + (isometric ? 8 : 0),
    ];
  };
  const tile = ([x, y]: Cell, size = 0.94): Cell[] => {
    const half = size / 2;
    return [
      xy(x - half, y - half),
      xy(x + half, y - half),
      xy(x + half, y + half),
      xy(x - half, y + half),
    ];
  };
  const gridStart = xy(-0.5, 0.5);
  const gridPath: string[] = [];
  if (isometric) {
    const x0 = Math.floor(cellBounds.minX - 1.5) + 0.5;
    const x1 = Math.ceil(cellBounds.maxX + 1.5) - 0.5;
    const y0 = Math.floor(cellBounds.minY - 1.5) + 0.5;
    const y1 = Math.ceil(cellBounds.maxY + 1.5) - 0.5;
    for (let x = x0; x <= x1; x += 1) {
      const a = xy(x, y0);
      const b = xy(x, y1);
      gridPath.push(`M${a[0]},${a[1]}L${b[0]},${b[1]}`);
    }
    for (let y = y0; y <= y1; y += 1) {
      const a = xy(x0, y);
      const b = xy(x1, y);
      gridPath.push(`M${a[0]},${a[1]}L${b[0]},${b[1]}`);
    }
  }
  const origin = xy(0, 0);
  const originXTip = xy(1.15, 0);
  const originYTip = xy(0, 1.15);
  const heading = ((pose?.[2] ?? 0) * Math.PI) / 180;
  const robotPoint = (forward: number, side: number): Cell =>
    xy(
      (pose?.[0] ?? 0) / 15 + forward * Math.cos(heading) - side * Math.sin(heading),
      (pose?.[1] ?? 0) / 15 + forward * Math.sin(heading) + side * Math.cos(heading),
    );
  const sortedWalls = data
    ? [...data.walls].sort((a, b) => b[0] + b[1] - (a[0] + a[1]))
    : [];

  const refPt =
    pose && distance
      ? xy(distance.originCm[0] / 15, distance.originCm[1] / 15)
      : null;
  const robPt = pose ? robotPoint(0, 0) : null;
  const segPx =
    refPt && robPt ? Math.hypot(robPt[0] - refPt[0], robPt[1] - refPt[1]) : 0;
  const distFromOriginPx = robPt
    ? Math.hypot(robPt[0] - origin[0], robPt[1] - origin[1])
    : 0;
  const showChordLine = Boolean(
    pose && distance && distance.straightCm >= 3 && segPx >= 14 && refPt && robPt,
  );
  const showChordLabel = Boolean(
    showChordLine &&
      distance &&
      Math.abs(distance.traveledCm - distance.straightCm) >= 3 &&
      segPx >= 64,
  );
  const showRobotDistPill = Boolean(
    pose && distance && robPt && distance.traveledCm >= 0.5 && distFromOriginPx >= 26,
  );
  const robotPillText =
    distance && showRobotDistPill
      ? `${formatCm(distance.traveledCm, en)} · ${distance.deltaTicks}p`
      : "";
  const robotPillW = Math.max(66, robotPillText.length * 6.1 + 14);
  const robotPillX = robPt
    ? Math.min(Math.max(robPt[0], robotPillW / 2 + 10), WIDTH - robotPillW / 2 - 10)
    : 0;
  const robotPillY = robPt ? Math.max(24, robPt[1] - 22) : 0;

  const sonarCones =
    !isometric && data && pose
      ? (
          [
            ["frente", 0, data.claw === "fechada"],
            ["esquerda", Math.PI / 2, false],
            ["direita", -Math.PI / 2, false],
          ] as const
        ).map(([side, offset, occluded]) => {
          const reading = data.us[side];
          const ok = !occluded && reading.estado === "ok" && reading.cm != null;
          const distCells = ok ? Math.min(reading.cm!, 150) / 15 : occluded ? 0.3 : 3.2;
          const ang = heading + offset;
          const spread = 0.23;
          const rx = pose[0] / 15;
          const ry = pose[1] / 15;
          const p0 = xy(rx, ry);
          const p1 = xy(rx + distCells * Math.cos(ang - spread), ry + distCells * Math.sin(ang - spread));
          const p2 = xy(rx + distCells * Math.cos(ang + spread), ry + distCells * Math.sin(ang + spread));
          return {
            side,
            ok,
            color: beamColor(reading.cm, ok),
            poly: polygonPoints([p0, p1, p2]),
            edge: polygonPoints([p1, p2]),
          };
        })
      : [];

  const description = !data
    ? en
      ? "No telemetry frame. No robot pose or arena cells are inferred."
      : "Sem frame de telemetria. Nenhuma pose ou célula da arena é inferida."
    : en
      ? `${data.free.length} observed free cells, ${data.walls.length} obstacles and ${data.path.length} trail points. ${pose ? "Robot pose available." : "Robot pose unavailable; no robot marker is drawn."}`
      : `${data.free.length} células livres observadas, ${data.walls.length} obstáculos e ${data.path.length} pontos de trajeto. ${pose ? "Pose do robô disponível." : "Pose indisponível; nenhum marcador de robô é desenhado."}`;

  return (
    <svg
      className={`arena2Map${isometric ? " arena2MapIso" : ""}`}
      viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
      preserveAspectRatio="xMidYMid meet"
      role="img"
      aria-label={
        isometric
          ? en
            ? "Isometric fallback of the telemetry map"
            : "Fallback isométrico do mapa de telemetria"
          : en
            ? "Top view of the telemetry map"
            : "Vista superior do mapa de telemetria"
      }
    >
      <title>{en ? "AgilV telemetry map" : "Mapa de telemetria AgilV"}</title>
      <desc>{description}</desc>
      {defineGrid && (
        <defs>
          <pattern
            id={GRID_ID}
            width={scale}
            height={scale}
            patternUnits="userSpaceOnUse"
            patternTransform={`translate(${gridStart[0]} ${gridStart[1]})`}
          >
            <path
              d={`M${scale} 0H0V${scale}`}
              fill="none"
              stroke="#1d2a25"
              strokeWidth="0.7"
            />
          </pattern>
        </defs>
      )}
      <rect className="arena2Background" width={WIDTH} height={HEIGHT} />
      {!isometric && <rect width={WIDTH} height={HEIGHT} fill={`url(#${GRID_ID})`} />}
      {isometric && <path className="arena2IsoGrid" d={gridPath.join(" ")} />}
      {data && (
        <>
          <g aria-label={en ? "Observed free cells" : "Células livres observadas"}>
            {data.free.map((cell) => (
              <polygon
                className="arena2Free"
                key={cellKey(cell)}
                points={polygonPoints(tile(cell))}
              />
            ))}
          </g>
          <g aria-label={en ? "Observed obstacles" : "Obstáculos observados"}>
            {sortedWalls.map((cell) =>
              isometric ? (
                <IsoPrism
                  key={cellKey(cell)}
                  base={tile(cell, 0.92)}
                  lift={wallLift}
                  prefix="arena2Wall"
                />
              ) : (
                <polygon
                  className="arena2WallTop"
                  key={cellKey(cell)}
                  points={polygonPoints(tile(cell, 0.9))}
                />
              ),
            )}
          </g>
          {/* Ultrasonic live beam cones in 2D top view */}
          {sonarCones.length > 0 && (
            <g aria-hidden="true">
              {sonarCones.map((cone) => (
                <g key={cone.side}>
                  <polygon
                    points={cone.poly}
                    fill={cone.color}
                    fillOpacity={cone.ok ? 0.14 : 0.04}
                  />
                  {cone.ok && (
                    <polyline
                      points={cone.edge}
                      fill="none"
                      stroke={cone.color}
                      strokeWidth="2"
                      strokeLinecap="round"
                    />
                  )}
                </g>
              ))}
            </g>
          )}
          {trail && data.path.length > 1 && (
            <polyline
              className="arena2Trail"
              points={polygonPoints(data.path.map(([x, y]) => xy(x, y)))}
            />
          )}
          {distance?.zeroed && refPt && (
            <g className="arena2ZeroRef">
              <circle cx={refPt[0]} cy={refPt[1]} r="4" />
              <text x={refPt[0] + 8} y={refPt[1] - 6}>
                0 cm
              </text>
            </g>
          )}
          {showChordLine && refPt && robPt && (
            <g aria-hidden="true">
              <line
                className="arena2DistLine"
                x1={refPt[0]}
                y1={refPt[1]}
                x2={robPt[0]}
                y2={robPt[1]}
              />
              {showChordLabel && distance && (
                <text
                  className="arena2DistLineLabel"
                  x={(refPt[0] + robPt[0]) / 2}
                  y={(refPt[1] + robPt[1]) / 2 - 6}
                  textAnchor="middle"
                >
                  {formatCm(distance.straightCm, en)}
                </text>
              )}
            </g>
          )}
          <g className="arena2Origin">
            <line x1={origin[0]} y1={origin[1]} x2={originXTip[0]} y2={originXTip[1]} stroke="#e68875" strokeWidth="1.2" opacity="0.7" />
            <line x1={origin[0]} y1={origin[1]} x2={originYTip[0]} y2={originYTip[1]} stroke="#79dec9" strokeWidth="1.2" opacity="0.7" />
            <circle cx={origin[0]} cy={origin[1]} r="5.5" />
            <text x={origin[0] + 10} y={origin[1] + 18}>
              {en ? "Origin (0,0)" : "Origem (0,0)"}
            </text>
          </g>
        </>
      )}
      {cube && (
        <g className="arena2Cube">
          {isometric ? (
            <IsoPrism
              base={tile(cube, 0.78)}
              lift={wallLift * 0.8}
              prefix="arena2Cube"
              estimated={cubeEstimated}
            />
          ) : (
            <polygon
              className={`arena2CubeTop${cubeEstimated ? " arena2Estimated" : ""}`}
              points={polygonPoints(tile(cube, 0.78))}
            />
          )}
          <text
            className="arena2CubeLabel"
            x={xy(...cube)[0]}
            y={xy(...cube)[1] - (isometric ? wallLift * 0.8 + 12 : 14)}
            textAnchor="middle"
          >
            {cubeLabel}
          </text>
        </g>
      )}
      {pose && (
        <g className="arena2Robot">
          <title>
            {en ? "Robot heading" : "Orientação do robô"}: {pose[2]}°
          </title>
          <circle
            cx={robotPoint(0, 0)[0]}
            cy={robotPoint(0, 0)[1]}
            r={Math.max(10, scale * 0.56)}
            fill="none"
            stroke="rgba(121, 222, 201, 0.25)"
            strokeWidth="1"
            strokeDasharray="3 3"
          />
          <polygon
            points={polygonPoints([
              robotPoint(0.62, 0),
              robotPoint(-0.38, 0.36),
              robotPoint(-0.22, 0),
              robotPoint(-0.38, -0.36),
            ])}
          />
          <circle cx={robotPoint(0, 0)[0]} cy={robotPoint(0, 0)[1]} r="2.2" />
          {showRobotDistPill && (
            <g className="arena2DistPill" aria-hidden="true">
              <rect
                x={robotPillX - robotPillW / 2}
                y={robotPillY - 11}
                width={robotPillW}
                height={18}
                rx={3.5}
              />
              <text x={robotPillX} y={robotPillY + 1} textAnchor="middle">
                {robotPillText}
              </text>
            </g>
          )}
        </g>
      )}
      {!data && (
        <text
          className="arena2Empty"
          x={WIDTH / 2}
          y={cube ? 32 : HEIGHT / 2}
          textAnchor="middle"
        >
          {cube
            ? en
              ? "No Frame; showing only the supplied cube estimate."
              : "Sem Frame; exibindo somente a estimativa de cubo fornecida."
            : en
              ? "Awaiting telemetry. No map data is simulated."
              : "Aguardando telemetria. Nenhum dado do mapa é simulado."}
        </text>
      )}
      {data && !pose && (
        <text className="arena2NoPose" x={WIDTH / 2} y={HEIGHT - 16} textAnchor="middle">
          {en
            ? "Pose unavailable: robot marker omitted."
            : "Pose indisponível: marcador do robô omitido."}
        </text>
      )}
    </svg>
  );
}

const ARENA_STYLES = `
.arena2{--arena2-accent:#79dec9;--arena2-cube:#f0c875;min-width:0;container-type:inline-size;color:#d8ded9}
.arena2Head{display:flex;align-items:center;justify-content:space-between;gap:14px;padding:0 0 14px}
.arena2Head h2{margin:0;font-size:15px;font-weight:500;letter-spacing:-.025em;color:#ece8df}
.arena2Status{display:flex;align-items:center;gap:8px;margin:4px 0 0;color:#8e9993;font:10px/1.4 var(--mono);letter-spacing:.04em}
.arena2StatusDot{width:6px;height:6px;flex:none;border-radius:50%;background:#59615c}
.arena2StatusDot[data-ready="true"]{background:var(--arena2-accent);box-shadow:0 0 8px rgba(121,222,201,.55)}
.arena2Modes{position:relative;display:inline-flex;padding:3px;border:1px solid rgba(236,232,223,.12);border-radius:999px;background:#090b0a}
.arena2Modes button{position:relative;z-index:1;min-width:46px;min-height:32px;padding:6px 13px;border-radius:999px;color:#939c97;font:10px var(--mono);letter-spacing:.08em;text-transform:uppercase;transition:color .2s ease}
.arena2Modes button[aria-pressed="true"]{color:#0b0d0c}
.arena2ModesPill{position:absolute;inset:0;z-index:-1;border-radius:999px;background:#ece8df}
.arena2 button:focus-visible{outline:1.5px solid var(--arena2-accent);outline-offset:2px}
.arena2Readout{display:flex;flex-wrap:wrap;align-items:center;gap:6px 10px;padding:0 0 12px;color:#99a39d;font:10px/1.5 var(--mono);letter-spacing:.03em}
.arena2ReadoutChip{display:inline-flex;align-items:center;flex-wrap:wrap;gap:6px;padding:4px 9px;border:1px solid rgba(236,232,223,.09);border-radius:4px;background:rgba(255,255,255,.02);color:#d2d8d4}
.arena2ReadoutChip b{color:#ece8df;font-weight:500}
.arena2DistChip{border-color:rgba(121,222,201,.28);background:rgba(121,222,201,.06)}
.arena2DistChip b{color:#9ef0de}
.arena2ChipSep{color:#5e6c65}
.arena2ResetDistBtn{min-height:26px;padding:4px 9px;border:1px solid rgba(121,222,201,.28);border-radius:4px;background:rgba(121,222,201,.06);color:#9ef0de;font:9.5px var(--mono);letter-spacing:.04em;cursor:pointer;transition:background .2s ease,border-color .2s ease,color .2s ease}
.arena2ResetDistBtn:hover{background:rgba(121,222,201,.14);border-color:rgba(121,222,201,.55);color:#fff}
.arena2ResetDistBtn:disabled{opacity:.42;cursor:default}
.arena2Split,.arena2Views{min-width:0}
.arena2Split{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}
.arena2Pane,.arenaView{min-width:0}
.arenaViewBar{display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px;min-height:32px;margin-bottom:6px}
.arena2PaneLabel,.arenaViewLabel{display:flex;align-items:center;gap:6px;color:#828e88;font:9px/1.4 var(--mono);letter-spacing:.12em;text-transform:uppercase}
.map3dHudControls{display:flex;align-items:center;flex-wrap:wrap;gap:6px}
.map3dPillGroup{display:inline-flex;padding:2px;border:1px solid rgba(236,232,223,.11);border-radius:4px;background:#0a0d0c}
.map3dPillGroup button{min-height:24px;padding:3px 8px;border-radius:3px;color:#8b9590;font:9px var(--mono);letter-spacing:.08em;transition:background .2s ease,color .2s ease}
.map3dPillGroup button:hover{color:#ece8df}
.map3dPillGroup button[aria-pressed="true"]{background:rgba(121,222,201,.16);color:#79dec9}
.arena2MapFrame{position:relative;isolation:isolate;overflow:hidden;border:1px solid rgba(236,232,223,.1);border-radius:6px;background:#080c0b}
.arena2MapFrame>.arena2Map{border:0;border-radius:0}
.arena2Map{display:block;width:100%;height:clamp(320px,50vh,500px);min-height:260px;border:1px solid rgba(236,232,223,.1);border-radius:6px;background:#080c0b}
.arena2Split .arena2Map{height:clamp(270px,42vh,420px)}
.arena2Background{fill:#080c0b}
.arena2IsoGrid{fill:none;stroke:#1f2c27;stroke-width:.7}
.arena2Free{fill:#16241f;stroke:#2f473e;stroke-width:.65}
.arena2WallTop{fill:#5a6963;stroke:#94a79f;stroke-width:.8}
.arena2WallSide{fill:#333f3a;stroke:#5f6f68;stroke-width:.45}
.arena2WallSide1{fill:#43504a}
.arena2Trail{fill:none;stroke:var(--arena2-accent);stroke-width:2.1;stroke-linecap:round;stroke-linejoin:round;stroke-dasharray:5 4}
.arena2DistLine{stroke:rgba(236,232,223,.48);stroke-width:1.25;stroke-dasharray:2 3}
.arena2DistLineLabel{fill:#dcd8cf;font:9px var(--mono);paint-order:stroke;stroke:#080c0b;stroke-width:3px}
.arena2ZeroRef circle{fill:#080c0b;stroke:var(--arena2-accent);stroke-width:1.4}
.arena2ZeroRef text{fill:#9ef0de;font:8.5px var(--mono);paint-order:stroke;stroke:#080c0b;stroke-width:3px}
.arena2DistPill rect{fill:rgba(8,12,11,.88);stroke:rgba(121,222,201,.5);stroke-width:1}
.arena2DistPill text{fill:#9ef0de;font:9.5px var(--mono);letter-spacing:.03em}
.arena2Origin circle{fill:#080c0b;stroke:#ece8df;stroke-width:1.4}
.arena2Origin text{fill:#c5cec8;font:9.5px var(--mono);paint-order:stroke;stroke:#080c0b;stroke-width:3px}
.arena2CubeTop{fill:rgba(240,200,117,.28);stroke:var(--arena2-cube);stroke-width:1.8}
.arena2CubeSide{fill:#8b713d;stroke:#d9b969;stroke-width:.6}
.arena2CubeSide1{fill:#aa8949}
.arena2Estimated{stroke-dasharray:4 3}
.arena2CubeLabel{fill:#f5d896;font:9.5px var(--mono);paint-order:stroke;stroke:#080c0b;stroke-width:3px}
.arena2Robot polygon{fill:var(--arena2-accent);stroke:#06100d;stroke-width:1.3}
.arena2Robot circle:last-child{fill:#f4fff9}
.arena2Empty,.arena2NoPose{fill:#9aa69f;font:11.5px var(--mono);paint-order:stroke;stroke:#080c0b;stroke-width:3px}
.arena2NoPose{font-size:10px}
.arena2Legend{display:flex;align-items:center;flex-wrap:wrap;gap:10px 15px;margin:12px 0 0;padding-top:11px;border-top:1px solid rgba(236,232,223,.075);color:#8f9993;font:9.5px/1.4 var(--mono);letter-spacing:.03em}
.arena2Legend>span{display:inline-flex;align-items:center;gap:6px}
.arena2Key{display:inline-block;width:10px;height:10px;flex:none;border:1px solid #3c544b;border-radius:1.5px;background:#16241f}
.arena2KeyWall{background:#5a6963;border-color:#94a79f}
.arena2KeyCube{background:rgba(240,200,117,.28);border-color:#f0c875}
.arena2KeyOrigin{border-radius:50%;background:transparent;border-color:#ece8df}
.arena2KeyRobot{width:0;height:0;border:5px solid transparent;border-left:9px solid var(--arena2-accent);border-right:0;background:transparent}
.arena2KeyTrail{width:14px;height:0;border:0;border-top:2px dashed var(--arena2-accent);background:transparent}
.arena2TrailButton{min-height:28px;padding:4px 8px;border:1px solid rgba(236,232,223,.12);border-radius:4px;color:#c5cfc9;font:9.5px var(--mono);transition:border-color .2s ease,color .2s ease}
.arena2TrailButton:hover{border-color:rgba(121,222,201,.45);color:#fff}
.arena2Scale{margin-left:auto;color:#7a857f;font:9.5px var(--mono)}
.arenaView3d{position:relative;isolation:isolate;z-index:1;width:100%;height:clamp(320px,50vh,500px);min-height:260px;max-height:none;aspect-ratio:auto;border:1px solid rgba(236,232,223,.11);border-radius:6px;background:radial-gradient(ellipse at 50% 42%,#0e1613 0%,#080c0b 74%);overflow:hidden}
.arena2Split .arenaView3d{height:clamp(270px,42vh,420px)}
.arenaView3d>.arena2Map{height:100%;min-height:0;border:0}
.arenaViewNote{margin:8px 0 0;color:#76817b;font:9.5px/1.55 var(--mono)}
.arenaViewLoading{display:grid;place-items:center;color:#99a69f;font:10.5px var(--mono);letter-spacing:.12em}
.arenaViewEmpty{position:absolute;inset:0;display:grid;place-items:center;padding:24px;pointer-events:none;color:#a8b4ad;font:11px var(--mono);text-align:center}
.map3dLabelLayer{position:absolute;inset:0;z-index:2;pointer-events:none;overflow:hidden}
.map3dProjectedLabel{position:absolute;top:0;left:0;opacity:0;will-change:transform}
.arenaViewOriginLabel,.arenaViewCubeLabel,.arenaViewDistLabel{padding:3px 7px;border:1px solid rgba(236,232,223,.16);border-radius:3px;background:rgba(8,12,11,.84);backdrop-filter:blur(6px);color:#dcd8cf;font:8.5px var(--mono);letter-spacing:.09em;white-space:nowrap}
.arenaViewCubeLabel{border-color:rgba(240,200,117,.45);color:#f5d896}
.arenaViewDistLabel{border-color:rgba(121,222,201,.48);color:#9ef0de;letter-spacing:.05em}
.mapDistanceHud{position:absolute;top:12px;left:12px;z-index:4;display:flex;flex-wrap:wrap;align-items:center;gap:4px 10px;max-width:calc(100% - 24px);padding:5px 9px;border:1px solid rgba(121,222,201,.28);border-radius:4px;background:rgba(8,12,11,.8);backdrop-filter:blur(8px);color:#8ea199;font:9px var(--mono);letter-spacing:.06em;pointer-events:none}
.mapDistanceHud b{color:#ece8df;font-weight:500}
.mapDistanceMain b{color:#9ef0de}
.map3dCornerTelemetry{position:absolute;left:12px;bottom:12px;z-index:4;display:flex;flex-wrap:wrap;gap:4px 10px;max-width:calc(100% - 24px);padding:5px 9px;border:1px solid rgba(236,232,223,.1);border-radius:4px;background:rgba(8,12,11,.74);backdrop-filter:blur(8px);color:#85918b;font:9px var(--mono);letter-spacing:.08em;pointer-events:none}
.map3dCornerTelemetry b{color:#ece8df;font-weight:500}
.hudReticle{position:absolute;z-index:3;width:10px;height:10px;pointer-events:none;border-color:rgba(121,222,201,.36);border-style:solid;border-width:0}
.hudReticle.tl{top:8px;left:8px;border-top-width:1px;border-left-width:1px}
.hudReticle.tr{top:8px;right:8px;border-top-width:1px;border-right-width:1px}
.hudReticle.bl{bottom:8px;left:8px;border-bottom-width:1px;border-left-width:1px}
.hudReticle.br{bottom:8px;right:8px;border-bottom-width:1px;border-right-width:1px}
@container (max-width:700px){.arena2Split{grid-template-columns:1fr}.arena2Head{align-items:flex-start;flex-direction:column}.arena2Modes{width:100%}.arena2Modes button{flex:1}.arena2Scale{margin-left:0}.arena2Map,.arenaView3d{height:310px}.arena2Split .arena2Map,.arena2Split .arenaView3d{height:270px}}
`;

export function Arena({
  data,
  lang,
  cube,
  cubeLabel,
  cubeEstimated: estimatedProp,
  distance = null,
  onResetDistance,
}: ArenaProps) {
  const [view, setView] = useState<ViewMode>("3d");
  const [trail, setTrail] = useState(true);
  const en = lang === "en";
  const tr = (pt: string, eng: string) => (en ? eng : pt);
  const selectedCube = cube !== undefined ? cube : data?.cube ?? null;
  const cubeSource = (data as CubeFrame | null)?.cube_source ?? "";
  const cubeEstimated = estimatedProp ??
    (cube !== undefined || /estim|approx|odometr|triangul/i.test(cubeSource));
  const resolvedCubeLabel =
    cubeLabel ??
    (selectedCube
      ? cubeEstimated
        ? tr("Cubo estimado", "Estimated cube")
        : tr("Cubo", "Cube")
      : EMPTY_LABEL);
  const pose = data?.pose ?? null;
  const number = (value: number) =>
    value.toLocaleString(en ? "en" : "pt-BR", { maximumFractionDigits: 1 });
  const cmScale = (value: number) =>
    value.toLocaleString(en ? "en" : "pt-BR", { maximumFractionDigits: 2 });
  const modeLabels = {
    manual: "Manual",
    assistido: tr("Assistido", "Assisted"),
    missao: tr("Missão", "Mission"),
    tabuleiro: tr("Assistido", "Assisted"),
  };
  const phaseLabels: Record<string, string> = {
    idle: tr("Em espera", "Standby"),
    explorando: tr("Explorando", "Exploring"),
    sem_passagens: tr("Sem novas passagens", "No new passages"),
    limite_exploracao: tr("Limite de exploração", "Exploration limit"),
    cancelada: tr("Cancelada", "Canceled"),
    bloqueada: tr("Bloqueada", "Blocked"),
    search: tr("Explorando", "Exploring"),
    align: tr("Alinhando", "Aligning"),
    return: tr("Retornando", "Returning"),
    done: tr("Concluído", "Done"),
    blocked: tr("Bloqueado", "Blocked"),
  };
  const map2D = (isometric = false, defineGrid = true) => (
    <Arena2D
      data={data}
      cube={selectedCube}
      cubeLabel={resolvedCubeLabel}
      cubeEstimated={cubeEstimated}
      lang={lang}
      trail={trail}
      distance={distance}
      isometric={isometric}
      defineGrid={defineGrid}
    />
  );

  return (
    <section className="mapPanel arena2" aria-label={tr("Mapa de telemetria", "Telemetry map")}>
      <style>{ARENA_STYLES}</style>
      <div className="arena2Head">
        <div>
          <h2>{tr("Mapa tático espacial · 3D / 2D", "Spatial tactical map · 3D / 2D")}</h2>
          <p className="arena2Status" role="status" aria-live="polite">
            <span className="arena2StatusDot" data-ready={!!data} aria-hidden="true" />
            {data
              ? pose
                ? tr("Telemetria ativa · pose sincronizada", "Active telemetry · synchronized pose")
                : tr("Telemetria ativa · pose indisponível", "Active telemetry · pose unavailable")
              : tr("Sem frame de telemetria", "No telemetry frame")}
          </p>
        </div>
        <div className="arena2Modes" role="group" aria-label={tr("Visualização", "Visualization")}>
          {(
            [
              ["3d", "3D"],
              ["2d", "2D"],
              ["split", tr("Dividido", "Split")],
            ] as const
          ).map(([mode, label]) => (
            <button
              type="button"
              key={mode}
              aria-pressed={view === mode}
              onClick={() => setView(mode)}
            >
              {view === mode && (
                <motion.span
                  layoutId="arena-view-pill"
                  className="arena2ModesPill"
                  transition={{ type: "spring", stiffness: 380, damping: 32 }}
                />
              )}
              {label}
            </button>
          ))}
        </div>
      </div>

      <div className="arena2Readout">
        <span className="arena2ReadoutChip">
          {pose
            ? <>POSE <b>X {number(pose[0])} · Y {number(pose[1])} cm · θ {number(pose[2])}°</b></>
            : tr("Pose indisponível", "Pose unavailable")}
        </span>
        {data && distance && (
          <span className="arena2ReadoutChip arena2DistChip">
            {tr("PERCORRIDO", "TRAVELED")} <b>{formatCm(distance.traveledCm, en)}</b>
            <span className="arena2ChipSep" aria-hidden="true">·</span>
            {tr("RETA", "STRAIGHT")} <b>{formatCm(distance.straightCm, en)}</b>
            <span className="arena2ChipSep" aria-hidden="true">·</span>
            Δ<b>{distance.deltaTicks}</b> {tr("pulsos", "pulses")}
            {distance.cmPerPulse != null && (
              <>
                <span className="arena2ChipSep" aria-hidden="true">·</span>
                <b>{cmScale(distance.cmPerPulse)}</b> cm/p
              </>
            )}
          </span>
        )}
        {data && onResetDistance && (
          <button
            type="button"
            className="arena2ResetDistBtn"
            onClick={onResetDistance}
            title={tr(
              "Zerar distância e pulsos para calibrar o encoder",
              "Zero distance and pulses to calibrate the encoder",
            )}
          >
            ↺ {tr("Zerar dist.", "Reset dist.")}
          </button>
        )}
        {data && (
          <span className="arena2ReadoutChip">
            <b>{modeLabels[data.mode]}</b> · {phaseLabels[data.phase ?? ""] ?? data.phase ?? "—"}
          </span>
        )}
        {selectedCube && (
          <span className="arena2ReadoutChip">
            {resolvedCubeLabel}: <b>X {number(selectedCube[0] * 15)} · Y {number(selectedCube[1] * 15)} cm</b>
          </span>
        )}
      </div>

      <div className={view === "split" ? "arena2Split" : "arena2Views"}>
        {(view === "3d" || view === "split") && (
          <Map3D
            data={data}
            cube={selectedCube}
            cubeLabel={resolvedCubeLabel}
            cubeEstimated={cubeEstimated}
            lang={lang}
            trail={trail}
            distance={distance}
            fallback={map2D(true, view === "3d")}
          />
        )}
        {(view === "2d" || view === "split") && (
          <div className="arena2Pane">
            <div className="arenaViewBar">
              <div className="arena2PaneLabel">2D · {tr("planta ortogonal", "orthogonal top view")}</div>
            </div>
            <div className="arena2MapFrame">
              <i className="hudReticle tl" aria-hidden="true" />
              <i className="hudReticle tr" aria-hidden="true" />
              <i className="hudReticle bl" aria-hidden="true" />
              <i className="hudReticle br" aria-hidden="true" />
              {map2D()}
              {data && distance && (
                <div className="mapDistanceHud" aria-hidden="true">
                  <span className="mapDistanceMain">
                    {tr("DIST.", "DIST.")} <b>{formatCm(distance.traveledCm, en)}</b>
                  </span>
                  <span>
                    {tr("RETA", "CHORD")} <b>{formatCm(distance.straightCm, en)}</b>
                  </span>
                  <span>
                    Δ<b>{distance.deltaTicks}</b>p
                  </span>
                  {distance.cmPerPulse != null && (
                    <span>
                      <b>{cmScale(distance.cmPerPulse)}</b> cm/p
                    </span>
                  )}
                </div>
              )}
              {data && (
                <div className="map3dCornerTelemetry" aria-hidden="true">
                  <span>
                    {tr("LIVRES", "FREE")} <b>{data.free.length}</b>
                  </span>
                  <span>
                    {tr("OBST.", "OBST.")} <b>{data.walls.length}</b>
                  </span>
                  <span>
                    {tr("GRADE", "GRID")} <b>15cm</b>
                  </span>
                </div>
              )}
            </div>
          </div>
        )}
      </div>

      <div className="arena2Legend" aria-label={tr("Legenda do mapa", "Map legend")}>
        <span><i className="arena2Key" aria-hidden="true" />{tr("Livre", "Free")}</span>
        <span><i className="arena2Key arena2KeyWall" aria-hidden="true" />{tr("Obstáculo", "Obstacle")}</span>
        <span><i className="arena2Key arena2KeyTrail" aria-hidden="true" />{tr("Trajeto", "Trail")}</span>
        <span><i className="arena2Key arena2KeyOrigin" aria-hidden="true" />{tr("Origem", "Origin")}</span>
        <span><i className="arena2Key arena2KeyCube" aria-hidden="true" />{tr("Alvo", "Target")}</span>
        <span><i className="arena2Key arena2KeyRobot" aria-hidden="true" />{tr("AGV", "AGV")}</span>
        <button
          type="button"
          className="arena2TrailButton"
          aria-pressed={trail}
          onClick={() => setTrail((visible) => !visible)}
        >
          {tr("Trajeto", "Trail")}: {trail ? tr("ON", "ON") : tr("OFF", "OFF")}
        </button>
        <small className="arena2Scale">15 cm / {tr("célula", "cell")}</small>
      </div>
    </section>
  );
}
