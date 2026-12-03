export type Lang = "pt" | "en";
export type Cell = [number, number];
export type Mode = "manual" | "assistido" | "missao" | "tabuleiro";
export type BoardState = {
  pronto: boolean;
  referenciado: boolean;
  divisoes: number;
  bloqueadas: string[];
  celula: string | null;
  localizacao?: "paredes" | "encoder";
  referencia_automatica?: boolean;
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
export type ImuCalState = {
  ativa: boolean;
  modo: "completo" | "rapido";
  etapa: "inativa" | "repouso" | "girar_esquerda" | "concluida" | "erro";
  progresso: number;
  instrucao: string;
  angulo_detectado: number;
  calibrado: boolean;
  eixo_giro: number;
  sinal_giro: number;
  estabilizar_reto: boolean;
  rumo_alvo: number | null;
};
export type EncoderCalState = {
  ativa: boolean;
  etapa:
    | "inativa"
    | "preparando"
    | "medindo_inicio"
    | "movendo"
    | "medindo_fim"
    | "concluida"
    | "erro";
  progresso: number;
  instrucao: string;
  d0_cm: number | null;
  d_atual_cm: number | null;
  d1_cm: number | null;
  variacao_cm: number | null;
  pulsos: number;
  cm_por_pulso: number | null;
};
export type Frame = {
  us: Record<"frente" | "esquerda" | "direita", Range>;
  ticks: number;
  gyro: number;
  imu?: ImuData | null;
  imu_cal?: ImuCalState;
  encoder_cal?: EncoderCalState;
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
  distance_cm?: number | null;
  odometer_ticks?: number | null;
  cm_por_pulso?: number | null;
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
  private distanceCm = 0;
  private ticksOrigin = 0;
  private linearImpulse = 0;
  private turnImpulse = 0;
  private calActive = false;
  private calMode: "completo" | "rapido" = "completo";
  private calStage: ImuCalState["etapa"] = "inativa";
  private calProgress = 0;
  private calInstruction = "";
  private calAngle = 0;
  private calDone = true;
  private straightHold = true;
  private encCalActive = false;
  private encCalStage: EncoderCalState["etapa"] = "inativa";
  private encCalProgress = 0;
  private encCalInstruction = "";
  private encCalD0: number | null = null;
  private encCalDNow: number | null = null;
  private encCalD1: number | null = null;
  private encCalDelta: number | null = null;
  private encCalPulses = 0;
  private encCalScale = 1.25;
  private encCalTicks0 = 0;
  private encCalStepsLeft = 0;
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
    this.distanceCm += 15;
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
    if (this.calActive) {
      if (this.calStage === "repouso") {
        this.calProgress = Math.min(100, this.calProgress + 25);
        if (this.calProgress >= 100) {
          if (this.calMode === "rapido") {
            this.calActive = false;
            this.calStage = "concluida";
            this.calDone = true;
            this.calInstruction = "Zero do sensor calibrado e salvo com sucesso!";
          } else {
            this.calStage = "girar_esquerda";
            this.calProgress = 0;
            this.calAngle = 0;
            this.calInstruction =
              "Passo 2/2: Gire o AGV ~90° para a ESQUERDA (anti-horário visto de cima) e pare.";
          }
        }
      } else if (this.calStage === "girar_esquerda") {
        this.calAngle = Math.min(90, this.calAngle + 30);
        this.calProgress = Math.min(100, Math.round((this.calAngle / 90) * 100));
        if (this.calAngle >= 90) {
          this.calActive = false;
          this.calStage = "concluida";
          this.calDone = true;
          this.calInstruction = "Calibração concluída! Eixo Z (sinal +1, 90° lidos) salvo.";
        }
      }
    }
    if (this.encCalActive) {
      if (this.encCalStage === "medindo_inicio") {
        const front = this.range(this.heading);
        this.encCalD0 = front ?? 90;
        this.encCalDNow = this.encCalD0;
        this.encCalStage = "movendo";
        this.encCalProgress = 25;
        this.encCalStepsLeft = 3;
        this.encCalInstruction = `d₀ = ${this.encCalD0.toFixed(1)} cm. Avançando reto...`;
        return;
      }
      if (this.encCalStage === "movendo") {
        const nextCell = step(this.pos, dirs[this.heading]);
        if (this.encCalStepsLeft > 0 && !wall(nextCell)) {
          this.move(1);
          this.encCalStepsLeft -= 1;
          const front = this.range(this.heading);
          this.encCalDNow = front ?? Math.max(24, (this.encCalDNow ?? 60) - 15);
          this.encCalPulses = Math.max(0, this.ticks - this.encCalTicks0);
          this.encCalDelta = Number((this.encCalPulses * 1.25).toFixed(1));
          this.encCalProgress = Math.min(82, 25 + (3 - this.encCalStepsLeft) * 19);
          this.encCalInstruction = `Avançando reto: ${this.encCalDelta.toFixed(1)} cm percorridos · ${this.encCalPulses} pulsos...`;
          return;
        }
        this.encCalStage = "medindo_fim";
        this.encCalProgress = 90;
        this.encCalInstruction = "Parando e medindo distância final (d₁)...";
        return;
      }
      if (this.encCalStage === "medindo_fim") {
        this.encCalPulses = Math.max(12, this.ticks - this.encCalTicks0);
        this.encCalDelta = Number((this.encCalPulses * 1.25).toFixed(1));
        this.encCalD1 = Number(
          Math.max(20, (this.encCalD0 ?? 75) - this.encCalDelta).toFixed(1),
        );
        this.encCalDNow = this.encCalD1;
        this.encCalScale = 1.25;
        this.encCalActive = false;
        this.encCalStage = "concluida";
        this.encCalProgress = 100;
        this.encCalInstruction = `Calibração salva! ${this.encCalDelta.toFixed(1)} cm ÷ ${this.encCalPulses} pulsos = 1.250 cm/pulso.`;
        return;
      }
    }
    if (this.mode !== "missao") return;
    if (this.phase === "explorando") {
      if (this.seen) {
        this.phase = "align";
        return;
      }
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
      return;
    }
    if (this.phase === "align") {
      if (this.approach()) {
        this.phase = "coletando";
        return;
      }
      if (
        Math.abs(this.pos[0] - this.target[0]) +
          Math.abs(this.pos[1] - this.target[1]) ===
        1
      ) {
        this.orient(this.target);
        return;
      }
      const dest = this.route(
        (p) =>
          Math.abs(p[0] - this.target[0]) + Math.abs(p[1] - this.target[1]) ===
          1,
      );
      if (!dest) {
        this.phase = "bloqueada";
        return;
      }
      if (this.orient(dest)) this.move(1);
      return;
    }
    if (this.phase === "coletando") {
      this.holding = true;
      this.claw = "fechada";
      this.walls.delete(key(this.target));
      this.phase = "return";
      return;
    }
    if (this.phase === "return") {
      if (this.pos[0] === 0 && this.pos[1] === 0) {
        this.phase = "soltando";
        return;
      }
      const dest = this.route((p) => p[0] === 0 && p[1] === 0);
      if (!dest) {
        this.phase = "bloqueada";
        return;
      }
      if (this.orient(dest)) this.move(1);
      return;
    }
    if (this.phase === "soltando") {
      this.holding = false;
      this.claw = "aberta";
      this.target = [0, 0];
      this.phase = "done";
      return;
    }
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
      this.claw = "aberta";
      this.holding = false;
      this.target = [5, 3];
      this.free = new Set([key(this.pos)]);
      this.walls.clear();
      this.scanned.clear();
      this.visited = new Set([key(this.pos)]);
      this.path = [[...this.pos]];
      this.distanceCm = 0;
      this.ticksOrigin = this.ticks;
      this.seen = false;
      this.phase = "explorando";
      return;
    }
    if (cmd === "stop") {
      if (
        ["explorando", "align", "coletando", "return", "soltando"].includes(
          this.phase,
        )
      ) {
        this.phase = "cancelada";
      }
      if (this.calActive) {
        this.calActive = false;
        this.calStage = "inativa";
        this.calProgress = 0;
        this.calInstruction = "";
      }
      if (this.encCalActive) {
        this.encCalActive = false;
        this.encCalStage = "inativa";
        this.encCalProgress = 0;
        this.encCalInstruction = "Calibração do encoder cancelada.";
      }
      this.power = [0, 0];
      return;
    }
    if (cmd === "imu_reto_on" || cmd === "imu_reto_off") {
      this.straightHold = cmd === "imu_reto_on";
      return;
    }
    if (cmd === "calibrar_encoder_cancelar") {
      this.encCalActive = false;
      this.encCalStage = "inativa";
      this.encCalProgress = 0;
      this.encCalInstruction = "";
      return;
    }
    if (cmd === "calibrar_encoder") {
      this.mode = "manual";
      this.claw = "aberta";
      this.encCalActive = true;
      this.encCalStage = "medindo_inicio";
      this.encCalProgress = 12;
      this.encCalD0 = null;
      this.encCalDNow = null;
      this.encCalD1 = null;
      this.encCalDelta = 0;
      this.encCalPulses = 0;
      this.encCalTicks0 = this.ticks;
      this.encCalInstruction = "Medindo distância inicial (d₀) pelo ultrassom frontal...";
      return;
    }
    if (cmd === "calibrar_imu_cancelar") {
      this.calActive = false;
      this.calStage = "inativa";
      this.calProgress = 0;
      this.calInstruction = "";
      return;
    }
    if (cmd === "calibrar_imu" || cmd === "calibrar_imu_rapido") {
      this.calActive = true;
      this.calMode = cmd === "calibrar_imu_rapido" ? "rapido" : "completo";
      this.calStage = "repouso";
      this.calProgress = 0;
      this.calAngle = 0;
      this.calInstruction =
        this.calMode === "rapido"
          ? "Mantenha o AGV imóvel em superfície plana por 2 segundos..."
          : "Passo 1/2: Deixe o AGV imóvel em superfície plana e não toque nele.";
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
      imu_cal: {
        ativa: this.calActive,
        modo: this.calMode,
        etapa: this.calStage,
        progresso: this.calProgress,
        instrucao: this.calInstruction,
        angulo_detectado: this.calAngle,
        calibrado: this.calDone,
        eixo_giro: 2,
        sinal_giro: 1,
        estabilizar_reto: this.straightHold,
        rumo_alvo: null,
      },
      encoder_cal: {
        ativa: this.encCalActive,
        etapa: this.encCalStage,
        progresso: this.encCalProgress,
        instrucao: this.encCalInstruction,
        d0_cm: this.encCalD0,
        d_atual_cm: this.encCalDNow,
        d1_cm: this.encCalD1,
        variacao_cm: this.encCalDelta,
        pulsos: this.encCalPulses,
        cm_por_pulso: this.encCalScale,
      },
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
      distance_cm: Number(this.distanceCm.toFixed(1)),
      odometer_ticks: Math.max(0, this.ticks - this.ticksOrigin),
      cm_por_pulso: 1.25,
      power: {
        esquerda: this.power[0],
        direita: this.power[1],
        nominal: 35,
      },
    };
  }
}
