"use client";
import { Canvas, useThree } from "@react-three/fiber";
import { OrbitControls } from "@react-three/drei/core/OrbitControls";
import { Html } from "@react-three/drei/web/Html";
import {
  Component,
  useCallback,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import {
  BufferGeometry,
  DoubleSide,
  InstancedMesh,
  Matrix4,
  OrthographicCamera,
} from "three";
import type { OrbitControls as OrbitControlsImpl } from "three-stdlib";
import type { Cell, Frame, Lang } from "./simulation";

type Map3DProps = {
  data: Frame | null;
  cube?: Cell | null;
  cubeLabel?: string;
  cubeEstimated?: boolean;
  lang?: Lang;
  trail: boolean;
  fallback?: ReactNode;
};
type SceneProps = {
  data: Frame | null;
  cube: Cell | null;
  cubeLabel: string;
  cubeEstimated: boolean;
  lang: Lang;
  trail: boolean;
};
type Bounds = {
  minX: number;
  maxX: number;
  minY: number;
  maxY: number;
  centerX: number;
  centerY: number;
  span: number;
};

const CELL_SIZE = 15;
const OBSTACLE_HEIGHT = 15;
const CUBE_SIZE = 12;
const GRID_COUNT = 61;

function boundsFor(data: Frame | null, cube: Cell | null): Bounds {
  const cells: Cell[] = data
    ? [[0, 0], ...data.free, ...data.walls, ...data.path]
    : [];
  if (cube) cells.push(cube);
  if (data?.pose) cells.push([data.pose[0] / CELL_SIZE, data.pose[1] / CELL_SIZE]);
  if (!cells.length) cells.push([-2, -2], [2, 2]);
  let minX = Infinity;
  let maxX = -Infinity;
  let minY = Infinity;
  let maxY = -Infinity;
  for (const [x, y] of cells) {
    minX = Math.min(minX, x);
    maxX = Math.max(maxX, x);
    minY = Math.min(minY, y);
    maxY = Math.max(maxY, y);
  }
  const centerX = (Math.floor(minX) + Math.ceil(maxX)) / 2;
  const centerY = (Math.floor(minY) + Math.ceil(maxY)) / 2;
  const span = Math.max(maxX - minX + 1, maxY - minY + 1, 5) * CELL_SIZE;
  return { minX, maxX, minY, maxY, centerX, centerY, span };
}

function Tiles({
  cells,
  bounds,
  height,
  shade,
  base = 0,
  inset = 0.97,
}: {
  cells: Cell[];
  bounds: Bounds;
  height: number;
  shade: string;
  base?: number;
  inset?: number;
}) {
  const mesh = useRef<InstancedMesh>(null);
  useLayoutEffect(() => {
    if (!mesh.current) return;
    const matrix = new Matrix4();
    cells.forEach(([x, y], index) => {
      matrix.makeTranslation(
        (x - bounds.centerX) * CELL_SIZE,
        base + height / 2,
        -(y - bounds.centerY) * CELL_SIZE,
      );
      mesh.current!.setMatrixAt(index, matrix);
    });
    mesh.current.instanceMatrix.needsUpdate = true;
    mesh.current.computeBoundingSphere();
  }, [base, bounds, cells, height]);
  if (!cells.length) return null;
  return (
    <instancedMesh ref={mesh} args={[undefined, undefined, cells.length]}>
      <boxGeometry args={[CELL_SIZE * inset, height, CELL_SIZE * inset]} />
      <meshStandardMaterial color={shade} />
    </instancedMesh>
  );
}

function Trail({
  path,
  bounds,
}: {
  path: Cell[];
  bounds: Bounds;
}) {
  const geometry = useRef<BufferGeometry>(null);
  const points = useMemo(
    () =>
      new Float32Array(
        path
          .slice(1)
          .flatMap(([x, y], index) => [
            (path[index][0] - bounds.centerX) * CELL_SIZE,
            0.75,
            -(path[index][1] - bounds.centerY) * CELL_SIZE,
            (x - bounds.centerX) * CELL_SIZE,
            0.75,
            -(y - bounds.centerY) * CELL_SIZE,
          ]),
      ),
    [bounds, path],
  );
  useLayoutEffect(() => {
    geometry.current?.computeBoundingBox();
    geometry.current?.computeBoundingSphere();
  }, [points]);
  if (points.length < 6) return null;
  return (
    <lineSegments>
      <bufferGeometry ref={geometry}>
        <bufferAttribute attach="attributes-position" args={[points, 3]} />
      </bufferGeometry>
      <lineBasicMaterial color="#79dec9" />
    </lineSegments>
  );
}

function FittedCamera({ bounds }: { bounds: Bounds }) {
  const camera = useThree((state) => state.camera);
  const size = useThree((state) => state.size);
  const invalidate = useThree((state) => state.invalidate);
  const controls = useThree(
    (state) => state.controls as OrbitControlsImpl | null,
  );
  const previous = useRef({ width: 0, height: 0, span: 0 });
  const requestRender = useCallback(() => invalidate(), [invalidate]);
  useLayoutEffect(() => {
    if (!(camera instanceof OrthographicCamera)) return;
    const aspect = Math.max(size.width / Math.max(size.height, 1), 0.01);
    const viewHeight =
      bounds.span * Math.max(1.45, 1.28 / aspect) * 1.15 + OBSTACLE_HEIGHT;
    const changed =
      previous.current.width !== size.width ||
      previous.current.height !== size.height ||
      previous.current.span !== bounds.span;
    camera.left = (-viewHeight * aspect) / 2;
    camera.right = (viewHeight * aspect) / 2;
    camera.top = viewHeight / 2;
    camera.bottom = -viewHeight / 2;
    if (changed) {
      const distance = Math.max(bounds.span * 2.2, 160);
      camera.position.set(distance * 0.58, distance * 0.74, distance);
      camera.up.set(0, 1, 0);
      camera.lookAt(0, 0, 0);
      controls?.update();
    }
    controls?.addEventListener("change", requestRender);
    camera.updateProjectionMatrix();
    previous.current = { width: size.width, height: size.height, span: bounds.span };
    invalidate();
    return () => {
      controls?.removeEventListener("change", requestRender);
    };
  }, [bounds.span, camera, controls, invalidate, requestRender, size.height, size.width]);
  return null;
}

function Grid() {
  return (
    <gridHelper
      args={[GRID_COUNT * CELL_SIZE, GRID_COUNT, "#41554b", "#28342f"]}
      position={[0, -0.08, 0]}
    />
  );
}

function AxisGuide() {
  const positions = useMemo(
    () =>
      new Float32Array([
        0, 0.75, 0, 25, 0.75, 0,
        0, 0.75, 0, 0, 0.75, -25,
      ]),
    [],
  );
  return (
    <group>
      <lineSegments>
        <bufferGeometry>
          <bufferAttribute attach="attributes-position" args={[positions, 3]} />
        </bufferGeometry>
        <lineBasicMaterial color="#b7c5bd" />
      </lineSegments>
    </group>
  );
}

function Scene({ data, cube, cubeLabel, cubeEstimated, lang, trail }: SceneProps) {
  const bounds = useMemo(() => boundsFor(data, cube), [cube, data]);
  const pose = data?.pose ?? null;
  const heading = ((pose?.[2] ?? 0) * Math.PI) / 180;
  const originX = -bounds.centerX * CELL_SIZE;
  const originZ = bounds.centerY * CELL_SIZE;
  return (
    <>
      <color attach="background" args={["#0b100e"]} />
      <ambientLight intensity={1.5} />
      <hemisphereLight args={["#d9eee4", "#26382f", 1.4]} />
      <directionalLight position={[70, 130, 80]} intensity={2.2} />
      <FittedCamera bounds={bounds} />
      {data && (
        <>
          <Grid />
          <Tiles cells={data.free} bounds={bounds} height={0.6} shade="#24362e" />
          <Tiles
            cells={data.walls}
            bounds={bounds}
            height={OBSTACLE_HEIGHT}
            shade="#87928b"
            inset={0.94}
          />
          {trail && <Trail path={data.path} bounds={bounds} />}
        </>
      )}
      <group position={[originX, 0, originZ]}>
        <mesh position={[0, 0.65, 0]} rotation={[-Math.PI / 2, 0, 0]}>
          <ringGeometry args={[4.3, 5.2, 32]} />
          <meshBasicMaterial color="#e4e9e5" side={DoubleSide} />
        </mesh>
        <AxisGuide />
        <Html position={[0, 3, 0]} center className="arenaViewOriginLabel">
          {lang === "en" ? "Origin (0,0)" : "Origem (0,0)"}
        </Html>
      </group>
      {cube && (
        <group
          position={[
            (cube[0] - bounds.centerX) * CELL_SIZE,
            CUBE_SIZE / 2 + 0.6,
            -(cube[1] - bounds.centerY) * CELL_SIZE,
          ]}
        >
          <mesh>
            <boxGeometry args={[CUBE_SIZE, CUBE_SIZE, CUBE_SIZE]} />
            <meshStandardMaterial
              color={cubeEstimated ? "#b8944f" : "#f0c875"}
              wireframe={cubeEstimated}
              transparent={cubeEstimated}
              opacity={cubeEstimated ? 0.75 : 1}
            />
          </mesh>
          <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, -CUBE_SIZE / 2 + 0.15, 0]}>
            <ringGeometry args={[CUBE_SIZE * 0.62, CUBE_SIZE * 0.7, 4]} />
            <meshBasicMaterial color="#f0c875" side={DoubleSide} />
          </mesh>
          <Html
            position={[0, CUBE_SIZE / 2 + 5, 0]}
            center
            className="arenaViewCubeLabel"
            style={{ pointerEvents: "none" }}
          >
            {cubeLabel}
          </Html>
        </group>
      )}
      {pose && (
        <group
          position={[
            pose[0] - bounds.centerX * CELL_SIZE,
            2.4,
            -pose[1] + bounds.centerY * CELL_SIZE,
          ]}
          rotation={[0, heading, 0]}
        >
          <mesh>
            <boxGeometry args={[12, 4.2, 8.4]} />
            <meshStandardMaterial color="#79dec9" />
          </mesh>
          <mesh position={[6.6, 0, 0]}>
            <boxGeometry args={[2.4, 2.5, 3.8]} />
            <meshStandardMaterial color="#d7fff2" />
          </mesh>
          <mesh position={[0, 2.8, 0]} rotation={[-Math.PI / 2, 0, -Math.PI / 2]}>
            <coneGeometry args={[2.5, 5.5, 3]} />
            <meshBasicMaterial color="#07110e" />
          </mesh>
        </group>
      )}
      <OrbitControls
        makeDefault
        target={[0, 0, 0]}
        minZoom={0.4}
        maxZoom={12}
        maxPolarAngle={Math.PI * 0.48}
        enablePan
        enableDamping={false}
      />
    </>
  );
}

class CanvasBoundary extends Component<
  { children: ReactNode; fallback: ReactNode; onFailure: () => void },
  { failed: boolean }
> {
  state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  componentDidCatch() {
    this.props.onFailure();
  }
  render() {
    return this.state.failed ? this.props.fallback : this.props.children;
  }
}

function hasWebGL() {
  try {
    const canvas = document.createElement("canvas");
    const gl = canvas.getContext("webgl2") ?? canvas.getContext("webgl");
    if (!gl) return false;
    gl.getExtension("WEBGL_lose_context")?.loseContext();
    return true;
  } catch {
    return false;
  }
}

export default function Map3D({
  data,
  cube,
  cubeLabel,
  cubeEstimated = false,
  lang = "pt",
  trail,
  fallback,
}: Map3DProps) {
  const selectedCube = cube !== undefined ? cube : data?.cube ?? null;
  const resolvedLabel = cubeLabel ?? (lang === "en" ? "Cube" : "Cubo");
  const [webgl, setWebgl] = useState<boolean | null>(null);
  const [failed, setFailed] = useState(false);
  const canvasElement = useRef<HTMLCanvasElement | null>(null);
  const captureCanvas = useCallback((element: HTMLCanvasElement | null) => {
    canvasElement.current = element;
  }, []);
  useEffect(() => setWebgl(hasWebGL()), []);
  useEffect(() => {
    const element = canvasElement.current;
    if (!element) return;
    const lost = (event: Event) => {
      event.preventDefault();
      setFailed(true);
    };
    const error = () => setFailed(true);
    element.addEventListener("webglcontextlost", lost);
    element.addEventListener("webglcontextcreationerror", error);
    return () => {
      element.removeEventListener("webglcontextlost", lost);
      element.removeEventListener("webglcontextcreationerror", error);
    };
  }, [webgl]);
  const showFallback = webgl === false || failed;
  const note = lang === "en"
    ? "Conceptual obstacle height: 15 cm; cube: 12 cm. Ultrasonic sensing does not measure height. Horizontal cells: 15 cm."
    : "Altura conceitual do obstáculo: 15 cm; cubo: 12 cm. Ultrassom não mede altura. Células horizontais: 15 cm.";
  const interaction = lang === "en"
    ? "Drag to orbit, scroll or pinch to zoom, right-drag to pan."
    : "Arraste para orbitar, role ou pinçe para zoom, arraste com o botão direito para deslocar.";
  return (
    <div className="arenaView">
      <div className="arenaViewLabel">3D · {lang === "en" ? "spatial telemetry" : "telemetria espacial"}</div>
      <div
        className="arena3d arenaView3d"
        role="region"
        aria-label={lang === "en" ? "Three-dimensional telemetry map" : "Mapa tridimensional de telemetria"}
      >
        {webgl === true && !failed ? (
          <CanvasBoundary fallback={fallback} onFailure={() => setFailed(true)}>
            <Canvas
              ref={captureCanvas}
              orthographic
              camera={{ position: [120, 150, 200], zoom: 1, near: 0.1, far: 4000 }}
              frameloop="demand"
              dpr={[1, 1.5]}
              fallback={fallback}
              tabIndex={0}
              aria-label={
                lang === "en"
                  ? "Interactive 3D telemetry map. Use the 2D view for an accessible equivalent."
                  : "Mapa 3D interativo de telemetria. Use a vista 2D para equivalente acessível."
              }
              onCreated={({ gl }) => {
                gl.domElement.setAttribute("tabindex", "0");
              }}
            >
              <Scene
                data={data}
                cube={selectedCube}
                cubeLabel={resolvedLabel}
                cubeEstimated={cubeEstimated}
                lang={lang}
                trail={trail}
              />
            </Canvas>
          </CanvasBoundary>
        ) : (
          webgl !== null && fallback
        )}
        {webgl === null && (
          <div className="arenaViewEmpty" role="status">
            {lang === "en" ? "Checking 3D support…" : "Verificando suporte a 3D…"}
          </div>
        )}
        {webgl === true && !data && !showFallback && (
          <div className="arenaViewEmpty" role="status">
            {lang === "en"
              ? "Awaiting telemetry. No map data is simulated."
              : "Aguardando telemetria. Nenhum dado do mapa é simulado."}
          </div>
        )}
        {data && !data.pose && !showFallback && (
          <div className="arenaViewEmpty" role="status">
            {lang === "en"
              ? "Pose unavailable: robot marker omitted. Origin and observed cells remain shown."
              : "Pose indisponível: robô omitido. Origem e células observadas permanecem visíveis."}
          </div>
        )}
      </div>
      <p className="arenaViewNote">
        {showFallback
          ? `${lang === "en" ? "WebGL unavailable: isometric SVG fallback." : "WebGL indisponível: fallback SVG isométrico."} ${note}`
          : `${note} ${interaction}`}
      </p>
    </div>
  );
}
