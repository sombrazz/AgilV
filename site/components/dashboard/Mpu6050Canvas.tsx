"use client";
import { Canvas, useFrame } from "@react-three/fiber";
import { OrbitControls } from "@react-three/drei/core/OrbitControls";
import {
  Component,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import {
  BoxGeometry,
  DoubleSide,
  EdgesGeometry,
  Group,
  MathUtils,
  Mesh,
  MeshBasicMaterial,
  Quaternion,
  Vector3,
} from "three";

export type MpuSceneProps = {
  yawDeg: number;
  pitchDeg: number;
  rollDeg: number;
  gyroZ: number;
  accel: [number, number, number] | null;
  active: boolean;
  hasSixDof: boolean;
  fallback: ReactNode;
};

function shortestAngleRad(current: number, target: number) {
  let diff = (target - current) % (Math.PI * 2);
  if (diff > Math.PI) diff -= Math.PI * 2;
  if (diff < -Math.PI) diff += Math.PI * 2;
  return current + diff;
}

function Gy521Board({
  yawDeg,
  pitchDeg,
  rollDeg,
  gyroZ,
  accel,
  active,
  hasSixDof,
}: Omit<MpuSceneProps, "fallback">) {
  const boardRef = useRef<Group>(null);
  const yawArcRef = useRef<Mesh>(null);
  const accelArrowRef = useRef<Group>(null);
  const ledMatRef = useRef<MeshBasicMaterial>(null);

  const curYaw = useRef((yawDeg * Math.PI) / 180);
  const curPitch = useRef((pitchDeg * Math.PI) / 180);
  const curRoll = useRef((rollDeg * Math.PI) / 180);
  const curGyro = useRef(gyroZ);
  const targetVec = useMemo(() => new Vector3(), []);
  const upAxis = useMemo(() => new Vector3(0, 1, 0), []);
  const arrowQuat = useMemo(() => new Quaternion(), []);

  const pcbEdges = useMemo(() => {
    const box = new BoxGeometry(2.2, 0.14, 1.6);
    const edges = new EdgesGeometry(box);
    box.dispose();
    return edges;
  }, []);

  const icEdges = useMemo(() => {
    const box = new BoxGeometry(0.46, 0.08, 0.46);
    const edges = new EdgesGeometry(box);
    box.dispose();
    return edges;
  }, []);

  useEffect(() => {
    return () => {
      pcbEdges.dispose();
      icEdges.dispose();
    };
  }, [pcbEdges, icEdges]);

  const pinOffsets = useMemo(
    () => Array.from({ length: 8 }, (_, idx) => -0.56 + idx * 0.16),
    [],
  );

  useFrame((state, delta) => {
    const dt = Math.min(delta, 0.08);
    const targetYaw = (yawDeg * Math.PI) / 180;
    const targetPitch = (pitchDeg * Math.PI) / 180;
    const targetRoll = (rollDeg * Math.PI) / 180;

    const alignedYaw = shortestAngleRad(curYaw.current, targetYaw);
    curYaw.current = MathUtils.damp(curYaw.current, alignedYaw, 7.5, dt);
    curPitch.current = MathUtils.damp(curPitch.current, targetPitch, 8.5, dt);
    curRoll.current = MathUtils.damp(curRoll.current, targetRoll, 8.5, dt);
    curGyro.current = MathUtils.damp(curGyro.current, gyroZ, 9, dt);

    if (boardRef.current) {
      boardRef.current.rotation.order = "YXZ";
      boardRef.current.rotation.y = curYaw.current;
      boardRef.current.rotation.x = curPitch.current;
      boardRef.current.rotation.z = curRoll.current;
    }

    if (yawArcRef.current) {
      const intensity = Math.min(1, Math.abs(curGyro.current) / 90);
      yawArcRef.current.visible = intensity > 0.03;
      const scale = 1 + intensity * 0.05;
      yawArcRef.current.scale.set(scale, scale, 1);
      yawArcRef.current.rotation.z +=
        Math.sign(curGyro.current || 1) * dt * (1.2 + intensity * 2.8);
    }

    if (accelArrowRef.current && accel && hasSixDof) {
      targetVec.set(accel[0], accel[2], -accel[1]);
      const mag = targetVec.length();
      if (mag > 0.05) {
        targetVec.normalize();
        arrowQuat.setFromUnitVectors(upAxis, targetVec);
        accelArrowRef.current.quaternion.slerp(arrowQuat, 1 - Math.exp(-8 * dt));
        const len = MathUtils.clamp(mag, 0.4, 1.5);
        accelArrowRef.current.scale.set(1, len, 1);
      }
    }

    if (ledMatRef.current) {
      const pulse = active
        ? 0.65 + 0.35 * Math.sin(state.clock.elapsedTime * 3.4)
        : 0.18;
      ledMatRef.current.opacity = pulse;
    }
  });

  return (
    <group>
      {/* Stationary outer precision reference gimbal */}
      <group>
        {/* Horizontal yaw reference ring */}
        <mesh rotation={[-Math.PI / 2, 0, 0]}>
          <ringGeometry args={[1.66, 1.69, 72]} />
          <meshBasicMaterial
            color="#35463f"
            side={DoubleSide}
            transparent
            opacity={0.7}
          />
        </mesh>
        {/* Subtle cardinal ticks on horizontal ring */}
        {[0, Math.PI / 2, Math.PI, (3 * Math.PI) / 2].map((angle, i) => (
          <mesh
            key={i}
            position={[Math.cos(angle) * 1.76, 0, -Math.sin(angle) * 1.76]}
            rotation={[0, angle, 0]}
          >
            <boxGeometry args={[0.14, 0.02, 0.03]} />
            <meshBasicMaterial color={i === 0 ? "#79dec9" : "#4f5c56"} />
          </mesh>
        ))}
        {/* Pitch reference meridian */}
        <mesh rotation={[0, Math.PI / 2, 0]}>
          <torusGeometry args={[1.67, 0.008, 8, 64]} />
          <meshBasicMaterial color="#2a3531" transparent opacity={0.55} />
        </mesh>
        {/* Roll reference meridian */}
        <mesh>
          <torusGeometry args={[1.67, 0.008, 8, 64]} />
          <meshBasicMaterial color="#2a3531" transparent opacity={0.45} />
        </mesh>
        {/* Dynamic angular rate ring around Z */}
        <mesh ref={yawArcRef} rotation={[-Math.PI / 2, 0, 0]} position={[0, -0.02, 0]}>
          <ringGeometry args={[1.52, 1.59, 48, 1, 0, Math.PI * 1.15]} />
          <meshBasicMaterial
            color="#79dec9"
            side={DoubleSide}
            transparent
            opacity={0.75}
          />
        </mesh>
      </group>

      {/* Rotating GY-521 MPU-6050 PCB Assembly */}
      <group ref={boardRef}>
        {/* Main GY-521 PCB Substrate */}
        <mesh castShadow receiveShadow>
          <boxGeometry args={[2.2, 0.14, 1.6]} />
          <meshStandardMaterial
            color="#11242b"
            roughness={0.48}
            metalness={0.22}
          />
        </mesh>
        <lineSegments geometry={pcbEdges}>
          <lineBasicMaterial color="#3c626d" transparent opacity={0.7} />
        </lineSegments>

        {/* PCB Silkscreen Border Inset */}
        <mesh position={[0, 0.072, 0]} rotation={[-Math.PI / 2, 0, 0]}>
          <planeGeometry args={[2.06, 1.46]} />
          <meshBasicMaterial color="#162d36" transparent opacity={0.4} />
        </mesh>

        {/* Corner Mounting Holes (Gold Annular Rings) */}
        {[
          [-0.86, 0.56],
          [-0.86, -0.56],
        ].map(([x, z], idx) => (
          <group key={idx} position={[x, 0.075, z]}>
            <mesh rotation={[-Math.PI / 2, 0, 0]}>
              <ringGeometry args={[0.1, 0.16, 24]} />
              <meshStandardMaterial
                color="#c8a862"
                metalness={0.85}
                roughness={0.25}
                side={DoubleSide}
              />
            </mesh>
            <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, 0.002, 0]}>
              <circleGeometry args={[0.095, 24]} />
              <meshBasicMaterial color="#090c0d" />
            </mesh>
          </group>
        ))}

        {/* 8-Pin Header Strip (VCC GND SCL SDA XDA XCL AD0 INT) */}
        <mesh position={[0.92, 0.12, 0]}>
          <boxGeometry args={[0.18, 0.1, 1.32]} />
          <meshStandardMaterial color="#151718" roughness={0.65} metalness={0.1} />
        </mesh>
        {pinOffsets.map((z, idx) => (
          <group key={idx} position={[0.92, 0.06, z]}>
            {/* Solder pad */}
            <mesh position={[0, 0.015, 0]} rotation={[-Math.PI / 2, 0, 0]}>
              <ringGeometry args={[0.032, 0.056, 14]} />
              <meshStandardMaterial
                color="#d8b970"
                metalness={0.9}
                roughness={0.2}
                side={DoubleSide}
              />
            </mesh>
            {/* Gold header pin */}
            <mesh position={[0, 0.16, 0]}>
              <boxGeometry args={[0.04, 0.24, 0.04]} />
              <meshStandardMaterial
                color="#e5c878"
                metalness={0.92}
                roughness={0.18}
              />
            </mesh>
          </group>
        ))}

        {/* Central MPU-6050 QFN-24 MEMS IC */}
        <group position={[-0.08, 0.11, 0]}>
          <mesh>
            <boxGeometry args={[0.46, 0.08, 0.46]} />
            <meshStandardMaterial color="#16181a" roughness={0.35} metalness={0.3} />
          </mesh>
          <lineSegments geometry={icEdges}>
            <lineBasicMaterial color="#5c696d" transparent opacity={0.65} />
          </lineSegments>
          {/* Pin 1 orientation dot */}
          <mesh position={[-0.14, 0.043, -0.14]} rotation={[-Math.PI / 2, 0, 0]}>
            <circleGeometry args={[0.032, 12]} />
            <meshBasicMaterial color="#d8d4cb" />
          </mesh>
          {/* Subtle MEMS inner marking */}
          <mesh position={[0, 0.042, 0]} rotation={[-Math.PI / 2, 0, 0]}>
            <ringGeometry args={[0.07, 0.09, 4]} />
            <meshBasicMaterial color="#79dec9" transparent opacity={0.55} />
          </mesh>
        </group>

        {/* SMD 3.3V Voltage Regulator & Bypass Capacitors */}
        <mesh position={[-0.5, 0.105, 0.34]}>
          <boxGeometry args={[0.24, 0.07, 0.14]} />
          <meshStandardMaterial color="#191b1c" roughness={0.5} metalness={0.25} />
        </mesh>
        {[
          [-0.45, -0.32],
          [-0.22, -0.44],
          [0.34, 0.36],
          [0.34, -0.36],
        ].map(([x, z], idx) => (
          <mesh key={idx} position={[x, 0.095, z]}>
            <boxGeometry args={[0.12, 0.05, 0.07]} />
            <meshStandardMaterial color="#8c6d46" roughness={0.4} metalness={0.35} />
          </mesh>
        ))}

        {/* Power Status SMD LED */}
        <mesh position={[0.48, 0.1, -0.52]}>
          <boxGeometry args={[0.11, 0.05, 0.07]} />
          <meshBasicMaterial
            ref={ledMatRef}
            color={active ? "#79dec9" : "#6b736f"}
            transparent
            opacity={0.85}
          />
        </mesh>

        {/* Board-Local Axis Vectors (+X forward coral, +Y left mint, +Z up amber) */}
        {/* +X Axis */}
        <group position={[0.38, 0.11, 0]} rotation={[0, 0, -Math.PI / 2]}>
          <mesh position={[0, 0.32, 0]}>
            <cylinderGeometry args={[0.015, 0.015, 0.64, 8]} />
            <meshBasicMaterial color="#e68875" />
          </mesh>
          <mesh position={[0, 0.68, 0]}>
            <coneGeometry args={[0.055, 0.15, 10]} />
            <meshBasicMaterial color="#e68875" />
          </mesh>
        </group>
        {/* +Y Axis */}
        <group position={[-0.08, 0.11, -0.32]} rotation={[-Math.PI / 2, 0, 0]}>
          <mesh position={[0, 0.28, 0]}>
            <cylinderGeometry args={[0.015, 0.015, 0.56, 8]} />
            <meshBasicMaterial color="#79dec9" />
          </mesh>
          <mesh position={[0, 0.6, 0]}>
            <coneGeometry args={[0.055, 0.15, 10]} />
            <meshBasicMaterial color="#79dec9" />
          </mesh>
        </group>
        {/* +Z Axis */}
        <group position={[-0.08, 0.15, 0]}>
          <mesh position={[0, 0.38, 0]}>
            <cylinderGeometry args={[0.014, 0.014, 0.76, 8]} />
            <meshBasicMaterial color="#f0c875" />
          </mesh>
          <mesh position={[0, 0.8, 0]}>
            <coneGeometry args={[0.05, 0.14, 10]} />
            <meshBasicMaterial color="#f0c875" />
          </mesh>
        </group>

        {/* Net Acceleration Vector (shown when 6-DOF accel is live) */}
        {accel && hasSixDof && (
          <group ref={accelArrowRef} position={[-0.08, 0.14, 0]}>
            <mesh position={[0, 0.52, 0]}>
              <cylinderGeometry args={[0.012, 0.012, 1.04, 8]} />
              <meshBasicMaterial color="#ece8df" transparent opacity={0.45} />
            </mesh>
            <mesh position={[0, 1.08, 0]}>
              <sphereGeometry args={[0.045, 10, 10]} />
              <meshBasicMaterial color="#ece8df" transparent opacity={0.85} />
            </mesh>
          </group>
        )}
      </group>
    </group>
  );
}

class MpuCanvasBoundary extends Component<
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

export default function Mpu6050Canvas(props: MpuSceneProps) {
  const [webgl, setWebgl] = useState<boolean | null>(null);
  const [failed, setFailed] = useState(false);
  const canvasEl = useRef<HTMLCanvasElement | null>(null);

  const captureCanvas = useCallback((el: HTMLCanvasElement | null) => {
    canvasEl.current = el;
  }, []);

  useEffect(() => {
    setWebgl(hasWebGL());
  }, []);

  useEffect(() => {
    const el = canvasEl.current;
    if (!el) return;
    const onLost = (e: Event) => {
      e.preventDefault();
      setFailed(true);
    };
    const onErr = () => setFailed(true);
    el.addEventListener("webglcontextlost", onLost);
    el.addEventListener("webglcontextcreationerror", onErr);
    return () => {
      el.removeEventListener("webglcontextlost", onLost);
      el.removeEventListener("webglcontextcreationerror", onErr);
    };
  }, [webgl]);

  if (webgl === false || failed) {
    return <>{props.fallback}</>;
  }

  if (webgl === null) {
    return <div className="mpuCanvasLoading">MPU-6050 3D…</div>;
  }

  return (
    <MpuCanvasBoundary fallback={props.fallback} onFailure={() => setFailed(true)}>
      <Canvas
        ref={captureCanvas}
        camera={{ position: [3.25, 2.75, 3.55], fov: 37, near: 0.1, far: 40 }}
        dpr={[1, 1.75]}
        gl={{ antialias: true, alpha: true, powerPreference: "high-performance" }}
      >
        <ambientLight intensity={0.95} />
        <hemisphereLight args={["#dff5ec", "#16211e", 1.1]} />
        <directionalLight position={[4, 6, 4]} intensity={2.1} color="#f5f3ec" />
        <directionalLight position={[-4, 2, -3]} intensity={0.9} color="#79dec9" />
        <Gy521Board
          yawDeg={props.yawDeg}
          pitchDeg={props.pitchDeg}
          rollDeg={props.rollDeg}
          gyroZ={props.gyroZ}
          accel={props.accel}
          active={props.active}
          hasSixDof={props.hasSixDof}
        />
        <OrbitControls
          enableZoom={false}
          enablePan={false}
          enableDamping
          dampingFactor={0.07}
          minPolarAngle={Math.PI * 0.12}
          maxPolarAngle={Math.PI * 0.48}
        />
      </Canvas>
    </MpuCanvasBoundary>
  );
}
