/* ReproCheck :: viz.js
   A small hand-written 3D renderer (no libraries, no WebGL).
   Twelve nodes are the twelve checks; dust is the paper. */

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
    running: false,
    reduced: false,
    nodes: [],
    dust: [],
    edges: [],
  };

  const COLORS = {
    idle: [94, 234, 212],
    pass: [52, 211, 153],
    partial: [251, 191, 36],
    fail: [251, 113, 133],
    na: [100, 116, 139],
  };

  const NODE_COUNT = 12;

  function rgba(c, a) {
    return "rgba(" + c[0] + "," + c[1] + "," + c[2] + "," + a + ")";
  }

  function build() {
    state.nodes = [];
    for (let i = 0; i < NODE_COUNT; i++) {
      const angle = (i / NODE_COUNT) * Math.PI * 2;
      const radius = 1.85;
      state.nodes.push({
        i,
        base: {
          x: Math.cos(angle) * radius,
          y: Math.sin(angle * 2) * 0.34,
          z: Math.sin(angle) * radius,
        },
        pulse: 0,
        appear: -1,
      });
    }
    state.edges = [];
    for (let i = 0; i < NODE_COUNT; i++) {
      state.edges.push([i, (i + 1) % NODE_COUNT, 0.5]);
      state.edges.push([i, (i + 4) % NODE_COUNT, 0.16]);
    }
    state.dust = [];
    const count = window.innerWidth < 700 ? 260 : 620;
    for (let i = 0; i < count; i++) {
      const r = 2.6 + Math.random() * 3.4;
      const theta = Math.random() * Math.PI * 2;
      const phi = Math.acos(2 * Math.random() - 1);
      state.dust.push({
        x: r * Math.sin(phi) * Math.cos(theta),
        y: r * Math.cos(phi) * 0.62,
        z: r * Math.sin(phi) * Math.sin(theta),
        s: 0.6 + Math.random() * 1.5,
        a: 0.12 + Math.random() * 0.5,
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
    const wide = state.w > 980 && document.querySelector(".hero");
    state.cx = wide ? state.w * 0.74 : state.w * 0.5;
    state.narrow = state.w < 700;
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
    const camZ = 7.4;
    const persp = camZ / (camZ + z2);
    return {
      x: state.cx + x1 * persp * scale,
      y: state.h * (state.narrow ? 0.33 : 0.44) + y2 * persp * scale,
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

    state.mouse.x += (state.mouse.tx - state.mouse.x) * 0.06;
    state.mouse.y += (state.mouse.ty - state.mouse.y) * 0.06;

    const speed = state.mode === "audit" ? 0.34 : 0.13;
    const rotY = t * speed + state.mouse.x * 0.5;
    const rotX = -0.22 + state.mouse.y * 0.35;
    const scale = Math.min(state.w, state.h) * (state.narrow ? 0.19 : 0.21);

    ctx.clearRect(0, 0, state.w, state.h);

    // dust
    ctx.globalCompositeOperation = "lighter";
    for (const d of state.dust) {
      const p = project(d, rotY, rotX, scale);
      const twinkle = 0.6 + 0.4 * Math.sin(t * 1.3 + d.tw);
      const alpha = Math.max(0, d.a * twinkle * (1 - (p.z + 3) / 12));
      if (alpha <= 0.01) continue;
      ctx.fillStyle = rgba([148, 200, 255], alpha * 0.7);
      const size = d.s * p.s;
      ctx.fillRect(p.x, p.y, size, size);
    }

    // edges
    for (const [a, b, strength] of state.edges) {
      const na = state.nodes[a], nb = state.nodes[b];
      const pa = project(na.base, rotY, rotX, scale);
      const pb = project(nb.base, rotY, rotX, scale);
      const depth = 1 - ((pa.z + pb.z) / 2 + 3) / 8;
      const alpha = Math.max(0, strength * depth * 0.5);
      if (alpha <= 0.01) continue;
      const grad = ctx.createLinearGradient(pa.x, pa.y, pb.x, pb.y);
      grad.addColorStop(0, rgba(verdictColor(a), alpha));
      grad.addColorStop(1, rgba(verdictColor(b), alpha));
      ctx.strokeStyle = grad;
      ctx.lineWidth = Math.max(0.5, 0.9 * depth);
      ctx.beginPath();
      ctx.moveTo(pa.x, pa.y);
      ctx.lineTo(pb.x, pb.y);
      ctx.stroke();
    }

    // nodes
    const sorted = state.nodes
      .map((n) => ({ n, p: project(n.base, rotY, rotX, scale) }))
      .sort((A, B) => B.p.z - A.p.z);

    for (const { n, p } of sorted) {
      const color = verdictColor(n.i);
      const depth = Math.max(0.15, 1 - (p.z + 2.2) / 6);
      const active = state.mode === "audit" && state.progress > 0 && n.i / NODE_COUNT <= state.progress;
      const baseR = (state.verdicts.length ? 7 : 5.5) * p.s;
      const r = baseR * (1 + n.pulse * 0.9);
      const glow = ctx.createRadialGradient(p.x, p.y, 0, p.x, p.y, r * 6);
      glow.addColorStop(0, rgba(color, 0.55 * depth * (active || state.verdicts.length ? 1 : 0.6)));
      glow.addColorStop(0.4, rgba(color, 0.14 * depth));
      glow.addColorStop(1, rgba(color, 0));
      ctx.fillStyle = glow;
      ctx.beginPath();
      ctx.arc(p.x, p.y, r * 6, 0, Math.PI * 2);
      ctx.fill();

      ctx.fillStyle = rgba(color, Math.min(1, 0.85 * depth + 0.15));
      ctx.beginPath();
      ctx.arc(p.x, p.y, r, 0, Math.PI * 2);
      ctx.fill();

      ctx.strokeStyle = rgba([255, 255, 255], 0.35 * depth);
      ctx.lineWidth = 0.7;
      ctx.beginPath();
      ctx.arc(p.x, p.y, r * 2.4, 0, Math.PI * 2);
      ctx.stroke();
    }

    ctx.globalCompositeOperation = "source-over";

    // decay pulses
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
    window.addEventListener("pointermove", (e) => {
      state.mouse.tx = (e.clientX / window.innerWidth - 0.5) * 2;
      state.mouse.ty = (e.clientY / window.innerHeight - 0.5) * 2;
    }, { passive: true });
    document.addEventListener("visibilitychange", () => {
      if (document.hidden) stop();
      else start();
    });
    if (state.reduced) {
      draw(0);
    } else {
      start();
    }
  }

  window.ReproViz = {
    mount,
    setMode(m) { state.mode = m; },
    setProgress(p) {
      const before = state.progress;
      state.progress = p;
      if (p > before) {
        const idx = Math.min(NODE_COUNT - 1, Math.floor(p * NODE_COUNT));
        if (state.nodes[idx]) state.nodes[idx].pulse = 1;
      }
    },
    pulse(i) { if (state.nodes[i]) state.nodes[i].pulse = 1; },
    setVerdicts(list) {
      state.verdicts = list || [];
      state.mode = state.verdicts.length ? "report" : state.mode;
      if (state.reduced) {
        draw(0);
      }
    },
    stop,
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", () => mount("viz"));
  } else {
    mount("viz");
  }
})();
