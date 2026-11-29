/* ReproCheck :: viz.js
   A hand-written 3D renderer, no libraries and no WebGL.
   An armillary sphere: twelve check nodes ride the equator, latitude and
   meridian rings give it depth, and a field of dust is the paper itself. */

(function () {
  const state = {
    canvas: null,
    ctx: null,
    dpr: 1,
    w: 0,
    h: 0,
    t: 0,
    mode: "idle",
    verdicts: [],
    progress: 0,
    mouse: { x: 0, y: 0, tx: 0, ty: 0 },
    cx: 0,
    cy: 0,
    scale: 220,
    narrow: false,
    running: false,
    reduced: false,
    nodes: [],
    dust: [],
    rings: [],
  };

  const COLORS = {
    idle: [217, 163, 74],
    pass: [126, 190, 152],
    partial: [217, 163, 74],
    fail: [214, 122, 126],
    na: [150, 158, 170],
  };

  const IVORY = [245, 242, 234];
  const BRASS = [217, 163, 74];
  const NODE_COUNT = 12;
  const R = 1.9;
  const CAM_Z = 7.6;

  function rgba(c, a) {
    return "rgba(" + c[0] + "," + c[1] + "," + c[2] + "," + a + ")";
  }

  function build() {
    state.nodes = [];
    for (let i = 0; i < NODE_COUNT; i++) {
      const angle = (i / NODE_COUNT) * Math.PI * 2;
      state.nodes.push({
        i,
        base: { x: Math.cos(angle) * R, y: 0, z: Math.sin(angle) * R },
        pulse: 0,
      });
    }

    // latitude rings + meridians, as closed point loops in world space
    state.rings = [];
    const SEG = 72;
    const lat = [-56, -28, 0, 28, 56];
    for (const deg of lat) {
      const phi = (deg * Math.PI) / 180;
      const r = Math.cos(phi) * R;
      const y = Math.sin(phi) * R;
      const loop = [];
      for (let s = 0; s <= SEG; s++) {
        const a = (s / SEG) * Math.PI * 2;
        loop.push({ x: Math.cos(a) * r, y, z: Math.sin(a) * r });
      }
      state.rings.push({ pts: loop, kind: deg === 0 ? "equator" : "lat" });
    }
    for (let m = 0; m < 5; m++) {
      const a = (m / 5) * Math.PI;
      const loop = [];
      for (let s = 0; s <= SEG; s++) {
        const th = (s / SEG) * Math.PI * 2;
        loop.push({
          x: Math.cos(th) * R * Math.cos(a),
          y: Math.sin(th) * R,
          z: Math.cos(th) * R * Math.sin(a),
        });
      }
      state.rings.push({ pts: loop, kind: "meridian" });
    }

    state.dust = [];
    const count = window.innerWidth < 700 ? 240 : 560;
    for (let i = 0; i < count; i++) {
      const r = 2.05 + Math.pow(Math.random(), 0.7) * 2.9;
      const theta = Math.random() * Math.PI * 2;
      const phi = Math.acos(2 * Math.random() - 1);
      state.dust.push({
        x: r * Math.sin(phi) * Math.cos(theta),
        y: r * Math.cos(phi) * 0.72,
        z: r * Math.sin(phi) * Math.sin(theta),
        s: 0.5 + Math.random() * 1.4,
        a: 0.10 + Math.random() * 0.55,
        tw: Math.random() * Math.PI * 2,
      });
    }
  }

  function resize() {
    const canvas = state.canvas;
    if (!canvas) return;
    state.dpr = Math.min(window.devicePixelRatio || 1, 2);
    state.w = canvas.clientWidth || window.innerWidth;
    state.h = canvas.clientHeight || window.innerHeight;
    state.narrow = state.w < 900;
    state.cx = state.narrow ? state.w * 0.5 : state.w * 0.80;
    state.cy = state.h * (state.narrow ? 0.26 : 0.47);
    state.scale = state.narrow
      ? Math.min(state.w * 0.28, state.h * 0.2)
      : Math.min(state.w * 0.125, state.h * 0.205);
    state.alpha = state.narrow ? 0.42 : 1;
    canvas.width = Math.floor(state.w * state.dpr);
    canvas.height = Math.floor(state.h * state.dpr);
    state.ctx.setTransform(state.dpr, 0, 0, state.dpr, 0, 0);
  }

  function project(p, rotY, rotX, scale) {
    const cosY = Math.cos(rotY), sinY = Math.sin(rotY);
    const x1 = p.x * cosY - p.z * sinY;
    const z1 = p.x * sinY + p.z * cosY;
    const cosX = Math.cos(rotX), sinX = Math.sin(rotX);
    const y2 = p.y * cosX - z1 * sinX;
    const z2 = p.y * sinX + z1 * cosX;
    const persp = CAM_Z / (CAM_Z + z2);
    return {
      x: state.cx + x1 * persp * scale,
      y: state.cy + y2 * persp * scale,
      z: z2,
      s: persp,
    };
  }

  function verdictColor(i) {
    const v = state.verdicts[i];
    if (!v) return COLORS.idle;
    return COLORS[v] || COLORS.idle;
  }

  function draw(now) {
    const ctx = state.ctx;
    if (!ctx) return;
    const t = (now || 0) / 1000;
    const dt = Math.min(0.05, t - (state.t || t));
    state.t = t;

    state.mouse.x += (state.mouse.tx - state.mouse.x) * 0.055;
    state.mouse.y += (state.mouse.ty - state.mouse.y) * 0.055;

    const speed = state.mode === "audit" ? 0.30 : 0.11;
    const rotY = t * speed + state.mouse.x * 0.45;
    const rotX = -0.40 + state.mouse.y * 0.26;
    const scale = state.scale;

    ctx.clearRect(0, 0, state.w, state.h);
    ctx.globalCompositeOperation = "lighter";

    // dust field
    for (const d of state.dust) {
      const p = project(d, rotY, rotX, scale);
      const twinkle = 0.6 + 0.4 * Math.sin(t * 1.1 + d.tw);
      const alpha = Math.max(0, d.a * twinkle * (1 - (p.z + 3.4) / 14));
      if (alpha <= 0.012) continue;
      ctx.fillStyle = rgba(IVORY, alpha * 0.5 * state.alpha);
      const size = d.s * p.s;
      ctx.fillRect(p.x, p.y, size, size);
    }

    // rings: split each loop into back and front halves for depth
    const margin = 40;
    for (const ring of state.rings) {
      const pts = ring.pts.map((pt) => project(pt, rotY, rotX, scale));
      const bright = ring.kind === "equator" ? 0.30 : 0.13;
      const dim = ring.kind === "equator" ? 0.10 : 0.045;
      for (const pass of [0, 1]) {
        ctx.beginPath();
        let drawing = false;
        for (let i = 1; i < pts.length; i++) {
          const a = pts[i - 1], b = pts[i];
          const front = (a.z + b.z) / 2 < 0;
          const wanted = pass === 0 ? !front : front;
          const onScreen =
            b.x > -margin && b.x < state.w + margin && b.y > -margin && b.y < state.h + margin;
          if (!wanted || !onScreen) {
            drawing = false;
            continue;
          }
          if (!drawing) {
            ctx.moveTo(a.x, a.y);
            drawing = true;
          }
          ctx.lineTo(b.x, b.y);
        }
        ctx.strokeStyle = rgba(pass === 0 ? IVORY : BRASS, (pass === 0 ? dim : bright) * state.alpha);
        ctx.lineWidth = ring.kind === "equator" ? 1 : 0.7;
        ctx.stroke();
      }
    }

    // polar axis
    const top = project({ x: 0, y: R * 1.16, z: 0 }, rotY, rotX, scale);
    const bot = project({ x: 0, y: -R * 1.16, z: 0 }, rotY, rotX, scale);
    const axis = ctx.createLinearGradient(top.x, top.y, bot.x, bot.y);
    axis.addColorStop(0, rgba(BRASS, 0));
    axis.addColorStop(0.5, rgba(BRASS, 0.42 * state.alpha));
    axis.addColorStop(1, rgba(BRASS, 0));
    ctx.strokeStyle = axis;
    ctx.lineWidth = 0.9;
    ctx.beginPath();
    ctx.moveTo(top.x, top.y);
    ctx.lineTo(bot.x, bot.y);
    ctx.stroke();

    // nodes on the equator
    const sorted = state.nodes
      .map((n) => ({ n, p: project(n.base, rotY, rotX, scale) }))
      .sort((A, B) => B.p.z - A.p.z);

    for (const { n, p } of sorted) {
      if (p.x < -60 || p.x > state.w + 60 || p.y < -60 || p.y > state.h + 60) continue;
      const color = verdictColor(n.i);
      const depth = Math.max(0.22, Math.min(1, 1 - p.z / (R * 1.9)));
      const active =
        state.mode === "audit" && state.progress > 0 && n.i / NODE_COUNT <= state.progress;
      const lit = active || state.verdicts.length ? 1 : 0.55;
      const baseR = (state.verdicts.length ? 6.4 : 5) * p.s;
      const r = baseR * (1 + n.pulse * 0.85);

      const glow = ctx.createRadialGradient(p.x, p.y, 0, p.x, p.y, r * 7);
      glow.addColorStop(0, rgba(color, 0.44 * depth * lit * state.alpha));
      glow.addColorStop(0.35, rgba(color, 0.11 * depth * lit));
      glow.addColorStop(1, rgba(color, 0));
      ctx.fillStyle = glow;
      ctx.beginPath();
      ctx.arc(p.x, p.y, r * 7, 0, Math.PI * 2);
      ctx.fill();

      ctx.fillStyle = rgba(color, Math.min(1, 0.82 * depth + 0.18));
      ctx.beginPath();
      ctx.arc(p.x, p.y, r, 0, Math.PI * 2);
      ctx.fill();

      ctx.strokeStyle = rgba(IVORY, 0.26 * depth);
      ctx.lineWidth = 0.7;
      ctx.beginPath();
      ctx.arc(p.x, p.y, r * 2.6, 0, Math.PI * 2);
      ctx.stroke();
    }

    ctx.globalCompositeOperation = "source-over";

    for (const n of state.nodes) {
      if (n.pulse > 0) n.pulse = Math.max(0, n.pulse - dt * 1.6);
    }
  }

  function frame(now) {
    if (!state.running) return;
    draw(now);
    requestAnimationFrame(frame);
  }

  function start() {
    if (state.running) return;
    state.running = true;
    requestAnimationFrame(frame);
  }

  function stop() {
    state.running = false;
  }

  function mount(id) {
    state.canvas = document.getElementById(id || "viz");
    if (!state.canvas) return;
    state.ctx = state.canvas.getContext("2d");
    state.reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    build();
    resize();
    draw(0);
    window.addEventListener("resize", resize, { passive: true });
    window.addEventListener(
      "pointermove",
      (e) => {
        state.mouse.tx = (e.clientX / window.innerWidth - 0.5) * 2;
        state.mouse.ty = (e.clientY / window.innerHeight - 0.5) * 2;
      },
      { passive: true }
    );
    document.addEventListener("visibilitychange", () => {
      if (document.hidden) stop();
      else start();
    });
    if (state.reduced) draw(0);
    else start();
  }

  window.ReproViz = {
    mount,
    setMode(m) {
      state.mode = m;
    },
    setProgress(p) {
      const before = state.progress;
      state.progress = p;
      if (p > before) {
        const idx = Math.min(NODE_COUNT - 1, Math.floor(p * NODE_COUNT));
        if (state.nodes[idx]) state.nodes[idx].pulse = 1;
      }
    },
    pulse(i) {
      if (state.nodes[i]) state.nodes[i].pulse = 1;
    },
    setVerdicts(list) {
      state.verdicts = list || [];
      if (state.verdicts.length) state.mode = "report";
      if (state.reduced) draw(0);
    },
    stop,
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", () => mount("viz"));
  } else {
    mount("viz");
  }
})();
