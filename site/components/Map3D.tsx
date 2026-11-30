"use client";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { OrbitControls } from "@react-three/drei/core/OrbitControls";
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
  AdditiveBlending,
  BoxGeometry,
  BufferGeometry,
  DoubleSide,
  EdgesGeometry,
  Group,
  InstancedMesh,
  MathUtils,
  Matrix4,
  Mesh,
  MeshBasicMaterial,
  Shape,
  ShapeGeometry,
  Vector3,
} from "three";
import type { OrbitControls as OrbitControlsImpl } from "three-stdlib";
import type { DistanceTelemetry } from "./Arena";
import type { Cell, Frame, Lang, Range } from "./simulation";

type CameraPreset = "iso" | "top" | "follow";

type Map3DProps = {
  data: Frame | null;
  cube?: Cell | null;
  cubeLabel?: string;
  cubeEstimated?: boolean;
  lang?: Lang;
  trail: boolean;
  distance?: DistanceTelemetry | null;
  fallback?: ReactNode;
};

type SceneProps = {
  data: Frame | null;
  cube: Cell | null;
  lang: Lang;
  trail: boolean;
  distance: DistanceTelemetry | null;
  showSonar: boolean;
  showWireframe: boolean;
  preset: CameraPreset;
  resetToken: number;
  originLabelRef: React.RefObject<HTMLDivElement | null>;
  cubeLabelRef: React.RefObject<HTMLDivElement | null>;
  distLabelRef: React.RefObject<HTMLDivElement | null>;
  showDistLabel: boolean;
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
const CUBE_SIZE = 11.5;

function boundsFor(data: Frame | null, cube: Cell | null): Bounds {
  const cells: Cell[] = data
    ? [[0, 0], ...data.free, ...data.walls, ...data.path]
    : [];
  if (cube) cells.push(cube);
  if (data?.pose) cells.push([data.pose[0] / CELL_SIZE, data.pose[1] / CELL_SIZE]);
  if (!cells.length) cells.push([-3, -3], [3, 3]);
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
  const span = Math.max(maxX - minX + 2, maxY - minY + 2, 7) * CELL_SIZE;
  return { minX, maxX, minY, maxY, centerX, centerY, span };
}

function shortestAngle(current: number, target: number) {
  let diff = (target - current) % (Math.PI * 2);
  if (diff > Math.PI) diff -= Math.PI * 2;
  if (diff < -Math.PI) diff += Math.PI * 2;
  return current + diff;
}

function proximityHex(cm: number | null, ok: boolean) {
  if (!ok || cm == null) return "#537066";
  if (cm <= 18) return "#e68875";
  if (cm <= 45) return "#f0c875";
  return "#79dec9";
}

function FreeTiles({ cells, bounds }: { cells: Cell[]; bounds: Bounds }) {
  const mesh = useRef<InstancedMesh>(null);
  const borderMesh = useRef<InstancedMesh>(null);

  useLayoutEffect(() => {
    if (!mesh.current || !borderMesh.current) return;
    const matrix = new Matrix4();
    cells.forEach(([x, y], index) => {
      const wx = (x - bounds.centerX) * CELL_SIZE;
      const wz = -(y - bounds.centerY) * CELL_SIZE;
      matrix.makeTranslation(wx, 0.22, wz);
      mesh.current!.setMatrixAt(index, matrix);
      matrix.makeTranslation(wx, 0.46, wz);
      borderMesh.current!.setMatrixAt(index, matrix);
    });
    mesh.current.instanceMatrix.needsUpdate = true;
    mesh.current.computeBoundingSphere();
    borderMesh.current.instanceMatrix.needsUpdate = true;
    borderMesh.current.computeBoundingSphere();
  }, [bounds, cells]);

  if (!cells.length) return null;
  return (
    <group>
      <instancedMesh ref={mesh} args={[undefined, undefined, cells.length]}>
        <boxGeometry args={[CELL_SIZE * 0.92, 0.42, CELL_SIZE * 0.92]} />
        <meshStandardMaterial
          color="#16241f"
          roughness={0.85}
          metalness={0.12}
        />
      </instancedMesh>
      <instancedMesh ref={borderMesh} args={[undefined, undefined, cells.length]}>
        <boxGeometry args={[CELL_SIZE * 0.88, 0.05, CELL_SIZE * 0.88]} />
        <meshBasicMaterial color="#2b453c" transparent opacity={0.48} />
      </instancedMesh>
    </group>
  );
}

function ObstacleCadEdges({ cells, bounds }: { cells: Cell[]; bounds: Bounds }) {
  const geomRef = useRef<BufferGeometry>(null);
  const positions = useMemo(() => {
    const hs = (CELL_SIZE * 0.9) / 2;
    const h = OBSTACLE_HEIGHT + 0.5;
    const y0 = 0.28;
    // 12 crisp architectural box edges per obstacle (24 vertices × 3 floats = 72 floats)
    const out = new Float32Array(cells.length * 72);
    let o = 0;
    const seg = (
      x1: number,
      y1: number,
      z1: number,
      x2: number,
      y2: number,
      z2: number,
    ) => {
      out[o++] = x1;
      out[o++] = y1;
      out[o++] = z1;
      out[o++] = x2;
      out[o++] = y2;
      out[o++] = z2;
    };
    for (const [cx, cy] of cells) {
      const wx = (cx - bounds.centerX) * CELL_SIZE;
      const wz = -(cy - bounds.centerY) * CELL_SIZE;
      const x0 = wx - hs;
      const x1 = wx + hs;
      const z0 = wz - hs;
      const z1 = wz + hs;
      // Top rectangle
      seg(x0, h, z0, x1, h, z0);
      seg(x1, h, z0, x1, h, z1);
      seg(x1, h, z1, x0, h, z1);
      seg(x0, h, z1, x0, h, z0);
      // Bottom rectangle
      seg(x0, y0, z0, x1, y0, z0);
      seg(x1, y0, z0, x1, y0, z1);
      seg(x1, y0, z1, x0, y0, z1);
      seg(x0, y0, z1, x0, y0, z0);
      // Vertical pillars
      seg(x0, y0, z0, x0, h, z0);
      seg(x1, y0, z0, x1, h, z0);
      seg(x1, y0, z1, x1, h, z1);
      seg(x0, y0, z1, x0, h, z1);
    }
    return out;
  }, [bounds, cells]);

  useLayoutEffect(() => {
    geomRef.current?.computeBoundingSphere();
  }, [positions]);

  if (!cells.length) return null;
  return (
    <lineSegments>
      <bufferGeometry ref={geomRef}>
        <bufferAttribute attach="attributes-position" args={[positions, 3]} />
      </bufferGeometry>
      <lineBasicMaterial color="#79dec9" transparent opacity={0.34} />
    </lineSegments>
  );
}

function ObstacleVolumes({
  cells,
  bounds,
  wireframe,
}: {
  cells: Cell[];
  bounds: Bounds;
  wireframe: boolean;
}) {
  const bodyRef = useRef<InstancedMesh>(null);
  const capRef = useRef<InstancedMesh>(null);
  const baseRef = useRef<InstancedMesh>(null);

  useLayoutEffect(() => {
    if (!bodyRef.current || !capRef.current || !baseRef.current) return;
    const matrix = new Matrix4();
    cells.forEach(([x, y], index) => {
      const wx = (x - bounds.centerX) * CELL_SIZE;
      const wz = -(y - bounds.centerY) * CELL_SIZE;

      matrix.makeTranslation(wx, OBSTACLE_HEIGHT / 2, wz);
      bodyRef.current!.setMatrixAt(index, matrix);

      matrix.makeTranslation(wx, OBSTACLE_HEIGHT + 0.25, wz);
      capRef.current!.setMatrixAt(index, matrix);

      matrix.makeTranslation(wx, 0.14, wz);
      baseRef.current!.setMatrixAt(index, matrix);
    });
    bodyRef.current.instanceMatrix.needsUpdate = true;
    bodyRef.current.computeBoundingSphere();
    capRef.current.instanceMatrix.needsUpdate = true;
    capRef.current.computeBoundingSphere();
    baseRef.current.instanceMatrix.needsUpdate = true;
    baseRef.current.computeBoundingSphere();
  }, [bounds, cells]);

  if (!cells.length) return null;
  return (
    <group>
      {/* Subtle footprint plinth */}
      <instancedMesh ref={baseRef} args={[undefined, undefined, cells.length]}>
        <boxGeometry args={[CELL_SIZE * 0.96, 0.28, CELL_SIZE * 0.96]} />
        <meshBasicMaterial color="#495b54" transparent opacity={0.55} />
      </instancedMesh>
      {/* Structural architectural obstacle prism */}
      <instancedMesh ref={bodyRef} args={[undefined, undefined, cells.length]}>
        <boxGeometry args={[CELL_SIZE * 0.88, OBSTACLE_HEIGHT, CELL_SIZE * 0.88]} />
        <meshStandardMaterial
          color="#2c3733"
          roughness={0.52}
          metalness={0.28}
          transparent={wireframe}
          opacity={wireframe ? 0.68 : 0.96}
        />
      </instancedMesh>
      {/* Precision matte top datum cap */}
      <instancedMesh ref={capRef} args={[undefined, undefined, cells.length]}>
        <boxGeometry args={[CELL_SIZE * 0.89, 0.48, CELL_SIZE * 0.89]} />
        <meshStandardMaterial
          color="#7f918a"
          roughness={0.35}
          metalness={0.32}
        />
      </instancedMesh>
      {/* Crisp CAD edge wireframe (no diagonal face slashes) */}
      {wireframe && <ObstacleCadEdges cells={cells} bounds={bounds} />}
    </group>
  );
}

function Trail3D({ path, bounds }: { path: Cell[]; bounds: Bounds }) {
  const geometry = useRef<BufferGeometry>(null);
  const nodesRef = useRef<InstancedMesh>(null);

  const points = useMemo(
    () =>
      new Float32Array(
        path.slice(1).flatMap(([x, y], index) => [
          (path[index][0] - bounds.centerX) * CELL_SIZE,
          1.2,
          -(path[index][1] - bounds.centerY) * CELL_SIZE,
          (x - bounds.centerX) * CELL_SIZE,
          1.2,
          -(y - bounds.centerY) * CELL_SIZE,
        ]),
      ),
    [bounds, path],
  );

  useLayoutEffect(() => {
    geometry.current?.computeBoundingBox();
    geometry.current?.computeBoundingSphere();
  }, [points]);

  useLayoutEffect(() => {
    if (!nodesRef.current) return;
    const matrix = new Matrix4();
    path.forEach(([x, y], idx) => {
      matrix.makeTranslation(
        (x - bounds.centerX) * CELL_SIZE,
        1.25,
        -(y - bounds.centerY) * CELL_SIZE,
      );
      nodesRef.current!.setMatrixAt(idx, matrix);
    });
    nodesRef.current.instanceMatrix.needsUpdate = true;
    nodesRef.current.computeBoundingSphere();
  }, [bounds, path]);

  if (points.length < 6) return null;
  return (
    <group>
      <lineSegments>
        <bufferGeometry ref={geometry}>
          <bufferAttribute attach="attributes-position" args={[points, 3]} />
        </bufferGeometry>
        <lineBasicMaterial color="#79dec9" transparent opacity={0.85} />
      </lineSegments>
      <instancedMesh ref={nodesRef} args={[undefined, undefined, path.length]}>
        <cylinderGeometry args={[0.9, 0.9, 0.3, 10]} />
        <meshBasicMaterial color="#a6f0df" transparent opacity={0.75} />
      </instancedMesh>
    </group>
  );
}

function UltrasonicCone3D({
  origin,
  rotationY,
  reading,
  occluded,
}: {
  origin: [number, number, number];
  rotationY: number;
  reading: Range | undefined;
  occluded?: boolean;
}) {
  const coneGroupRef = useRef<Group>(null);
  const impactRef = useRef<Mesh>(null);
  const pulseRef = useRef<Mesh>(null);
  const curLen = useRef(30);

  const ok = !occluded && reading?.estado === "ok" && reading.cm != null;
  const targetLen = ok ? MathUtils.clamp(reading.cm!, 5, 160) : occluded ? 4 : 58;
  const color = proximityHex(reading?.cm ?? null, ok);

  const wedgeGeo = useMemo(() => {
    const spread = 0.24; // ~14 deg half-angle
    const shape = new Shape();
    shape.moveTo(0, 0);
    shape.lineTo(1, Math.tan(spread));
    shape.lineTo(1, -Math.tan(spread));
    shape.closePath();
    const geo = new ShapeGeometry(shape);
    geo.rotateX(-Math.PI / 2);
    return geo;
  }, []);

  useEffect(() => () => wedgeGeo.dispose(), [wedgeGeo]);

  useFrame((state, delta) => {
    const dt = Math.min(delta, 0.08);
    curLen.current = MathUtils.damp(curLen.current, targetLen, 9, dt);
    if (coneGroupRef.current) {
      coneGroupRef.current.scale.set(curLen.current, 1, curLen.current);
    }
    if (impactRef.current) {
      impactRef.current.visible = ok;
      impactRef.current.position.x = curLen.current;
      const pulse = 1 + 0.12 * Math.sin(state.clock.elapsedTime * 5.2);
      impactRef.current.scale.set(1, pulse, pulse);
    }
    if (pulseRef.current) {
      pulseRef.current.visible = ok;
      const wave = (state.clock.elapsedTime * 0.9) % 1;
      const px = 4 + wave * Math.max(curLen.current - 6, 4);
      pulseRef.current.position.x = px;
      const wScale = Math.max(0.15, (px / Math.max(curLen.current, 1)) * (curLen.current * 0.45));
      pulseRef.current.scale.set(1, 1, wScale);
      const mat = pulseRef.current.material as MeshBasicMaterial;
      mat.opacity = (1 - wave) * 0.55;
    }
  });

  return (
    <group position={origin} rotation={[0, rotationY, 0]}>
      <group ref={coneGroupRef}>
        <mesh geometry={wedgeGeo}>
          <meshBasicMaterial
            color={color}
            transparent
            opacity={ok ? 0.16 : 0.045}
            side={DoubleSide}
            depthWrite={false}
            blending={AdditiveBlending}
          />
        </mesh>
      </group>
      {/* Traveling acoustic pulse wavefront */}
      <mesh ref={pulseRef} position={[12, 0.15, 0]}>
        <boxGeometry args={[0.45, 0.2, 1]} />
        <meshBasicMaterial color={color} transparent opacity={0.4} depthWrite={false} />
      </mesh>
      {/* Echo impact highlight bar */}
      <mesh ref={impactRef} position={[30, 0.4, 0]}>
        <boxGeometry args={[0.9, 2.2, 6]} />
        <meshBasicMaterial color={color} transparent opacity={0.85} />
      </mesh>
    </group>
  );
}

function AgilvModel3D({
  pose,
  bounds,
  claw,
  us,
  showSonar,
  onPositionUpdate,
}: {
  pose: [number, number, number];
  bounds: Bounds;
  claw: string;
  us: Frame["us"];
  showSonar: boolean;
  onPositionUpdate: (pos: Vector3, heading: number) => void;
}) {
  const groupRef = useRef<Group>(null);
  const leftJawRef = useRef<Group>(null);
  const rightJawRef = useRef<Group>(null);
  const beaconRef = useRef<Mesh>(null);

  const targetX = pose[0] - bounds.centerX * CELL_SIZE;
  const targetZ = -pose[1] + bounds.centerY * CELL_SIZE;
  const targetHeading = (pose[2] * Math.PI) / 180;

  const curPos = useRef(new Vector3(targetX, 0, targetZ));
  const curHeading = useRef(targetHeading);
  const jawAngle = useRef(claw === "fechada" ? 0.34 : -0.18);

  const chassisEdges = useMemo(() => {
    const box = new BoxGeometry(11.8, 3.0, 7.6);
    const edges = new EdgesGeometry(box);
    box.dispose();
    return edges;
  }, []);

  useEffect(() => () => chassisEdges.dispose(), [chassisEdges]);

  useFrame((state, delta) => {
    const dt = Math.min(delta, 0.08);
    curPos.current.x = MathUtils.damp(curPos.current.x, targetX, 8.5, dt);
    curPos.current.z = MathUtils.damp(curPos.current.z, targetZ, 8.5, dt);

    const alignedHeading = shortestAngle(curHeading.current, targetHeading);
    curHeading.current = MathUtils.damp(curHeading.current, alignedHeading, 8.5, dt);

    if (groupRef.current) {
      groupRef.current.position.set(curPos.current.x, 0.5, curPos.current.z);
      groupRef.current.rotation.y = curHeading.current;
    }

    const desiredJaw = claw === "fechada" ? 0.34 : claw === "aberta" ? -0.18 : 0.05;
    jawAngle.current = MathUtils.damp(jawAngle.current, desiredJaw, 10, dt);
    if (leftJawRef.current) leftJawRef.current.rotation.y = -jawAngle.current;
    if (rightJawRef.current) rightJawRef.current.rotation.y = jawAngle.current;

    if (beaconRef.current) {
      const mat = beaconRef.current.material as MeshBasicMaterial;
      mat.opacity = 0.55 + 0.45 * Math.sin(state.clock.elapsedTime * 3.8);
    }

    onPositionUpdate(curPos.current, curHeading.current);
  });

  useLayoutEffect(() => {
    if (groupRef.current) {
      groupRef.current.position.set(curPos.current.x, 0.5, curPos.current.z);
      groupRef.current.rotation.y = curHeading.current;
    }
  }, []);

  const rollerXs = [-4.6, -1.6, 1.6, 4.6];

  return (
    <group ref={groupRef}>
      {/* Ground clearance safety ring */}
      <mesh position={[0, 0.25, 0]} rotation={[-Math.PI / 2, 0, 0]}>
        <ringGeometry args={[8.8, 9.25, 40]} />
        <meshBasicMaterial
          color="#79dec9"
          side={DoubleSide}
          transparent
          opacity={0.32}
        />
      </mesh>

      {/* Main Anodized Carbon Chassis */}
      <mesh position={[0, 2.5, 0]}>
        <boxGeometry args={[11.8, 3.0, 7.6]} />
        <meshStandardMaterial color="#18211f" roughness={0.42} metalness={0.45} />
      </mesh>
      <lineSegments position={[0, 2.5, 0]} geometry={chassisEdges}>
        <lineBasicMaterial color="#79dec9" transparent opacity={0.55} />
      </lineSegments>

      {/* Upper Raspberry Pi 4 Deck Plate */}
      <mesh position={[-0.8, 4.25, 0]}>
        <boxGeometry args={[7.4, 0.55, 5.4]} />
        <meshStandardMaterial color="#1f312a" roughness={0.4} metalness={0.25} />
      </mesh>
      {/* Status telemetry beacon LED */}
      <mesh ref={beaconRef} position={[-3.2, 4.65, 0]}>
        <boxGeometry args={[1.0, 0.28, 2.2]} />
        <meshBasicMaterial color="#79dec9" transparent opacity={0.9} />
      </mesh>

      {/* Forward Direction Chevron on Deck */}
      <mesh position={[2.8, 4.35, 0]} rotation={[-Math.PI / 2, 0, -Math.PI / 2]}>
        <coneGeometry args={[1.6, 3.2, 3]} />
        <meshBasicMaterial color="#79dec9" />
      </mesh>

      {/* Dual Caterpillar Tracks (Left = -Z, Right = +Z) */}
      {[-4.95, 4.95].map((zPos, sideIdx) => (
        <group key={sideIdx} position={[0, 1.75, zPos]}>
          <mesh>
            <boxGeometry args={[13.2, 3.1, 2.0]} />
            <meshStandardMaterial color="#121414" roughness={0.78} metalness={0.2} />
          </mesh>
          {/* Metallic track rollers */}
          {rollerXs.map((rx, idx) => (
            <mesh
              key={idx}
              position={[rx, -0.1, zPos < 0 ? -1.03 : 1.03]}
              rotation={[Math.PI / 2, 0, 0]}
            >
              <cylinderGeometry args={[0.92, 0.92, 0.2, 14]} />
              <meshStandardMaterial color="#58635e" roughness={0.35} metalness={0.7} />
            </mesh>
          ))}
        </group>
      ))}

      {/* Articulated Front Dual-Pincer Claw */}
      <group position={[5.9, 2.2, 0]}>
        {/* Left jaw */}
        <group ref={leftJawRef} position={[0, 0, -2.5]}>
          <mesh position={[2.2, 0, 0]}>
            <boxGeometry args={[4.4, 1.4, 0.7]} />
            <meshStandardMaterial color="#d8d4cb" roughness={0.3} metalness={0.65} />
          </mesh>
          <mesh position={[4.2, 0, 0.9]}>
            <boxGeometry args={[1.4, 1.4, 1.4]} />
            <meshStandardMaterial color="#79dec9" roughness={0.35} metalness={0.4} />
          </mesh>
        </group>
        {/* Right jaw */}
        <group ref={rightJawRef} position={[0, 0, 2.5]}>
          <mesh position={[2.2, 0, 0]}>
            <boxGeometry args={[4.4, 1.4, 0.7]} />
            <meshStandardMaterial color="#d8d4cb" roughness={0.3} metalness={0.65} />
          </mesh>
          <mesh position={[4.2, 0, -0.9]}>
            <boxGeometry args={[1.4, 1.4, 1.4]} />
            <meshStandardMaterial color="#79dec9" roughness={0.35} metalness={0.4} />
          </mesh>
        </group>
      </group>

      {/* 3× HC-SR04 Ultrasonic Sensor Heads */}
      {/* Front transducer inside claw */}
      <mesh position={[6.1, 2.5, 0]}>
        <boxGeometry args={[0.8, 1.3, 2.6]} />
        <meshStandardMaterial color="#9bb8ad" roughness={0.3} metalness={0.6} />
      </mesh>
      {/* Left & Right side ultrasonic transducers */}
      {[-4.0, 4.0].map((zOff, idx) => (
        <mesh key={idx} position={[0.6, 3.2, zOff]}>
          <boxGeometry args={[2.6, 1.2, 0.6]} />
          <meshStandardMaterial color="#9bb8ad" roughness={0.3} metalness={0.6} />
        </mesh>
      ))}

      {/* Live 3D Volumetric Ultrasonic Scanning Cones */}
      {showSonar && (
        <>
          <UltrasonicCone3D
            origin={[6.6, 1.6, 0]}
            rotationY={0}
            reading={us.frente}
            occluded={claw === "fechada"}
          />
          <UltrasonicCone3D
            origin={[0.6, 1.6, -4.4]}
            rotationY={Math.PI / 2}
            reading={us.esquerda}
          />
          <UltrasonicCone3D
            origin={[0.6, 1.6, 4.4]}
            rotationY={-Math.PI / 2}
            reading={us.direita}
          />
        </>
      )}
    </group>
  );
}

function TargetCube3D({
  cube,
  bounds,
  estimated,
}: {
  cube: Cell;
  bounds: Bounds;
  estimated: boolean;
}) {
  const cageRef = useRef<Group>(null);
  const pulseRingRef = useRef<Mesh>(null);
  const cageEdges = useMemo(() => {
    const box = new BoxGeometry(CUBE_SIZE + 2.6, CUBE_SIZE + 2.6, CUBE_SIZE + 2.6);
    const edges = new EdgesGeometry(box);
    box.dispose();
    return edges;
  }, []);

  useEffect(() => () => cageEdges.dispose(), [cageEdges]);

  useFrame((state) => {
    const t = state.clock.elapsedTime;
    if (cageRef.current) {
      cageRef.current.position.y = CUBE_SIZE / 2 + 1.1 + Math.sin(t * 2.2) * 0.55;
      cageRef.current.rotation.y = Math.sin(t * 0.8) * 0.14;
    }
    if (pulseRingRef.current) {
      const s = 1 + 0.14 * Math.sin(t * 2.8);
      pulseRingRef.current.scale.set(s, s, 1);
      const mat = pulseRingRef.current.material as MeshBasicMaterial;
      mat.opacity = 0.65 - 0.3 * Math.sin(t * 2.8);
    }
  });

  return (
    <group
      position={[
        (cube[0] - bounds.centerX) * CELL_SIZE,
        0,
        -(cube[1] - bounds.centerY) * CELL_SIZE,
      ]}
    >
      <group ref={cageRef} position={[0, CUBE_SIZE / 2 + 1.1, 0]}>
        <mesh>
          <boxGeometry args={[CUBE_SIZE, CUBE_SIZE, CUBE_SIZE]} />
          <meshStandardMaterial
            color={estimated ? "#c89e4e" : "#f0c875"}
            roughness={0.35}
            metalness={0.25}
            transparent
            opacity={estimated ? 0.52 : 0.92}
          />
        </mesh>
        <lineSegments geometry={cageEdges}>
          <lineBasicMaterial color="#f5d896" transparent opacity={0.85} />
        </lineSegments>
      </group>
      {/* Pulsing floor target beacon */}
      <mesh ref={pulseRingRef} rotation={[-Math.PI / 2, 0, 0]} position={[0, 0.55, 0]}>
        <ringGeometry args={[CUBE_SIZE * 0.65, CUBE_SIZE * 0.78, 4]} />
        <meshBasicMaterial color="#f0c875" side={DoubleSide} transparent opacity={0.75} />
      </mesh>
    </group>
  );
}

function EngineeringGrid({
  originX,
  originZ,
}: {
  originX: number;
  originZ: number;
}) {
  return (
    <group>
      {/* Subtle infinite matte floor substrate */}
      <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, -0.22, 0]}>
        <planeGeometry args={[1800, 1800]} />
        <meshStandardMaterial color="#090d0c" roughness={0.95} metalness={0.05} />
      </mesh>

      {/* Fine 15 cm technical grid */}
      <gridHelper
        args={[60 * CELL_SIZE, 60, "#24342e", "#17221e"]}
        position={[originX % CELL_SIZE, -0.08, originZ % CELL_SIZE]}
      />
      {/* Major 75 cm (5-cell) engineering grid */}
      <gridHelper
        args={[60 * CELL_SIZE, 12, "#395249", "#24352f"]}
        position={[originX % (CELL_SIZE * 5), -0.04, originZ % (CELL_SIZE * 5)]}
      />

      {/* Local Origin (0,0) Datum Triad */}
      <group position={[originX, 0.3, originZ]}>
        <mesh rotation={[-Math.PI / 2, 0, 0]}>
          <ringGeometry args={[4.4, 5.2, 36]} />
          <meshBasicMaterial color="#ece8df" side={DoubleSide} transparent opacity={0.85} />
        </mesh>
        <mesh rotation={[-Math.PI / 2, 0, 0]}>
          <ringGeometry args={[10.5, 10.9, 48]} />
          <meshBasicMaterial color="#4e645b" side={DoubleSide} transparent opacity={0.5} />
        </mesh>
        {/* +X axis (East, coral) */}
        <mesh position={[12, 0.35, 0]} rotation={[0, 0, -Math.PI / 2]}>
          <cylinderGeometry args={[0.25, 0.25, 24, 8]} />
          <meshBasicMaterial color="#e68875" />
        </mesh>
        <mesh position={[24.8, 0.35, 0]} rotation={[0, 0, -Math.PI / 2]}>
          <coneGeometry args={[1.0, 2.6, 8]} />
          <meshBasicMaterial color="#e68875" />
        </mesh>
        {/* +Y axis (North = -Z in Three, mint) */}
        <mesh position={[0, 0.35, -12]} rotation={[-Math.PI / 2, 0, 0]}>
          <cylinderGeometry args={[0.25, 0.25, 24, 8]} />
          <meshBasicMaterial color="#79dec9" />
        </mesh>
        <mesh position={[0, 0.35, -24.8]} rotation={[-Math.PI / 2, 0, 0]}>
          <coneGeometry args={[1.0, 2.6, 8]} />
          <meshBasicMaterial color="#79dec9" />
        </mesh>
        {/* Vertical Z datum pin */}
        <mesh position={[0, 6, 0]}>
          <cylinderGeometry args={[0.16, 0.16, 12, 8]} />
          <meshBasicMaterial color="#ece8df" transparent opacity={0.35} />
        </mesh>
      </group>
    </group>
  );
}

function formatCm(value: number, en: boolean) {
  return `${value.toLocaleString(en ? "en" : "pt-BR", {
    minimumFractionDigits: 1,
    maximumFractionDigits: 1,
  })} cm`;
}

function DistanceRuler3D({
  originCm,
  pose,
  bounds,
  zeroed,
}: {
  originCm: [number, number];
  pose: [number, number, number];
  bounds: Bounds;
  zeroed: boolean;
}) {
  const geomRef = useRef<BufferGeometry>(null);
  const sx = originCm[0] - bounds.centerX * CELL_SIZE;
  const sz = -originCm[1] + bounds.centerY * CELL_SIZE;
  const rx = pose[0] - bounds.centerX * CELL_SIZE;
  const rz = -pose[1] + bounds.centerY * CELL_SIZE;
  const dist = Math.hypot(pose[0] - originCm[0], pose[1] - originCm[1]);

  const positions = useMemo(() => {
    if (dist < 3) return new Float32Array(0);
    const dash = 3.0;
    const gap = 2.2;
    const step = dash + gap;
    const dx = rx - sx;
    const dz = rz - sz;
    const len = Math.hypot(dx, dz);
    if (len < 1) return new Float32Array(0);
    const ux = dx / len;
    const uz = dz / len;
    const verts: number[] = [];
    for (let t = 0; t < len; t += step) {
      const tEnd = Math.min(len, t + dash);
      verts.push(sx + ux * t, 0.85, sz + uz * t);
      verts.push(sx + ux * tEnd, 0.85, sz + uz * tEnd);
    }
    return new Float32Array(verts);
  }, [dist, rx, rz, sx, sz]);

  useLayoutEffect(() => {
    geomRef.current?.computeBoundingSphere();
  }, [positions]);

  if (!zeroed && positions.length === 0) return null;
  return (
    <group>
      {zeroed && (
        <mesh position={[sx, 0.36, sz]} rotation={[-Math.PI / 2, 0, 0]}>
          <ringGeometry args={[2.6, 3.3, 24]} />
          <meshBasicMaterial color="#79dec9" side={DoubleSide} transparent opacity={0.8} />
        </mesh>
      )}
      {positions.length >= 6 && (
        <lineSegments>
          <bufferGeometry key={positions.length} ref={geomRef}>
            <bufferAttribute attach="attributes-position" args={[positions, 3]} />
          </bufferGeometry>
          <lineBasicMaterial color="#ece8df" transparent opacity={0.55} />
        </lineSegments>
      )}
    </group>
  );
}

function LabelProjector({
  originX,
  originZ,
  cube,
  bounds,
  originLabelRef,
  cubeLabelRef,
  robotPosRef,
  hasPose,
  showDistLabel,
  distLabelRef,
}: {
  originX: number;
  originZ: number;
  cube: Cell | null;
  bounds: Bounds;
  originLabelRef: React.RefObject<HTMLDivElement | null>;
  cubeLabelRef: React.RefObject<HTMLDivElement | null>;
  robotPosRef: React.RefObject<Vector3>;
  hasPose: boolean;
  showDistLabel: boolean;
  distLabelRef: React.RefObject<HTMLDivElement | null>;
}) {
  const { camera, size } = useThree();
  const vec = useMemo(() => new Vector3(), []);

  useFrame(() => {
    const projectToDom = (
      el: HTMLDivElement | null,
      wx: number,
      wy: number,
      wz: number,
    ) => {
      if (!el) return;
      vec.set(wx, wy, wz).project(camera);
      const visible =
        vec.z >= -1 && vec.z <= 1 && Math.abs(vec.x) <= 1.05 && Math.abs(vec.y) <= 1.05;
      if (!visible) {
        el.style.opacity = "0";
        return;
      }
      const x = (vec.x * 0.5 + 0.5) * size.width;
      const y = (-vec.y * 0.5 + 0.5) * size.height;
      el.style.opacity = "1";
      el.style.transform = `translate3d(${x.toFixed(1)}px, ${y.toFixed(1)}px, 0) translate(-50%, -100%)`;
    };

    projectToDom(originLabelRef.current, originX, 14.5, originZ);
    if (cube) {
      projectToDom(
        cubeLabelRef.current,
        (cube[0] - bounds.centerX) * CELL_SIZE,
        CUBE_SIZE + 8,
        -(cube[1] - bounds.centerY) * CELL_SIZE,
      );
    }
    if (hasPose && showDistLabel) {
      projectToDom(
        distLabelRef.current,
        robotPosRef.current.x,
        12.5,
        robotPosRef.current.z,
      );
    } else if (distLabelRef.current) {
      distLabelRef.current.style.opacity = "0";
    }
  });

  return null;
}

function CameraRig({
  bounds,
  preset,
  resetToken,
  robotPosRef,
  robotHeadingRef,
  hasPose,
}: {
  bounds: Bounds;
  preset: CameraPreset;
  resetToken: number;
  robotPosRef: React.RefObject<Vector3>;
  robotHeadingRef: React.RefObject<number>;
  hasPose: boolean;
}) {
  const camera = useThree((s) => s.camera);
  const controlsRef = useRef<OrbitControlsImpl | null>(null);
  const animating = useRef(true);
  const desiredPos = useRef(new Vector3(110, 130, 145));
  const desiredTarget = useRef(new Vector3(0, 0, 0));

  useEffect(() => {
    const dist = Math.max(bounds.span * 1.15, 125);
    if (preset === "iso") {
      desiredPos.current.set(dist * 0.72, dist * 0.88, dist * 0.92);
      desiredTarget.current.set(0, 0, 0);
      animating.current = true;
    } else if (preset === "top") {
      desiredPos.current.set(0.01, dist * 1.48, 0.01);
      desiredTarget.current.set(0, 0, 0);
      animating.current = true;
    } else if (preset === "follow") {
      animating.current = true;
    }
  }, [preset, resetToken, bounds.span]);

  useFrame((_, delta) => {
    const dt = Math.min(delta, 0.08);
    const controls = controlsRef.current;
    if (!controls) return;

    if (preset === "follow" && hasPose && robotPosRef.current) {
      const rp = robotPosRef.current;
      const hd = robotHeadingRef.current ?? 0;
      const backX = rp.x - Math.cos(hd) * 74;
      const backZ = rp.z + Math.sin(hd) * 74;
      desiredPos.current.set(backX, 66, backZ);
      desiredTarget.current.set(rp.x + Math.cos(hd) * 14, 4, rp.z - Math.sin(hd) * 14);
      camera.position.lerp(desiredPos.current, 1 - Math.exp(-4.5 * dt));
      controls.target.lerp(desiredTarget.current, 1 - Math.exp(-6.5 * dt));
      controls.update();
      return;
    }

    if (animating.current) {
      camera.position.lerp(desiredPos.current, 1 - Math.exp(-5.5 * dt));
      controls.target.lerp(desiredTarget.current, 1 - Math.exp(-6.5 * dt));
      if (
        camera.position.distanceTo(desiredPos.current) < 0.8 &&
        controls.target.distanceTo(desiredTarget.current) < 0.5
      ) {
        animating.current = false;
      }
    }
    controls.update();
  });

  return (
    <OrbitControls
      ref={controlsRef}
      makeDefault
      enableDamping
      dampingFactor={0.075}
      minDistance={45}
      maxDistance={520}
      maxPolarAngle={Math.PI * 0.47}
      onStart={() => {
        if (preset !== "follow") animating.current = false;
      }}
    />
  );
}

function Scene({
  data,
  cube,
  cubeEstimated,
  trail,
  distance,
  showSonar,
  showWireframe,
  preset,
  resetToken,
  originLabelRef,
  cubeLabelRef,
  distLabelRef,
  showDistLabel,
}: Omit<SceneProps, "lang"> & { cubeEstimated: boolean }) {
  const bounds = useMemo(() => boundsFor(data, cube), [cube, data]);
  const pose = data?.pose ?? null;
  const originX = -bounds.centerX * CELL_SIZE;
  const originZ = bounds.centerY * CELL_SIZE;

  const robotPosRef = useRef(new Vector3(0, 0, 0));
  const robotHeadingRef = useRef(0);
  const handleRobotPos = useCallback((pos: Vector3, heading: number) => {
    robotPosRef.current.copy(pos);
    robotHeadingRef.current = heading;
  }, []);

  return (
    <>
      <color attach="background" args={["#080c0b"]} />
      <fog attach="fog" args={["#080c0b", 260, 720]} />
      <ambientLight intensity={0.9} />
      <hemisphereLight args={["#d7efe4", "#15211c", 1.25]} />
      <directionalLight position={[90, 160, 95]} intensity={2.1} color="#f3f1ea" />
      <directionalLight position={[-80, 60, -70]} intensity={0.75} color="#79dec9" />

      <CameraRig
        bounds={bounds}
        preset={preset}
        resetToken={resetToken}
        robotPosRef={robotPosRef}
        robotHeadingRef={robotHeadingRef}
        hasPose={!!pose}
      />

      <EngineeringGrid originX={originX} originZ={originZ} />

      <LabelProjector
        originX={originX}
        originZ={originZ}
        cube={cube}
        bounds={bounds}
        originLabelRef={originLabelRef}
        cubeLabelRef={cubeLabelRef}
        robotPosRef={robotPosRef}
        hasPose={!!pose}
        showDistLabel={showDistLabel}
        distLabelRef={distLabelRef}
      />

      {data && (
        <>
          <FreeTiles cells={data.free} bounds={bounds} />
          <ObstacleVolumes
            cells={data.walls}
            bounds={bounds}
            wireframe={showWireframe}
          />
          {trail && <Trail3D path={data.path} bounds={bounds} />}
        </>
      )}

      {pose && distance && (
        <DistanceRuler3D
          originCm={distance.originCm}
          pose={pose}
          bounds={bounds}
          zeroed={distance.zeroed}
        />
      )}

      {cube && (
        <TargetCube3D
          cube={cube}
          bounds={bounds}
          estimated={cubeEstimated}
        />
      )}

      {pose && data && (
        <AgilvModel3D
          pose={pose}
          bounds={bounds}
          claw={data.claw}
          us={data.us}
          showSonar={showSonar}
          onPositionUpdate={handleRobotPos}
        />
      )}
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
  distance = null,
  fallback,
}: Map3DProps) {
  const selectedCube = cube !== undefined ? cube : data?.cube ?? null;
  const resolvedLabel = cubeLabel ?? (lang === "en" ? "Cube" : "Cubo");
  const [webgl, setWebgl] = useState<boolean | null>(null);
  const [failed, setFailed] = useState(false);
  const [preset, setPreset] = useState<CameraPreset>("iso");
  const [resetToken, setResetToken] = useState(0);
  const [showSonar, setShowSonar] = useState(true);
  const [showWireframe, setShowWireframe] = useState(true);
  const canvasElement = useRef<HTMLCanvasElement | null>(null);
  const originLabelRef = useRef<HTMLDivElement | null>(null);
  const cubeLabelRef = useRef<HTMLDivElement | null>(null);
  const distLabelRef = useRef<HTMLDivElement | null>(null);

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
  const en = lang === "en";
  const tr = (pt: string, eng: string) => (en ? eng : pt);
  const pose = data?.pose ?? null;
  const showDistLabel = Boolean(
    pose && distance && distance.traveledCm >= 0.5 && Math.hypot(pose[0], pose[1]) >= 10,
  );
  const cmScale = (value: number) =>
    value.toLocaleString(en ? "en" : "pt-BR", { maximumFractionDigits: 2 });

  const note = en
    ? "Conceptual obstacle height: 15 cm; cube: 11.5 cm. Ultrasonic sensing does not measure height. Grid: 15 cm / cell."
    : "Altura conceitual do obstáculo: 15 cm; cubo: 11,5 cm. Ultrassom não mede altura. Grade: 15 cm / célula.";

  const interaction = en
    ? "Drag to orbit, scroll to zoom, right-drag to pan."
    : "Arraste para orbitar, role para zoom, botão direito para deslocar.";

  return (
    <div className="arenaView">
      <div className="arenaViewBar">
        <div className="arenaViewLabel">
          3D · {tr("gêmeo espacial CAD", "CAD spatial twin")}
        </div>
        {!showFallback && (
          <div className="map3dHudControls">
            <div className="map3dPillGroup" role="group" aria-label={tr("Câmera 3D", "3D camera")}>
              {(
                [
                  ["iso", "ISO"],
                  ["top", "TOP"],
                  ["follow", tr("SEGUIR", "FOLLOW")],
                ] as const
              ).map(([id, text]) => (
                <button
                  key={id}
                  type="button"
                  aria-pressed={preset === id}
                  onClick={() => {
                    setPreset(id);
                    setResetToken((n) => n + 1);
                  }}
                >
                  {text}
                </button>
              ))}
              <button
                type="button"
                title={tr("Resetar enquadramento", "Reset framing")}
                onClick={() => setResetToken((n) => n + 1)}
              >
                ↺
              </button>
            </div>
            <div className="map3dPillGroup" role="group" aria-label={tr("Camadas técnicas", "Technical layers")}>
              <button
                type="button"
                aria-pressed={showSonar}
                onClick={() => setShowSonar((v) => !v)}
              >
                SONAR
              </button>
              <button
                type="button"
                aria-pressed={showWireframe}
                onClick={() => setShowWireframe((v) => !v)}
              >
                CAD
              </button>
            </div>
          </div>
        )}
      </div>

      <div
        className="arena3d arenaView3d"
        role="region"
        aria-label={tr("Mapa tridimensional de telemetria", "Three-dimensional telemetry map")}
      >
        <i className="hudReticle tl" aria-hidden="true" />
        <i className="hudReticle tr" aria-hidden="true" />
        <i className="hudReticle bl" aria-hidden="true" />
        <i className="hudReticle br" aria-hidden="true" />

        {webgl === true && !failed ? (
          <CanvasBoundary fallback={fallback} onFailure={() => setFailed(true)}>
            <Canvas
              ref={captureCanvas}
              camera={{ position: [108, 128, 138], fov: 32, near: 1, far: 1600 }}
              dpr={[1, 1.75]}
              gl={{ antialias: true, powerPreference: "high-performance" }}
              fallback={fallback}
              tabIndex={0}
              aria-label={
                en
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
                cubeEstimated={cubeEstimated}
                trail={trail}
                distance={distance}
                showSonar={showSonar}
                showWireframe={showWireframe}
                preset={preset}
                resetToken={resetToken}
                originLabelRef={originLabelRef}
                cubeLabelRef={cubeLabelRef}
                distLabelRef={distLabelRef}
                showDistLabel={showDistLabel}
              />
            </Canvas>
          </CanvasBoundary>
        ) : (
          webgl !== null && fallback
        )}

        {/* Native 3D-projected floating HUD labels (zero React sub-root unmount leaks) */}
        {webgl === true && !showFallback && (
          <div className="map3dLabelLayer" aria-hidden="true">
            <div ref={originLabelRef} className="arenaViewOriginLabel map3dProjectedLabel">
              {en ? "ORIGIN (0,0)" : "ORIGEM (0,0)"}
            </div>
            {selectedCube && (
              <div ref={cubeLabelRef} className="arenaViewCubeLabel map3dProjectedLabel">
                {resolvedLabel}
              </div>
            )}
            <div ref={distLabelRef} className="arenaViewDistLabel map3dProjectedLabel">
              {distance ? `${formatCm(distance.traveledCm, en)} · ${distance.deltaTicks}p` : ""}
            </div>
          </div>
        )}

        {/* Distance & encoder HUD telemetry inside 3D viewport (shown in WebGL & fallback) */}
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

        {/* Minimalist HUD telemetry overlay inside 3D viewport */}
        {!showFallback && data && (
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

        {webgl === null && (
          <div className="arenaViewEmpty" role="status">
            {tr("Verificando suporte a 3D…", "Checking 3D support…")}
          </div>
        )}
        {webgl === true && !data && !showFallback && (
          <div className="arenaViewEmpty" role="status">
            {tr(
              "Aguardando telemetria. Nenhum dado do mapa é simulado.",
              "Awaiting telemetry. No map data is simulated.",
            )}
          </div>
        )}
        {data && !data.pose && !showFallback && (
          <div className="arenaViewEmpty" role="status">
            {tr(
              "Pose indisponível: robô omitido. Origem e células observadas permanecem visíveis.",
              "Pose unavailable: robot marker omitted. Origin and observed cells remain shown.",
            )}
          </div>
        )}
      </div>

      <p className="arenaViewNote">
        {showFallback
          ? `${tr("WebGL indisponível: fallback SVG isométrico.", "WebGL unavailable: isometric SVG fallback.")} ${note}`
          : `${note} ${interaction}`}
      </p>
    </div>
  );
}
