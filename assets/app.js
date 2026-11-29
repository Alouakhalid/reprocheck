/* ReproCheck :: app.js - the landing page and the live audit stream */

(function () {
  const $ = (sel) => document.querySelector(sel);

  const STEPS = [
    { key: "extract", label: "Extracting text, sections and page map" },
    { key: "signals", label: "Running deterministic detectors" },
    { key: "read", label: "Reading the paper with the model" },
    { key: "verify", label: "Verifying every quote against the text" },
    { key: "score", label: "Scoring and ranking fixes" },
  ];

  const CHECKS = [
    ["Code availability", "A resolvable repository or artifact.", 12],
    ["Data availability", "Named data a reader can obtain.", 10],
    ["Random seeds", "Seeds or determinism settings stated.", 8],
    ["Hyperparameters", "Enough settings to re-run training.", 10],
    ["Environment", "Versions or hardware named.", 8],
    ["Compute budget", "GPU hours or training time.", 4],
    ["Splits and preprocessing", "Rebuildable inputs, no silent filtering.", 8],
    ["Metrics and uncertainty", "Defined metrics with spread or significance.", 10],
    ["Comparable baselines", "Same protocol, same data.", 8],
    ["Runs and variance", "How many runs the numbers average.", 6],
    ["Reproducibility statement", "What was released, what was withheld.", 6],
    ["Claims vs evidence", "Headlines match the results shown.", 10],
  ];

  let busy = false;
  let stageStart = 0;
  const prog = { cur: 4, target: 4, raf: 0 };

  function renderCheckList() {
    const host = $("#check-list");
    if (!host) return;
    host.innerHTML = CHECKS.map(([title, desc, weight], i) => `
      <div class="check-item reveal">
        <div class="num">${String(i + 1).padStart(2, "0")}</div>
        <div>
          <h5>${title}</h5>
          <p>${desc}</p>
        </div>
        <div class="w">${weight} pts</div>
      </div>`).join("");
  }

  function autoStart() {
    const q = new URLSearchParams(window.location.search);
    const paper = q.get("paper");
    if (!paper) return;
    setTimeout(() => {
      const input = $("#arxiv-input");
      if (input) input.value = paper;
      start({ arxiv: paper, name: paper });
    }, 650);
  }

  function renderSamples() {
    const host = $("#samples");
    const samples = window.SAMPLES || [];
    if (!host || !samples.length) return;
    host.innerHTML = '<span class="label">Try a real paper:</span>' + samples.map((s) => `
      <button class="chip" data-sample="${s.file}">
        ${s.short || s.title}
        <span class="badge">${s.arxiv || "pdf"}</span>
      </button>`).join("");
    host.querySelectorAll("[data-sample]").forEach((btn) => {
      btn.addEventListener("click", () => start({ sample: btn.dataset.sample, name: btn.textContent.trim() }));
    });
  }

  function showError(message) {
    const box = $("#error-box");
    if (!box) return;
    box.textContent = message;
    box.classList.add("on");
  }

  function clearError() {
    const box = $("#error-box");
    if (box) box.classList.remove("on");
  }

  function buildSteps() {
    const host = $("#steps");
    host.innerHTML = STEPS.map((s) => `
      <div class="step" data-step="${s.key}">
        <span class="bullet"></span>
        <span>${s.label}</span>
      </div>`).join("");
  }

  function runProgress() {
    cancelAnimationFrame(prog.raf);
    const step = () => {
      const diff = prog.target - prog.cur;
      prog.cur += diff * 0.14;
      if (Math.abs(diff) < 0.4) prog.cur = prog.target;
      const bar = $("#stage-bar");
      if (bar) bar.style.width = Math.max(4, prog.cur) + "%";
      const pctEl = $("#stage-pct");
      if (pctEl) pctEl.textContent = Math.round(prog.cur) + "%";
      if (window.ReproViz) window.ReproViz.setProgress(prog.cur / 100);
      if (Math.abs(prog.target - prog.cur) > 0.4) prog.raf = requestAnimationFrame(step);
    };
    prog.raf = requestAnimationFrame(step);
  }

  function markStep(key, pct) {
    const steps = document.querySelectorAll(".step");
    let reached = false;
    steps.forEach((el) => {
      const k = el.dataset.step;
      if (k === key) {
        el.classList.add("active");
        el.classList.remove("done");
        reached = true;
      } else if (!reached) {
        el.classList.add("done");
        el.classList.remove("active");
      } else {
        el.classList.remove("active", "done");
      }
    });
    prog.target = pct;
    runProgress();
  }

  function enterStage(name) {
    $("#idle-panel").style.display = "none";
    const stage = $("#stage");
    stage.classList.add("on");
    $("#stage-file").textContent = name || "paper.pdf";
    stage.classList.remove("done");
    buildSteps();
    stageStart = Date.now();
    prog.cur = 4;
    prog.target = 4;
    if (window.ReproViz) window.ReproViz.setMode("audit");
    markStep("extract", 4);
  }

  function fail(message) {
    busy = false;
    const btn = $("#go-btn");
    if (btn) btn.disabled = false;
    showError(message);
    const stage = $("#stage");
    if (stage && stage.classList.contains("on")) {
      stage.classList.remove("on");
      $("#idle-panel").style.display = "";
    }
    if (window.ReproViz) window.ReproViz.setMode("idle");
  }

  async function start(payload) {
    if (busy) return;
    busy = true;
    clearError();
    const btn = $("#go-btn");
    if (btn) btn.disabled = true;
    enterStage(payload.name || payload.filename || payload.arxiv || "paper.pdf");

    try {
      const resp = await fetch("/api/audit/stream", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (!resp.ok || !resp.body) throw new Error("Server returned " + resp.status);

      const reader = resp.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      let result = null;

      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        let cut;
        while ((cut = buffer.indexOf("\n\n")) !== -1) {
          const chunk = buffer.slice(0, cut);
          buffer = buffer.slice(cut + 2);
          const lines = chunk.split("\n");
          let event = "message";
          let data = "";
          for (const line of lines) {
            if (line.startsWith("event:")) event = line.slice(6).trim();
            else if (line.startsWith("data:")) data += line.slice(5).trim();
          }
          if (!data) continue;
          const parsed = JSON.parse(data);
          if (event === "progress") {
            markStep(parsed.stage, parsed.pct);
          } else if (event === "result") {
            result = parsed;
          } else if (event === "error") {
            throw new Error(parsed.error || "audit failed");
          }
        }
      }

      if (!result) throw new Error("The audit finished without a report.");
      markStep("done", 100);
      if (window.ReproViz) window.ReproViz.setVerdicts(result.checks.map((c) => c.verdict));
      // let the stage finish reading before the page turns, even on a fast audit
      const hold = Math.max(0, 2300 - (Date.now() - stageStart));
      setTimeout(() => {
        const stage = $("#stage");
        if (stage) stage.classList.add("done");
        setTimeout(() => {
          window.location.href = result.report_url || ("/report/" + result.id);
        }, 620);
      }, hold);
    } catch (err) {
      fail(err.message || String(err));
    }
  }

  function initReveals() {
    const els = Array.from(document.querySelectorAll(".reveal"));
    const vh = window.innerHeight || 800;
    els.forEach((el) => {
      if (el.getBoundingClientRect().top > vh * 0.92) el.classList.add("pre");
    });
    if (!("IntersectionObserver" in window)) {
      els.forEach((el) => el.classList.add("in"));
      return;
    }
    const io = new IntersectionObserver((entries) => {
      entries.forEach((entry) => {
        if (entry.isIntersecting) {
          entry.target.classList.add("in");
          io.unobserve(entry.target);
        }
      });
    }, { threshold: 0.12, rootMargin: "0px 0px -8% 0px" });
    els.forEach((el) => io.observe(el));
    setTimeout(() => {
      document.querySelectorAll(".reveal.pre:not(.in)").forEach((el) => {
        if (el.getBoundingClientRect().top < (window.innerHeight || 800)) el.classList.add("in");
      });
    }, 800);
  }

  function wire() {
    renderCheckList();
    renderSamples();
    autoStart();

    const dz = $("#dropzone");
    const input = $("#file-input");
    if (dz && input) {
      dz.addEventListener("click", () => input.click());
      dz.addEventListener("keydown", (e) => {
        if (e.key === "Enter" || e.key === " ") { e.preventDefault(); input.click(); }
      });
      ["dragenter", "dragover"].forEach((ev) => dz.addEventListener(ev, (e) => {
        e.preventDefault(); dz.classList.add("drag");
      }));
      ["dragleave", "drop"].forEach((ev) => dz.addEventListener(ev, (e) => {
        e.preventDefault(); dz.classList.remove("drag");
      }));
      dz.addEventListener("drop", (e) => {
        const file = e.dataTransfer.files && e.dataTransfer.files[0];
        if (file) upload(file);
      });
      input.addEventListener("change", () => {
        if (input.files && input.files[0]) upload(input.files[0]);
      });
    }

    const go = $("#go-btn");
    if (go) {
      go.addEventListener("click", () => {
        const raw = ($("#arxiv-input").value || "").trim();
        if (!raw) { showError("Paste an arXiv id first, or drop a PDF."); return; }
        const match = raw.match(/(\d{4}\.\d{4,5})(v\d+)?/);
        if (!match) { showError("That does not look like an arXiv id (for example 2106.09685)."); return; }
        start({ arxiv: match[1], name: "arXiv " + match[1] });
      });
    }

    const arxivInput = $("#arxiv-input");
    if (arxivInput) {
      arxivInput.addEventListener("keydown", (e) => {
        if (e.key === "Enter") { e.preventDefault(); if (go) go.click(); }
      });
    }

    initReveals();
  }

  function upload(file) {
    if (!file) return;
    if (!/pdf$/i.test(file.name) && file.type !== "application/pdf") {
      showError("That file is not a PDF. Export the paper as PDF first.");
      return;
    }
    if (file.size > 30 * 1024 * 1024) {
      showError("That PDF is over 30 MB.");
      return;
    }
    const reader = new FileReader();
    reader.onload = () => {
      const dataUrl = String(reader.result);
      const b64 = dataUrl.slice(dataUrl.indexOf(",") + 1);
      start({ pdf_b64: b64, filename: file.name, name: file.name });
    };
    reader.onerror = () => showError("Could not read that file.");
    reader.readAsDataURL(file);
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", wire);
  else wire();
})();
