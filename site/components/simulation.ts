export type Lang = "pt" | "en";
export type Cell = [number, number];
export type Mode = "manual" | "assistido" | "missao" | "tabuleiro";
export type BoardState = {
  pronto: boolean;
  referenciado: boolean;
  divisoes: number;
  bloqueadas: string[];
  celula: string | null;
  casa_eco_frontal: string | null;
  fase: string;
  origem: string | null;
  destino: string | null;
};
export type Range = {
  cm: number | null;
  estado: string;
  idade_s?: number | null;
};
export type ImuData = {
  acel_g: [number, number, number];
  giro_graus_s: [number, number, number];
  temperatura_c?: number | null;
};
export type Frame = {
  us: Record<"frente" | "esquerda" | "direita", Range>;
  ticks: number;
  gyro: number;
  imu?: ImuData | null;
  pose: [number, number, number] | null;
  mode: Mode;
  busy: boolean;
  claw: string;
  message: string;
  free: Cell[];
  walls: Cell[];
  path: Cell[];
  cube?: Cell | null;
  phase?: string | null;
  tabuleiro?: BoardState;
  exploracao?: { pronto: boolean; fase: string };
  power?: {
    esquerda: number;
    direita: number;
    nominal?: number | null;
  };
};
const dirs: Cell[] = [
  [1, 0],
  [0, 1],
  [-1, 0],
  [0, -1],
];
const key = (c: Cell) => c.join(",");
const step = (a: Cell, b: Cell): Cell => [a[0] + b[0], a[1] + b[1]];
const room = new Set(["2,1", "2,2", "2,3", "-2,1", "-2,2", "4,-2", "5,-2"]);
function wall([x, y]: Cell) {
  return x < -4 || x > 7 || y < -3 || y > 5 || room.has(key([x, y]));
}
const unpack = (s: string): Cell => s.split(",").map(Number) as Cell;

export class Simulation {
  pos: Cell = [0, 0];
  heading = 0;
  ticks = 0;
  gyro = 0;
  claw = "aberta";
  target: Cell = [5, 3];
  seen = false;
  holding = false;
  phase = "idle";
  mode: Mode = "manual";
  message = "";
  power: [number, number] = [0, 0];
  path: Cell[] = [[0, 0]];
  free = new Set(["0,0"]);
  walls = new Set<string>();
  visited = new Set(["0,0"]);
  scanned = new Set<string>();
  private stepCount = 0;
  private linearImpulse = 0;
  private turnImpulse = 0;
  constructor() {
    this.scan();
  }
  range(h: number) {
    let p = this.pos;
    for (let i = 1; i <= 8; i++) {
      p = step(p, dirs[(h + 4) % 4]);
      if (wall(p)) {
        this.walls.add(key(p));
        return i * 15 - 7.5;
      }
      if (!this.holding && key(p) === key(this.target)) {
        if (h === this.heading) this.seen = true;
        this.walls.add(key(p));
        this.free.delete(key(p));
        return i * 15 - 7.5;
      }
      this.free.add(key(p));
    }
    return null;
  }
  scan() {
    return [this.heading, (this.heading + 1) % 4, (this.heading + 3) % 4].map(
      (h) => this.range(h),
    );
  }
  approach() {
    return key(step(this.pos, dirs[this.heading])) === key(this.target);
  }
  move(sign: number) {
    const p = step(this.pos, dirs[(this.heading + (sign < 0 ? 2 : 0)) % 4]);
    if (wall(p) || (!this.holding && key(p) === key(this.target))) {
      this.message = "blocked";
      this.linearImpulse = -sign * 0.14;
      return;
    }
    this.pos = p;
    this.visited.add(key(p));
    this.path.push(p);
    this.ticks += 12;
    this.power = sign < 0 ? [-35, -35] : [35, 35];
    this.linearImpulse = sign * 0.24;
    this.turnImpulse = 0;
    if (this.path.length > 1600) this.path.shift();
    this.scan();
  }
  turn(sign: number) {
    this.heading = (this.heading + sign + 4) % 4;
    this.gyro = 90 * sign;
    this.power = sign < 0 ? [35, -35] : [-35, 35];
    this.turnImpulse = sign;
    this.linearImpulse = 0;
    this.scan();
  }
  orient(to: Cell) {
    const d = dirs.findIndex(
      ([x, y]) => x === to[0] - this.pos[0] && y === to[1] - this.pos[1],
    );
    if (d === this.heading) return true;
    this.turn((d - this.heading + 4) % 4 === 3 ? -1 : 1);
    return false;
  }
  route(goal: (cell: Cell) => boolean): Cell | null {
    const nodes = [this.pos],
      prev = new Map<string, Cell | null>([[key(this.pos), null]]);
    for (let i = 0; i < nodes.length; i++) {
      let p = nodes[i];
      if (i && goal(p)) {
        while (key(prev.get(key(p))!) !== key(this.pos)) p = prev.get(key(p))!;
        return p;
      }
      for (const d of dirs) {
        const n = step(p, d),
          k = key(n);
        if (
          this.free.has(k) &&
          !prev.has(k) &&
          !this.walls.has(k)
        ) {
          prev.set(k, p);
          nodes.push(n);
        }
      }
    }
    return null;
  }
  tick() {
    this.stepCount += 1;
    this.gyro = 0;
    this.power = [0, 0];
    this.linearImpulse *= 0.32;
    this.turnImpulse *= 0.25;
    if (Math.abs(this.linearImpulse) < 0.01) this.linearImpulse = 0;
    if (Math.abs(this.turnImpulse) < 0.02) this.turnImpulse = 0;
    if (this.mode !== "missao" || this.phase !== "explorando") return;
    const here = key(this.pos);
    if (!this.scanned.has(here)) {
      this.scan();
      this.turn(1);
      this.scanned.add(here);
      return;
    }
    const dest = this.route((p) => !this.visited.has(key(p)));
    if (!dest) {
      this.phase = "sem_passagens";
      return;
    }
    if (this.orient(dest)) this.move(1);
  }
  command(cmd: string) {
    this.stepCount += 1;
    this.message = "";
    this.gyro = 0;
    this.power = [0, 0];
    this.linearImpulse = 0;
    this.turnImpulse = 0;
    if (cmd === "manual" || cmd === "missao") {
      this.mode = cmd as Mode;
      this.phase = "idle";
      this.power = [0, 0];
      return;
    }
    if (cmd === "start" && this.mode === "missao") {
      if (this.claw === "fechada") {
        this.message = "openClawFirst";
        return;
      }
      this.free = new Set([key(this.pos)]);
      this.walls.clear();
      this.scanned.clear();
      this.visited = new Set([key(this.pos)]);
      this.path = [[...this.pos]];
      this.seen = false;
      this.phase = "explorando";
      return;
    }
    if (cmd === "stop") {
      if (this.phase === "explorando") this.phase = "cancelada";
      this.power = [0, 0];
      return;
    }
    if (this.mode === "missao") return;
    if (cmd.startsWith("t ")) cmd = cmd.slice(2);
    if (cmd === "w" || cmd === "s") this.move(cmd === "w" ? 1 : -1);
    if (cmd === "a" || cmd === "d") this.turn(cmd === "a" ? 1 : -1);
    if (cmd === "pegar" || cmd === "fechar") {
      if (this.approach()) {
        this.holding = true;
        this.seen = true;
        this.walls.delete(key(this.target));
      } else if (cmd === "pegar") {
        this.message = "alignFirst";
        return;
      }
      this.claw = "fechada";
    }
    if (cmd === "abrir" || cmd === "soltar") {
      if (this.holding) this.target = [...this.pos];
      this.holding = false;
      this.claw = "aberta";
    }
  }
  private simulatedImu(): ImuData {
    // Deterministic gentle MEMS micro-ripple + chassis inertia during track actuation
    const t = this.stepCount * 0.72;
    const moving = this.power[0] !== 0 || this.power[1] !== 0;
    const vib = moving ? 0.022 : 0.005;
    const ax = Number(
      (this.linearImpulse + Math.sin(t * 1.7) * vib).toFixed(3),
    );
    const ay = Number(
      (this.turnImpulse * 0.14 + Math.cos(t * 2.1) * vib).toFixed(3),
    );
    const az = Number(
      (
        Math.sqrt(Math.max(0.85, 1 - ax * ax - ay * ay)) +
        Math.sin(t * 3.1) * (vib * 0.6)
      ).toFixed(3),
    );
    const gx = Number(
      (this.turnImpulse * 4.5 + Math.cos(t * 1.9) * (moving ? 1.4 : 0.25)).toFixed(2),
    );
    const gy = Number(
      (-this.linearImpulse * 14 + Math.sin(t * 2.3) * (moving ? 1.6 : 0.25)).toFixed(2),
    );
    const gz = Number(
      (this.gyro + Math.sin(t * 1.3) * (moving ? 1.1 : 0.18)).toFixed(2),
    );
    const temp = Number((31.2 + Math.sin(t * 0.2) * 0.4 + (moving ? 0.6 : 0)).toFixed(1));
    return {
      acel_g: [ax, ay, az],
      giro_graus_s: [gx, gy, gz],
      temperatura_c: temp,
    };
  }
  frame(): Frame {
    const [frente, esquerda, direita] = this.scan().map((cm) => ({
      cm,
      estado: cm === null ? "fora de alcance" : "ok",
    }));
    const imu = this.simulatedImu();
    return {
      us: { frente, esquerda, direita },
      ticks: this.ticks,
      gyro: this.gyro,
      imu,
      pose: [this.pos[0] * 15, this.pos[1] * 15, this.heading * 90],
      mode: this.mode,
      busy: false,
      claw: this.claw,
      message: this.message,
      free: Array.from(this.free, unpack),
      walls: Array.from(this.walls, unpack),
      path: [...this.path],
      cube: this.seen ? (this.holding ? this.pos : this.target) : null,
      phase: this.phase,
      power: {
        esquerda: this.power[0],
        direita: this.power[1],
        nominal: 35,
      },
    };
  }
}
