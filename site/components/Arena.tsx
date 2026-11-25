"use client";
import { useState } from "react";
import dynamic from "next/dynamic";
import type { Cell, Frame, Lang } from "./simulation";

const Map3D = dynamic(() => import("./Map3D"), {
  ssr: false,
  loading: () => (
    <div className="arena3d arenaView3d arenaViewLoading" role="status">
      3D…
    </div>
  ),
});

type ViewMode = "2d" | "3d" | "split";
type CubeFrame = Frame & { cube_source?: string | null };
type ArenaProps = {
  data: Frame | null;
  lang: Lang;
  cube?: Cell | null;
  cubeLabel?: string;
  cubeEstimated?: boolean;
};
type Map2DProps = {
  data: Frame | null;
  cube: Cell | null;
  cubeLabel: string;
  cubeEstimated: boolean;
  lang: Lang;
  trail: boolean;
  isometric?: boolean;
  defineGrid?: boolean;
};

const WIDTH = 640;
const HEIGHT = 400;
const GRID_ID = "agilv-arena-grid";
const EMPTY_LABEL = "";

function cellKey([x, y]: Cell) {
  return `${x},${y}`;
}

function polygonPoints(points: Cell[]) {
  return points.map((point) => point.join(",")).join(" ");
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
    (WIDTH - 64) / rawWidth,
    (HEIGHT - 64 - (isometric ? 18 : 0)) / rawHeight,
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
  const tile = ([x, y]: Cell, size = 0.96): Cell[] => {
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
  const heading = ((pose?.[2] ?? 0) * Math.PI) / 180;
  const robotPoint = (forward: number, side: number): Cell =>
    xy(
      (pose?.[0] ?? 0) / 15 + forward * Math.cos(heading) - side * Math.sin(heading),
      (pose?.[1] ?? 0) / 15 + forward * Math.sin(heading) + side * Math.cos(heading),
    );
  const sortedWalls = data
    ? [...data.walls].sort((a, b) => b[0] + b[1] - (a[0] + a[1]))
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
              stroke="#28342f"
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
                  base={tile(cell, 0.94)}
                  lift={wallLift}
                  prefix="arena2Wall"
                />
              ) : (
                <polygon
                  className="arena2WallTop"
                  key={cellKey(cell)}
                  points={polygonPoints(tile(cell, 0.94))}
                />
              ),
            )}
          </g>
          {trail && data.path.length > 1 && (
            <polyline
              className="arena2Trail"
              points={polygonPoints(data.path.map(([x, y]) => xy(x, y)))}
            />
          )}
          <g className="arena2Origin">
            <circle cx={origin[0]} cy={origin[1]} r="6" />
            <path
              d={`M${origin[0] - 9},${origin[1]}H${origin[0] + 9}M${origin[0]},${origin[1] - 9}V${origin[1] + 9}`}
            />
            <text x={origin[0] + 11} y={origin[1] + 19}>
              {en ? "Origin (0,0)" : "Origem (0,0)"}
            </text>
          </g>
        </>
      )}
      {cube && (
        <g className="arena2Cube">
          {isometric ? (
            <IsoPrism
              base={tile(cube, 0.8)}
              lift={wallLift * 0.8}
              prefix="arena2Cube"
              estimated={cubeEstimated}
            />
          ) : (
            <polygon
              className={`arena2CubeTop${cubeEstimated ? " arena2Estimated" : ""}`}
              points={polygonPoints(tile(cube, 0.8))}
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
          <polygon
            points={polygonPoints([
              robotPoint(0.62, 0),
              robotPoint(-0.38, 0.36),
              robotPoint(-0.23, 0),
              robotPoint(-0.38, -0.36),
            ])}
          />
          <circle cx={robotPoint(0, 0)[0]} cy={robotPoint(0, 0)[1]} r="2.2" />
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
.arena2Head{display:flex;align-items:center;justify-content:space-between;gap:16px;padding:16px 0 12px}
.arena2Head h2{margin:0;font-size:1rem;font-weight:550;letter-spacing:-.025em}
.arena2Status{display:flex;align-items:center;gap:7px;margin:5px 0 0;color:#9aa69f;font:10px/1.5 var(--mono)}
.arena2StatusDot{width:7px;height:7px;flex:none;border-radius:50%;background:#666e69}
.arena2StatusDot[data-ready="true"]{background:var(--arena2-accent)}
.arena2Modes{flex:none}
.arena2Modes button{min-width:48px;min-height:44px;padding:8px 13px;font-size:11px}
.arena2 button:focus-visible{outline:2px solid var(--arena2-accent);outline-offset:2px}
.arena2Readout{display:flex;flex-wrap:wrap;gap:5px 18px;padding:0 0 10px;color:#a3aea7;font:10px/1.55 var(--mono)}
.arena2Sensors{display:flex;flex-wrap:wrap;gap:6px;margin:0 0 12px}
.arena2Sensor{padding:5px 8px;border:1px solid #29332e;border-radius:4px;background:#101512;color:#bdc7c0;font:10px/1.4 var(--mono)}
.arena2Split,.arena2Views{min-width:0}
.arena2Split{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}
.arena2Pane,.arenaView{min-width:0}
.arena2PaneLabel,.arenaViewLabel{display:flex;align-items:center;min-height:26px;color:#89958e;font:9px/1.4 var(--mono);letter-spacing:.1em;text-transform:uppercase}
.arena2Map{display:block;width:100%;height:clamp(280px,52vh,520px);min-height:240px;background:#0b100e}
.arena2Split .arena2Map{height:clamp(250px,40vh,410px)}
.arena2Background{fill:#0b100e}
.arena2IsoGrid{fill:none;stroke:#28342f;stroke-width:.7}
.arena2Free{fill:#1d2a25;stroke:#3c5148;stroke-width:.65}
.arena2WallTop{fill:#7f8982;stroke:#aab3ac;stroke-width:.7}
.arena2WallSide{fill:#49534d;stroke:#77827a;stroke-width:.45}
.arena2WallSide1{fill:#59645d}
.arena2Trail{fill:none;stroke:var(--arena2-accent);stroke-width:2.2;stroke-linecap:round;stroke-linejoin:round;stroke-dasharray:5 4}
.arena2Origin circle{fill:#0b100e;stroke:#e4e9e5;stroke-width:1.4}
.arena2Origin path{fill:none;stroke:#e4e9e5;stroke-width:1}
.arena2Origin text{fill:#c5cec8;font:10px var(--mono);paint-order:stroke;stroke:#0b100e;stroke-width:3px}
.arena2CubeTop{fill:rgba(240,200,117,.3);stroke:var(--arena2-cube);stroke-width:2}
.arena2CubeSide{fill:#8b713d;stroke:#d9b969;stroke-width:.6}
.arena2CubeSide1{fill:#aa8949}
.arena2Estimated{stroke-dasharray:4 3}
.arena2CubeLabel{fill:#f5d896;font:10px var(--mono);paint-order:stroke;stroke:#0b100e;stroke-width:3px}
.arena2Robot polygon{fill:var(--arena2-accent);stroke:#07110e;stroke-width:1.4}
.arena2Robot circle{fill:#f4fff9}
.arena2Empty,.arena2NoPose{fill:#a9b5ae;font:12px var(--mono);paint-order:stroke;stroke:#0b100e;stroke-width:3px}
.arena2NoPose{font-size:10px}
.arena2Legend{display:flex;align-items:center;flex-wrap:wrap;gap:10px 14px;margin:12px 0 0;color:#a0aba4;font:10px/1.4 var(--mono)}
.arena2Legend>span{display:inline-flex;align-items:center;gap:6px}
.arena2Key{display:inline-block;width:11px;height:11px;flex:none;border:1px solid #66736b;background:#1d2a25}
.arena2KeyWall{background:#7f8982;border-color:#aab3ac}
.arena2KeyCube{background:rgba(240,200,117,.3);border-color:#f0c875}
.arena2KeyOrigin{border-radius:50%;background:transparent;border-color:#e4e9e5}
.arena2KeyRobot{width:0;height:0;border:6px solid transparent;border-left:10px solid var(--arena2-accent);border-right:0;background:transparent}
.arena2KeyTrail{width:15px;height:0;border:0;border-top:2px dashed var(--arena2-accent);background:transparent}
.arena2TrailButton{min-height:44px;min-width:44px;padding:8px 4px;color:#c1ccc5;text-decoration:underline;text-underline-offset:4px}
.arena2Scale{margin-left:auto;color:#89948d;font:10px var(--mono)}
.arena2Unknown{flex-basis:100%;margin:0;color:#7f8b84;font:10px/1.5 var(--mono)}
.arenaView3d{position:relative;width:100%;height:clamp(280px,52vh,520px);min-height:240px;max-height:none;aspect-ratio:auto;background:#0b100e;overflow:hidden}
.arena2Split .arenaView3d{height:clamp(250px,40vh,410px)}
.arenaView3d>.arena2Map{height:100%;min-height:0}
.arenaViewNote{margin:7px 0 0;color:#89958e;font:10px/1.55 var(--mono)}
.arenaViewLoading{display:grid;place-items:center;color:#aab5ae;font:11px var(--mono)}
.arenaViewEmpty{position:absolute;inset:0;display:grid;place-items:center;pointer-events:none;color:#b2bdb6;font:11px var(--mono);text-align:center}
@container (max-width:700px){.arena2Split{grid-template-columns:1fr}.arena2Head{align-items:flex-start;flex-direction:column}.arena2Modes{width:100%}.arena2Modes button{flex:1}.arena2Scale{margin-left:0}.arena2Map,.arenaView3d{height:300px}.arena2Split .arena2Map,.arena2Split .arenaView3d{height:270px}}
`;

export function Arena({ data, lang, cube, cubeLabel, cubeEstimated: estimatedProp }: ArenaProps) {
  const [view, setView] = useState<ViewMode>("2d");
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
      isometric={isometric}
      defineGrid={defineGrid}
    />
  );

  return (
    <section className="mapPanel arena2" aria-label={tr("Mapa de telemetria", "Telemetry map")}>
      <style>{ARENA_STYLES}</style>
      <div className="arena2Head">
        <div>
          <h2>{tr("Mapa de telemetria · 2D / 3D", "Telemetry map · 2D / 3D")}</h2>
          <p className="arena2Status" role="status" aria-live="polite">
            <span className="arena2StatusDot" data-ready={!!data} aria-hidden="true" />
            {data
              ? pose
                ? tr("Frame disponível · pose calibrada", "Frame available · calibrated pose")
                : tr("Frame disponível · pose indisponível", "Frame available · pose unavailable")
              : tr("Sem frame de telemetria", "No telemetry frame")}
          </p>
        </div>
        <div className="segment arena2Modes" role="group" aria-label={tr("Visualização", "Visualization")}>
          {(
            [
              ["2d", "2D"],
              ["3d", "3D"],
              ["split", tr("Dividido", "Split")],
            ] as const
          ).map(([mode, label]) => (
            <button
              type="button"
              key={mode}
              aria-pressed={view === mode}
              onClick={() => setView(mode)}
            >
              {label}
            </button>
          ))}
        </div>
      </div>
      <div className="arena2Readout">
        <span>
          {pose
            ? `X ${number(pose[0])} cm · Y ${number(pose[1])} cm · θ ${number(pose[2])}°`
            : tr("Pose indisponível", "Pose unavailable")}
        </span>
        {data && (
          <span>
            {modeLabels[data.mode]} · {tr("Garra", "Claw")}: {data.claw === "aberta" ? tr("aberta", "open") : data.claw === "fechada" ? tr("fechada", "closed") : data.claw} · {tr("Fase", "Phase")}: {phaseLabels[data.phase ?? ""] ?? data.phase ?? "—"}
          </span>
        )}
        {selectedCube && (
          <span>
            {resolvedCubeLabel}: X {number(selectedCube[0] * 15)} cm · Y {number(selectedCube[1] * 15)} cm
          </span>
        )}
      </div>
      {data && (
        <div className="arena2Sensors" aria-label={tr("Sensores ultrassônicos", "Ultrasonic sensors")}>
          {(
            [
              ["frente", tr("F", "F")],
              ["esquerda", tr("E", "L")],
              ["direita", tr("D", "R")],
            ] as const
          ).map(([side, shortLabel]) => {
            const reading = data.us[side];
            const age = reading.idade_s == null ? "" : ` · ${number(reading.idade_s)} s`;
            const status = `${side}: ${reading.cm == null ? "—" : `${number(reading.cm)} cm`} · ${reading.estado}${age}`;
            return (
              <span className="arena2Sensor" key={side} title={status} aria-label={status}>
                {shortLabel} {reading.cm == null ? "—" : `${number(reading.cm)} cm`}
                {reading.idade_s != null ? ` · ${number(reading.idade_s)} s` : ""}
              </span>
            );
          })}
        </div>
      )}
      <div className={view === "split" ? "arena2Split" : "arena2Views"}>
        {(view === "2d" || view === "split") && (
          <div className="arena2Pane">
            <div className="arena2PaneLabel">2D · {tr("planta", "top view")}</div>
            {map2D()}
          </div>
        )}
        {(view === "3d" || view === "split") && (
          <Map3D
            data={data}
            cube={selectedCube}
            cubeLabel={resolvedCubeLabel}
            cubeEstimated={cubeEstimated}
            lang={lang}
            trail={trail}
            fallback={map2D(true, view === "3d")}
          />
        )}
      </div>
      <div className="arena2Legend" aria-label={tr("Legenda do mapa", "Map legend")}>
        <span><i className="arena2Key" aria-hidden="true" />{tr("Livre observado", "Observed free")}</span>
        <span><i className="arena2Key arena2KeyWall" aria-hidden="true" />{tr("Obstáculo observado", "Observed obstacle")}</span>
        <span><i className="arena2Key arena2KeyTrail" aria-hidden="true" />{tr("Trajeto", "Trail")}</span>
        <span><i className="arena2Key arena2KeyOrigin" aria-hidden="true" />{tr("Origem", "Origin")}</span>
        <span><i className="arena2Key arena2KeyCube" aria-hidden="true" />{tr("Cubo observado/estimado", "Observed/estimated cube")}</span>
        <span><i className="arena2Key arena2KeyRobot" aria-hidden="true" />{tr("Robô e orientação", "Robot and heading")}</span>
        <button
          type="button"
          className="arena2TrailButton"
          aria-pressed={trail}
          onClick={() => setTrail((visible) => !visible)}
        >
          {tr("Trajeto", "Trail")}: {trail ? tr("visível", "visible") : tr("oculto", "hidden")}
        </button>
        <small className="arena2Scale">15 cm / {tr("célula", "cell")}</small>
        <p className="arena2Unknown">
          {tr(
            "Somente ecos conhecidos viram obstáculos. Áreas não descobertas permanecem vazias.",
            "Only known echoes become obstacles. Undiscovered areas remain empty.",
          )}
        </p>
      </div>
    </section>
  );
}
