/* Interactive, procedural concept model of AgilV. Distances are model units. */
(() => {
  "use strict";
  const TAU = Math.PI * 2;
  const add = (a, b) => a.map((v, i) => v + b[i]);
  const sub = (a, b) => a.map((v, i) => v - b[i]);
  const mul = (v, k) => v.map((a) => a * k);
  const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
  const cross = (a, b) => [
    a[1] * b[2] - a[2] * b[1],
    a[2] * b[0] - a[0] * b[2],
    a[0] * b[1] - a[1] * b[0],
  ];
  const unit = (v) => mul(v, 1 / (Math.hypot(...v) || 1));
  const clamp = (v, low, high) => Math.max(low, Math.min(high, v));
  const X = [1, 0, 0],
    Y = [0, 1, 0],
    Z = [0, 0, 1];
  const materials = {
    alloy: [0.62, 0.9],
    bright: [0.81, 0.96],
    satin: [0.4, 0.77],
    graphite: [0.23, 0.64],
    anodized: [0.135, 0.73],
    carbon: [0.115, 0.31],
    rubber: [0.076, 0.075],
    tread: [0.143, 0.13],
    cavity: [0.048, 0.13],
    pcb: [0.19, 0.44],
    lens: [0.088, 0.99],
    ceramic: [0.52, 0.31],
  };

  function buildModel() {
    const groups = [];
    let current;
    function group(offset) {
      current = { offset, data: [] };
      groups.push(current);
    }
    function tri(a, b, c, normal, mat, na = normal, nb = normal, nc = normal) {
      const values = materials[mat];
      for (const [point, n] of [
        [a, na],
        [b, nb],
        [c, nc],
      ])
        current.data.push(...point, ...n, ...values);
    }
    function quad(a, b, c, d, normal, mat) {
      tri(a, b, c, normal, mat);
      tri(a, c, d, normal, mat);
    }
    function orientedBox(center, dimensions, axes, mat) {
      const axesHalf = axes.map((axis, i) => mul(axis, dimensions[i] / 2));
      for (let i = 0; i < 3; i++) {
        const j = (i + 1) % 3,
          k = (i + 2) % 3;
        for (const side of [-1, 1]) {
          const faceCenter = add(center, mul(axesHalf[i], side));
          const pts = [
            [-1, -1],
            [1, -1],
            [1, 1],
            [-1, 1],
          ].map(([u, v]) =>
            add(add(faceCenter, mul(axesHalf[j], u)), mul(axesHalf[k], v)),
          );
          quad(...pts, mul(axes[i], side), mat);
        }
      }
    }
    function box(x, y, z, w, h, d, mat) {
      orientedBox([x, y, z], [w, h, d], [X, Y, Z], mat);
    }
    function cylinder(a, b, r, mat, n = 24, r2 = r) {
      const axis = unit(sub(b, a));
      const u = unit(cross(axis, Math.abs(axis[1]) > 0.9 ? X : Y)),
        v = cross(axis, u);
      for (let i = 0; i < n; i++) {
        const radial = (t) => add(mul(u, Math.cos(t)), mul(v, Math.sin(t)));
        const n0 = radial((i * TAU) / n),
          n1 = radial(((i + 1) * TAU) / n);
        const p = add(a, mul(n0, r)),
          q = add(a, mul(n1, r));
        const s = add(b, mul(n0, r2)),
          t = add(b, mul(n1, r2));
        tri(p, q, t, n0, mat, n0, n1, n1);
        tri(p, t, s, n0, mat, n0, n1, n0);
        tri(a, q, p, mul(axis, -1), mat);
        tri(b, s, t, axis, mat);
      }
    }
    function pin(x, y, z, h, r, mat = "bright", n = 12) {
      cylinder([x, y, z], [x, y + h, z], r, mat, n);
    }
    function beam(a, b, w, h, mat) {
      const along = unit(sub(b, a)),
        side = unit(cross(Y, along)),
        up = cross(along, side);
      orientedBox(
        mul(add(a, b), 0.5),
        [w, h, Math.hypot(...sub(b, a))],
        [side, up, along],
        mat,
      );
    }
    function deck(footprint, y, h, mat) {
      const cx = footprint.reduce((s, p) => s + p[0], 0) / footprint.length;
      const cz = footprint.reduce((s, p) => s + p[1], 0) / footprint.length;
      const center = [cx, y + h, cz];
      footprint.forEach(([x, z], i) => {
        const [xn, zn] = footprint[(i + 1) % footprint.length];
        const a = [x, y, z],
          b = [xn, y, zn],
          c = [xn, y + h, zn],
          d = [x, y + h, z];
        let n = unit(cross(sub(b, a), Y));
        if (dot(n, [(x + xn) / 2 - cx, 0, (z + zn) / 2 - cz]) < 0)
          n = mul(n, -1);
        quad(a, b, c, d, n, mat);
        tri(center, d, c, Y, mat);
        tri([cx, y, cz], a, b, [0, -1, 0], mat);
      });
    }
    function panel(x, z, w, d, clip, y, h, mat) {
      const hw = w / 2,
        hd = d / 2,
        c = clip;
      deck(
        [
          [-hw + c, -hd],
          [hw - c, -hd],
          [hw, -hd + c],
          [hw, hd - c],
          [hw - c, hd],
          [-hw + c, hd],
          [-hw, hd - c],
          [-hw, -hd + c],
        ].map(([dx, dz]) => [x + dx, z + dz]),
        y,
        h,
        mat,
      );
    }
    function fastener(x, y, z, r = 0.035) {
      pin(x, y, z, 0.014, r, "satin", 12);
      pin(x, y + 0.014, z, 0.004, r * 0.48, "cavity", 6);
    }
    // Two continuous belts. Each tooth is tangent to the running surface.
    const trackRadius = 0.43,
      trackHalf = 1.03,
      midY = 0.46;
    const straight = 2 * trackHalf,
      arc = Math.PI * trackRadius,
      loop = 2 * (straight + arc);
    function trackPath(distance, radius) {
      let s = ((distance % loop) + loop) % loop,
        angle = 0,
        z = 0;
      if (s < straight) z = -trackHalf + s;
      else if ((s -= straight) < arc) {
        angle = s / trackRadius;
        z = trackHalf + Math.sin(angle) * radius;
      } else if ((s -= arc) < straight) {
        angle = Math.PI;
        z = trackHalf - s;
      } else {
        angle = Math.PI + (s - straight) / trackRadius;
        z = -trackHalf + Math.sin(angle) * radius;
      }
      return {
        y: midY + Math.cos(angle) * radius,
        z,
        out: [0, Math.cos(angle), Math.sin(angle)],
        tangent: [0, -Math.sin(angle), Math.cos(angle)],
      };
    }
    for (const side of [-1, 1]) {
      group([side * 0.53, 0, 0]);
      const x = side * 1.01,
        hw = 0.205;
      const point = (p, dx) => [x + dx, p.y, p.z];
      for (let i = 0; i < 72; i++) {
        const t = (i * loop) / 72,
          next = ((i + 1) * loop) / 72;
        const p = trackPath(t, trackRadius),
          q = trackPath(next, trackRadius);
        const a = trackPath(t, trackRadius - 0.095),
          b = trackPath(next, trackRadius - 0.095);
        quad(
          point(p, -hw),
          point(p, hw),
          point(q, hw),
          point(q, -hw),
          p.out,
          "rubber",
        );
        for (const sign of [-1, 1])
          quad(
            point(p, hw * sign),
            point(q, hw * sign),
            point(b, hw * sign),
            point(a, hw * sign),
            mul(X, sign),
            "tread",
          );
      }
      for (let i = 0; i < 46; i++) {
        const p = trackPath((i * loop) / 46, trackRadius + 0.015);
        orientedBox(
          point(p, 0),
          [0.43, 0.041, 0.096],
          [X, p.out, p.tangent],
          "tread",
        );
        const ridge = add(point(p, 0), mul(p.out, 0.023));
        orientedBox(
          ridge,
          [0.405, 0.008, 0.019],
          [X, p.out, p.tangent],
          "graphite",
        );
      }
      const outer = x + side * 0.201;
      const disk = (z, y, depth, r, mat, offset = 0, n = 28) => {
        cylinder(
          [outer + side * offset, y, z],
          [outer + side * (offset + depth), y, z],
          r,
          mat,
          n,
        );
      };
      for (const z of [-trackHalf, trackHalf, -0.5, 0, 0.5]) {
        const end = Math.abs(z) > 0.7;
        const r = end ? 0.347 : 0.227,
          y = end ? midY : 0.333;
        cylinder([x - 0.16, y, z], [x + 0.16, y, z], r, "rubber", 36);
        disk(z, y, 0.029, r * 0.95, "graphite", -0.075);
        disk(z, y, 0.025, r * 0.82, "satin", -0.047);
        disk(z, y, 0.014, r * 0.7, "anodized", -0.022);
        for (let h = 0; h < (end ? 7 : 5); h++) {
          const t = (TAU * h) / (end ? 7 : 5);
          disk(
            z + Math.cos(t) * r * 0.5,
            y + Math.sin(t) * r * 0.5,
            0.009,
            r * 0.135,
            "cavity",
            -0.006,
            10,
          );
        }
        disk(z, y, 0.024, r * 0.31, "alloy", 0.002);
        disk(z, y, 0.012, r * 0.155, "graphite", 0.026, 6);
      }
      beam(
        [x + side * 0.055, 0.58, -0.82],
        [x + side * 0.055, 0.58, 0.82],
        0.115,
        0.1,
        "graphite",
      );
    }

    group([0, 0.1, 0]);
    panel(0, -0.06, 1.76, 2.66, 0.2, 0.3, 0.28, "anodized");
    panel(0, -0.05, 1.71, 2.56, 0.16, 0.58, 0.1, "satin");
    for (const side of [-1, 1]) {
      for (const z of [-1.0, -0.44, 0.38, 0.99])
        pin(side * 0.68, 0.64, z, 0.28, 0.057, "bright", 14);
      beam(
        [side * 0.76, 0.67, -1.12],
        [side * 0.76, 0.67, 1.13],
        0.095,
        0.1,
        "carbon",
      );
      for (const z of [-0.93, 0.94])
        cylinder(
          [side * 0.6, 0.48, z],
          [side * 1.07, 0.48, z],
          0.095,
          "anodized",
          14,
        );
    }
    panel(0, -0.78, 1.17, 0.66, 0.06, 0.66, 0.19, "rubber");

    group([0, 0.61, -0.02]);
    panel(0, -0.06, 1.86, 2.7, 0.19, 0.88, 0.064, "alloy");
    panel(0, -0.065, 1.82, 2.65, 0.19, 0.944, 0.027, "graphite");
    // Machined side guards, stepped cover, countersunk assembly screws.
    for (const side of [-1, 1]) {
      panel(side * 0.972, -0.055, 0.43, 2.43, 0.095, 0.94, 0.052, "satin");
      panel(side * 0.974, -0.055, 0.37, 2.33, 0.084, 0.992, 0.019, "graphite");
      for (const z of [-1.03, -0.35, 0.37, 1.0])
        fastener(side * 1.04, 1.012, z, 0.027);
    }
    panel(-0.14, -0.8, 1.31, 0.8, 0.1, 0.973, 0.12, "satin");
    panel(-0.14, -0.8, 1.27, 0.77, 0.1, 1.093, 0.028, "alloy");
    for (let i = 0; i < 9; i++)
      box(-0.51 + i * 0.091, 1.123, -0.82, 0.027, 0.007, 0.47, "cavity");
    for (const side of [-1, 1])
      for (const z of [-1.16, 1.09]) fastener(side * 0.73, 0.975, z);
    const lettering = [
      [
        [
          [0, 1],
          [0.44, 0],
          [0.88, 1],
        ],
        [
          [0.2, 0.6],
          [0.68, 0.6],
        ],
      ],
      [
        [
          [0.85, 0.06],
          [0.22, 0],
          [0, 0.21],
          [0, 0.78],
          [0.2, 1],
          [0.84, 1],
          [0.84, 0.55],
          [0.48, 0.55],
        ],
      ],
      [
        [
          [0.16, 0],
          [0.16, 1],
        ],
      ],
      [
        [
          [0, 0],
          [0, 1],
          [0.74, 1],
        ],
      ],
      [
        [
          [0, 0],
          [0.43, 1],
          [0.87, 0],
        ],
      ],
    ];
    let origin = 0.26;
    for (const [index, glyph] of lettering.entries()) {
      for (const path of glyph)
        for (let i = 1; i < path.length; i++) {
          const point = ([x, z]) => [
            origin + x * 0.105,
            0.973,
            0.76 + z * 0.16,
          ];
          beam(point(path[i - 1]), point(path[i]), 0.011, 0.004, "alloy");
        }
      origin += index === 2 ? 0.047 : 0.116;
    }

    group([0, 1.12, -0.03]);
    // Pi mezzanine, paired USB stacks, Ethernet jack, header pins and cooling fins.
    for (const x of [-0.62, 0.04])
      for (const z of [-0.27, 0.58])
        pin(x, 0.965, z, 0.12, 0.034, "bright", 10);
    panel(-0.29, 0.15, 0.84, 1.04, 0.05, 1.075, 0.039, "pcb");
    box(-0.31, 1.135, 0.13, 0.36, 0.051, 0.36, "cavity");
    box(-0.31, 1.177, 0.13, 0.33, 0.034, 0.33, "satin");
    for (let i = 0; i < 7; i++)
      box(-0.45 + i * 0.047, 1.215, 0.13, 0.018, 0.069, 0.32, "alloy");
    for (const x of [-0.54, -0.32, -0.045]) {
      const ethernet = x > -0.2,
        w = ethernet ? 0.224 : 0.188;
      box(x, 1.188, 0.575, w, 0.15, 0.23, "alloy");
      box(x, 1.186, 0.692, w * 0.81, 0.11, 0.008, "cavity");
      if (!ethernet) box(x, 1.184, 0.7, w * 0.76, 0.012, 0.012, "satin");
    }
    box(-0.639, 1.138, 0.06, 0.085, 0.052, 0.6, "cavity");
    for (let i = 0; i < 12; i++)
      for (const x of [-0.66, -0.618])
        pin(x, 1.16, -0.203 + i * 0.045, 0.048, 0.009, "alloy", 6);
    for (const p of [
      [-0.09, -0.19],
      [-0.49, -0.22],
      [-0.09, 0.3],
    ])
      box(p[0], 1.128, p[1], 0.1, 0.027, 0.076, "anodized");
    for (const x of [-0.62, 0.04])
      for (const z of [-0.27, 0.5]) fastener(x, 1.115, z, 0.021);
    // Driver board with a tall, ribbed L298N heatsink.
    panel(0.47, -0.1, 0.48, 0.71, 0.03, 1.02, 0.036, "pcb");
    box(0.47, 1.215, -0.16, 0.37, 0.32, 0.22, "anodized");
    for (let i = 0; i < 6; i++) {
      box(0.33 + i * 0.055, 1.21, -0.22, 0.023, 0.36, 0.18, "graphite");
      box(0.33 + i * 0.055, 1.391, -0.22, 0.018, 0.003, 0.177, "satin");
    }
    for (const z of [-0.38, 0.18]) {
      box(0.47, 1.11, z, 0.33, 0.11, 0.085, "satin");
      for (let i = 0; i < 3; i++) fastener(0.37 + i * 0.1, 1.165, z, 0.02);
    }
    const wire = (points, r, mat) =>
      points.slice(1).forEach((p, i) => cylinder(points[i], p, r, mat, 8));
    for (let i = 0; i < 3; i++) {
      const t = i * 0.034;
      wire(
        [
          [0.22 + t, 1.1, 0.19],
          [0.24 + t, 1.22, 0.29],
          [0.21 + t, 1.26, 0.42],
          [0.13 + t, 1.18, 0.46],
          [0.05 + t, 1.13, 0.43],
        ],
        0.014,
        "rubber",
      );
    }

    group([0, 0.94, 0.11]);
    // Raised camera on an inclined bracket. Stepped metal lens with recessed glass.
    for (const x of [-0.24, 0.24])
      beam([x, 0.968, 0.9], [x, 1.43, 0.77], 0.075, 0.07, "satin");
    box(0, 1.39, 0.76, 0.61, 0.32, 0.19, "anodized");
    panel(0, 0.763, 0.65, 0.253, 0.038, 1.544, 0.031, "alloy");
    box(0, 1.395, 0.868, 0.54, 0.248, 0.022, "graphite");
    const lens = (z, d, r, m) =>
      cylinder([0, 1.404, z], [0, 1.404, z + d], r, m, 36);
    lens(0.882, 0.051, 0.12, "satin");
    lens(0.933, 0.036, 0.105, "cavity");
    lens(0.969, 0.015, 0.087, "alloy");
    lens(0.984, 0.004, 0.073, "lens");
    lens(0.989, 0.003, 0.04, "cavity");
    for (const x of [-0.23, 0.23])
      for (const y of [1.3, 1.48])
        cylinder([x, y, 0.878], [x, y, 0.889], 0.017, "alloy", 10);

    // HC-SR04 faces have two metal cans, a rolled lip and a dark grille.
    function sonar(center, forward) {
      const right = unit(cross(Y, forward));
      const pos = (dx, dy, dz) =>
        add(center, add(mul(right, dx), add(mul(Y, dy), mul(forward, dz))));
      orientedBox(center, [0.49, 0.211, 0.036], [right, Y, forward], "pcb");
      for (const dx of [-0.143, 0.143]) {
        cylinder(pos(dx, 0, 0.016), pos(dx, 0, 0.104), 0.089, "alloy", 26);
        cylinder(pos(dx, 0, 0.104), pos(dx, 0, 0.109), 0.072, "cavity", 26);
        cylinder(pos(dx, 0, 0.109), pos(dx, 0, 0.112), 0.045, "graphite", 20);
        for (let i = 0; i < 7; i++) {
          const angle = (i * TAU) / 7;
          cylinder(
            pos(dx + 0.047 * Math.cos(angle), 0.047 * Math.sin(angle), 0.111),
            pos(dx + 0.047 * Math.cos(angle), 0.047 * Math.sin(angle), 0.114),
            0.009,
            "rubber",
            6,
          );
        }
      }
    }
    group([0, 0.42, 0]);
    for (const side of [-1, 1]) sonar([side * 0.86, 0.775, 0.14], mul(X, side));
    group([0, 0.06, 0.76]);
    panel(0, 1.324, 1.14, 0.38, 0.07, 0.39, 0.1, "satin");
    sonar([0, 0.505, 1.509], Z);
    for (const side of [-1, 1]) {
      const pivot = [side * 0.48, 0.55, 1.32],
        elbow = [side * 0.67, 0.51, 1.72],
        tip = [side * 0.5, 0.49, 2.16];
      box(side * 0.48, 0.6, 1.246, 0.264, 0.25, 0.356, "graphite");
      cylinder(
        [side * 0.48, 0.717, 1.32],
        [side * 0.48, 0.748, 1.32],
        0.084,
        "satin",
        22,
      );
      fastener(side * 0.48, 0.748, 1.32, 0.043);
      beam(pivot, elbow, 0.148, 0.095, "alloy");
      beam(elbow, tip, 0.127, 0.108, "satin");
      beam(tip, [side * 0.37, 0.505, 2.2], 0.12, 0.116, "alloy");
      beam(
        [side * 0.524, 0.525, 1.97],
        [side * 0.421, 0.522, 2.185],
        0.055,
        0.133,
        "rubber",
      );
      fastener(elbow[0], 0.565, elbow[2], 0.034);
    }
    return groups.map((g) => ({ ...g, data: new Float32Array(g.data) }));
  }

  const vertex = `
    precision highp float;
    attribute vec3 position;
    attribute vec3 normal;
    attribute vec2 finish;
    uniform vec3 rightDir, upDir, eyeDir, offset, focus;
    uniform vec2 scale;
    varying vec3 n, pos;
    varying vec2 surface;
    varying mediump vec3 eye;
    void main(){
      vec3 p=position+offset-focus;
      gl_Position=vec4(dot(p,rightDir)*scale.x,dot(p,upDir)*scale.y,-dot(p,eyeDir)*.095,1.);
      n=normal; pos=position; surface=finish; eye=eyeDir;
    }`;
  const fragment = `
    precision mediump float;
    varying vec3 n,pos;
    varying vec2 surface;
    varying mediump vec3 eye;
    void main(){
      vec3 N=normalize(n), R=reflect(-normalize(eye*5.8-pos),N);
      float diffuse=.29+.68*max(dot(N,normalize(vec3(-.47,.89,.61))),0.)
                        +.45*max(dot(N,normalize(vec3(.68,.45,-.69))),0.);
      float studio=pow(max(dot(R,normalize(vec3(-.25,.83,.54))),0.),15.)
                  +.85*pow(max(dot(R,normalize(vec3(.76,.67,-.1))),0.),27.);
      float rim=pow(1.-abs(dot(N,eye)),3.);
      float ambient=.82+.18*clamp(pos.y,0.,1.);
      float grazing=pow(max(dot(R,normalize(vec3(-.72,.40,-.57))),0.),9.);
      float value=(surface.x*diffuse+(studio+.48*grazing)*(.08+.46*surface.y)+rim*.16*surface.y)*ambient;
      gl_FragColor=vec4(vec3(clamp(value,.015,.96)),1.);
    }`;

  function renderWithThree(canvas, model) {
    const T = window.THREE;
    if (!T || !T.RawShaderMaterial) return null;
    let renderer;
    try {
      renderer = new T.WebGLRenderer({
        canvas,
        alpha: true,
        antialias: true,
        powerPreference: "low-power",
      });
    } catch {
      return null;
    }
    let shaderError = false;
    renderer.debug.onShaderError = () => {
      shaderError = true;
    };
    const scene = new T.Scene(),
      camera = new T.Camera();
    const parts = model.map((g) => {
      const buffer = new T.InterleavedBuffer(g.data, 8);
      const geom = new T.BufferGeometry();
      for (const [name, size, start] of [
        ["position", 3, 0],
        ["normal", 3, 3],
        ["finish", 2, 6],
      ]) {
        geom.setAttribute(
          name,
          new T.InterleavedBufferAttribute(buffer, size, start),
        );
      }
      const uniforms = {};
      for (const key of ["rightDir", "upDir", "eyeDir", "offset", "focus"])
        uniforms[key] = { value: new T.Vector3() };
      uniforms.scale = { value: new T.Vector2() };
      const shaders = T.GLSL3
        ? {
            glslVersion: T.GLSL3,
            vertexShader: vertex
              .replaceAll("attribute ", "in ")
              .replaceAll("varying ", "out "),
            fragmentShader: fragment
              .replaceAll("varying ", "in ")
              .replace("void main()", "out vec4 pixel; void main()")
              .replace("gl_FragColor", "pixel"),
          }
        : { vertexShader: vertex, fragmentShader: fragment };
      const mat = new T.RawShaderMaterial({
        ...shaders,
        uniforms,
        side: T.DoubleSide,
      });
      const mesh = new T.Mesh(geom, mat);
      mesh.frustumCulled = false;
      scene.add(mesh);
      return { geom, mat, uniforms, g };
    });
    renderer.compile(scene, camera);
    if (shaderError) {
      for (const p of parts) {
        p.geom.dispose();
        p.mat.dispose();
      }
      renderer.dispose();
      return null;
    }
    return {
      draw(f) {
        if (canvas.width !== f.w || canvas.height !== f.h)
          renderer.setSize(f.w, f.h, false);
        for (const { uniforms: u, g } of parts) {
          u.rightDir.value.fromArray(f.right);
          u.upDir.value.fromArray(f.up);
          u.eyeDir.value.fromArray(f.eye);
          u.scale.value.fromArray(f.scale);
          u.focus.value.fromArray(f.focus);
          u.offset.value.fromArray(mul(g.offset, f.ex));
        }
        renderer.render(scene, camera);
      },
      destroy() {
        for (const p of parts) {
          p.geom.dispose();
          p.mat.dispose();
        }
        renderer.dispose();
      },
    };
  }

  function renderWithGL(canvas, model) {
    const gl = canvas.getContext("webgl", {
      alpha: true,
      antialias: true,
      powerPreference: "low-power",
    });
    if (!gl) return null;
    const program = gl.createProgram();
    for (const [type, source] of [
      [gl.VERTEX_SHADER, vertex],
      [gl.FRAGMENT_SHADER, fragment],
    ]) {
      const shader = gl.createShader(type);
      gl.shaderSource(shader, source);
      gl.compileShader(shader);
      if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS))
        throw Error(gl.getShaderInfoLog(shader));
      gl.attachShader(program, shader);
      gl.deleteShader(shader);
    }
    gl.linkProgram(program);
    if (!gl.getProgramParameter(program, gl.LINK_STATUS))
      throw Error(gl.getProgramInfoLog(program));
    gl.useProgram(program);
    gl.enable(gl.DEPTH_TEST);
    gl.clearColor(0, 0, 0, 0);
    const locations = {};
    for (const key of [
      "rightDir",
      "upDir",
      "eyeDir",
      "scale",
      "focus",
      "offset",
    ])
      locations[key] = gl.getUniformLocation(program, key);
    const attrs = [
      ["position", 3, 0],
      ["normal", 3, 12],
      ["finish", 2, 24],
    ].map(([name, size, offset]) => {
      const loc = gl.getAttribLocation(program, name);
      gl.enableVertexAttribArray(loc);
      return [loc, size, offset];
    });
    const buffers = model.map((g) => {
      const buffer = gl.createBuffer();
      gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
      gl.bufferData(gl.ARRAY_BUFFER, g.data, gl.STATIC_DRAW);
      return buffer;
    });
    return {
      draw(f) {
        if (canvas.width !== f.w || canvas.height !== f.h) {
          canvas.width = f.w;
          canvas.height = f.h;
        }
        gl.viewport(0, 0, f.w, f.h);
        gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
        gl.uniform3fv(locations.rightDir, f.right);
        gl.uniform3fv(locations.upDir, f.up);
        gl.uniform3fv(locations.eyeDir, f.eye);
        gl.uniform3fv(locations.focus, f.focus);
        gl.uniform2fv(locations.scale, f.scale);
        model.forEach((g, i) => {
          gl.uniform3fv(locations.offset, mul(g.offset, f.ex));
          gl.bindBuffer(gl.ARRAY_BUFFER, buffers[i]);
          for (const [loc, size, offset] of attrs)
            gl.vertexAttribPointer(loc, size, gl.FLOAT, false, 32, offset);
          gl.drawArrays(gl.TRIANGLES, 0, g.data.length / 8);
        });
      },
      destroy() {
        buffers.forEach((b) => gl.deleteBuffer(b));
        gl.deleteProgram(program);
      },
    };
  }

  function renderWithCanvas(canvas, model) {
    const ctx = canvas.getContext("2d");
    if (!ctx) return null;
    const light = unit([-0.47, 0.89, 0.61]),
      fill = unit([0.68, 0.45, -0.69]);
    const softbox = unit([-0.25, 0.83, 0.54]),
      strip = unit([0.76, 0.67, -0.1]);
    let frame, depth;
    return {
      maxWidth: 900,
      draw(f) {
        if (canvas.width !== f.w || canvas.height !== f.h) {
          canvas.width = f.w;
          canvas.height = f.h;
        }
        if (!frame || frame.width !== f.w || frame.height !== f.h) {
          frame = ctx.createImageData(f.w, f.h);
          depth = new Float32Array(f.w * f.h);
        }
        frame.data.fill(0);
        depth.fill(-Infinity);
        for (const g of model) {
          const a = g.data,
            offset = sub(mul(g.offset, f.ex), f.focus);
          for (let k = 0; k < a.length; k += 24) {
            const n = [a[k + 3], a[k + 4], a[k + 5]],
              facing = dot(n, f.eye);
            if (facing < -0.03) continue;
            const pts = [];
            for (let v = k; v < k + 24; v += 8) {
              const p = [
                a[v] + offset[0],
                a[v + 1] + offset[1],
                a[v + 2] + offset[2],
              ];
              pts.push([
                ((1 + dot(p, f.right) * f.scale[0]) * f.w) / 2,
                ((1 - dot(p, f.up) * f.scale[1]) * f.h) / 2,
                dot(p, f.eye),
              ]);
            }
            const [[x0, y0, z0], [x1, y1, z1], [x2, y2, z2]] = pts;
            const area = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2);
            if (Math.abs(area) < 0.05) continue;
            const r = sub(mul(n, 2 * facing), f.eye);
            const spec =
              Math.max(0, dot(r, softbox)) ** 15 +
              0.85 * Math.max(0, dot(r, strip)) ** 27;
            const shade =
              a[k + 6] *
                (0.29 +
                  0.68 * Math.max(0, dot(light, n)) +
                  0.45 * Math.max(0, dot(fill, n))) +
              (0.08 + 0.46 * a[k + 7]) * spec +
              0.16 * (1 - Math.max(0, facing)) ** 3 * a[k + 7];
            const c = Math.round(
              255 *
                clamp(
                  shade * (0.82 + 0.18 * clamp(a[k + 1], 0, 1)),
                  0.015,
                  0.96,
                ),
            );
            const xMin = Math.max(0, Math.floor(Math.min(x0, x1, x2))),
              xMax = Math.min(f.w - 1, Math.ceil(Math.max(x0, x1, x2)));
            const yMin = Math.max(0, Math.floor(Math.min(y0, y1, y2))),
              yMax = Math.min(f.h - 1, Math.ceil(Math.max(y0, y1, y2)));
            const dxA = (y1 - y2) / area,
              dyA = (x2 - x1) / area,
              dxB = (y2 - y0) / area,
              dyB = (x0 - x2) / area;
            // Depth-test each covered pixel. Long deck plates intersect the wheels in screen space.
            for (let y = yMin; y <= yMax; y++) {
              let wa = dxA * (xMin + 0.5 - x2) + dyA * (y + 0.5 - y2),
                wb = dxB * (xMin + 0.5 - x2) + dyB * (y + 0.5 - y2);
              for (let x = xMin; x <= xMax; x++, wa += dxA, wb += dxB) {
                const wc = 1 - wa - wb;
                if (wa < 0 || wb < 0 || wc < 0) continue;
                const z = wa * z0 + wb * z1 + wc * z2,
                  index = y * f.w + x;
                if (z <= depth[index]) continue;
                depth[index] = z;
                const pixel = index * 4;
                frame.data[pixel] =
                  frame.data[pixel + 1] =
                  frame.data[pixel + 2] =
                    c;
                frame.data[pixel + 3] = 255;
              }
            }
          }
        }
        ctx.putImageData(frame, 0, 0);
      },
      destroy() {},
    };
  }

  let geometry;
  function mount(element) {
    if (!geometry) geometry = buildModel();
    let canvas = document.createElement("canvas");
    let engine;
    for (const factory of [renderWithThree, renderWithGL, renderWithCanvas]) {
      try {
        engine = factory(canvas, geometry);
      } catch {
        engine = null;
      }
      if (engine) break;
      canvas = document.createElement("canvas");
    }
    if (!engine) return { progress() {}, explode() {}, destroy() {} };
    canvas.style.cssText =
      "display:block;width:100%;height:100%;touch-action:pan-y;cursor:grab;outline-offset:-5px;background:radial-gradient(ellipse 40% 8% at 52% 83%,rgba(0,0,0,.38),transparent)";
    canvas.tabIndex = 0;
    canvas.setAttribute("role", "group");
    canvas.setAttribute(
      "aria-label",
      document.documentElement.lang.startsWith("en")
        ? "3D robot. Drag or use the arrow keys to rotate."
        : "Robô em 3D. Arraste ou use as setas para girar.",
    );
    element.appendChild(canvas);
    const abort = new AbortController(),
      options = { signal: abort.signal };
    let yaw = 0.88,
      pitch = 0.4,
      progress = 0,
      ex = 0,
      raf = 0,
      drag = null;
    function draw() {
      raf = 0;
      const rect = element.getBoundingClientRect();
      if (!rect.width || !rect.height) return;
      const ratio = Math.min(
        window.devicePixelRatio || 1,
        2,
        (engine.maxWidth || 1500) / rect.width,
      );
      const w = Math.max(1, Math.round(rect.width * ratio)),
        h = Math.max(1, Math.round(rect.height * ratio));
      const a = yaw + progress * 1.23,
        b = clamp(pitch + progress * 0.14, 0.06, 1.25);
      const eye = [
        Math.sin(a) * Math.cos(b),
        Math.sin(b),
        Math.cos(a) * Math.cos(b),
      ];
      const right = unit(cross(Y, eye)),
        up = cross(eye, right);
      const pix = Math.min(w / (4.38 + ex * 1.02), h / (2.57 + ex * 1.05));
      engine.draw({
        w,
        h,
        eye,
        right,
        up,
        ex,
        focus: [0, 0.69 + 0.41 * ex, 0.22],
        scale: [(2 * pix) / w, (2 * pix) / h],
      });
    }
    function update() {
      if (!raf) raf = requestAnimationFrame(draw);
    }
    const observer = new ResizeObserver(update);
    observer.observe(element);
    canvas.addEventListener(
      "pointerdown",
      (e) => {
        if (e.button !== 0) return;
        drag = { x: e.clientX, y: e.clientY, yaw, pitch, id: e.pointerId };
        canvas.setPointerCapture(e.pointerId);
        canvas.style.cursor = "grabbing";
      },
      options,
    );
    canvas.addEventListener(
      "pointermove",
      (e) => {
        if (drag?.id !== e.pointerId) return;
        yaw = drag.yaw - (e.clientX - drag.x) * 0.011;
        pitch = clamp(drag.pitch + (e.clientY - drag.y) * 0.006, 0.06, 1.12);
        update();
      },
      options,
    );
    canvas.addEventListener(
      "lostpointercapture",
      () => {
        drag = null;
        canvas.style.cursor = "grab";
      },
      options,
    );
    canvas.addEventListener(
      "keydown",
      (e) => {
        const keys = {
          ArrowLeft: [-0.14, 0],
          ArrowRight: [0.14, 0],
          ArrowUp: [0, 0.08],
          ArrowDown: [0, -0.08],
        };
        const change = keys[e.key];
        if (!change) return;
        e.preventDefault();
        yaw += change[0];
        pitch = clamp(pitch + change[1], 0.06, 1.12);
        update();
      },
      options,
    );
    update();
    return {
      progress(n) {
        progress = clamp(Number(n) || 0, 0, 1);
        update();
      },
      explode(n) {
        ex = clamp(Number(n) || 0, 0, 1);
        update();
      },
      destroy() {
        abort.abort();
        observer.disconnect();
        cancelAnimationFrame(raf);
        engine.destroy();
        canvas.remove();
      },
    };
  }
  window.AgilvModel = { mount };
})();
