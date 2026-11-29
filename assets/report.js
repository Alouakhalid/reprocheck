/* ReproCheck :: report.js - renders the audit report from window.__AUDIT__ */

(function () {
  const data = window.__AUDIT__ || {};
  const $ = (sel, root) => (root || document).querySelector(sel);

  const LABEL = { pass: "Pass", partial: "Partial", fail: "Fail", na: "N/A" };
  const BAND_COLOR = {
    Reproducible: "#34d399",
    "Partly reproducible": "#5eead4",
    Fragile: "#fbbf24",
    "Not reproducible": "#fb7185",
  };
  const KEYWORDS = /(github\.com|available|released|seed|learning rate|batch size|epochs|optimizer|gpu|v100|a100|tpu|pytorch|tensorflow|standard deviation|confidence interval|±|error bar|significan|baselines?|reproducib|artifact|checklist|split|test set|runs|seeds|code)/gi;

  function esc(s) {
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }

  function highlight(text) {
    let out = "";
    let last = 0;
    const safe = esc(text);
    safe.replace(KEYWORDS, (match, _g, offset) => {
      out += safe.slice(last, offset);
      out += "<mark>" + match + "</mark>";
      last = offset + match.length;
      return match;
    });
    out += safe.slice(last);
    return out;
  }

  function ringSvg(score, color) {
    const r = 88;
    const c = 2 * Math.PI * r;
    const offset = c * (1 - Math.max(0, Math.min(100, score)) / 100);
    return `
      <div class="ring" id="score-ring">
        <svg width="210" height="210" viewBox="0 0 210 210">
          <circle class="track" cx="105" cy="105" r="${r}" fill="none" stroke-width="10"/>
          <circle class="meter" cx="105" cy="105" r="${r}" fill="none" stroke="${color}" stroke-width="10"
                  stroke-dasharray="${c.toFixed(1)}" stroke-dashoffset="${c.toFixed(1)}" data-target="${offset.toFixed(1)}"/>
        </svg>
        <div class="mid">
          <div>
            <div class="num" id="score-num" data-target="${score}">0</div>
            <div class="of">out of 100</div>
          </div>
        </div>
      </div>`;
  }

  function cardHtml(check, index) {
    const quote = (check.quote || "").trim();
    const quoteBlock = quote
      ? `<blockquote class="quote">"${highlight(quote)}"${check.page ? `<span class="page">p.${check.page}</span>` : ""}</blockquote>`
      : `<div class="quote empty">No sentence in the paper addresses this check.</div>`;

    const tags = [];
    if (check.evidence_verified) tags.push('<span class="tag good">quote verified</span>');
    else if (quote) tags.push('<span class="tag bad">quote not found in text</span>');
    tags.push(`<span class="tag ${check.source === "model" ? "model" : ""}">${check.source === "model" ? "model read" : "rule-based"}</span>`);
    tags.push(`<span class="tag">confidence ${esc(check.confidence)}</span>`);
    if (check.rules && check.rules.hint && check.rules.hint !== "unknown") {
      const agree = check.rules.hint === check.verdict;
      tags.push(`<span class="tag ${agree ? "good" : "warn"}">rules said ${esc(check.rules.hint)}</span>`);
    }

    const fix = check.fix ? `<p class="fix"><b>Fix</b> &nbsp;${esc(check.fix)}</p>` : "";

    return `
      <article class="card" data-verdict="${esc(check.verdict)}" data-index="${index}" style="transition-delay:${Math.min(index * 45, 400)}ms">
        <div class="card-head">
          <span class="idx">${String(index + 1).padStart(2, "0")}</span>
          <h3>${esc(check.title)}</h3>
          <span class="pill ${esc(check.verdict)}"><span class="dot"></span>${LABEL[check.verdict] || check.verdict}</span>
        </div>
        ${quoteBlock}
        ${check.reason ? `<p class="reason">${esc(check.reason)}</p>` : ""}
        ${fix}
        <div class="card-foot">
          <span>${check.weight} pts</span>
          <span>·</span>
          <span>${esc(check.group)}</span>
          ${tags.join("")}
        </div>
        <div class="why">${esc(check.why)}</div>
      </article>`;
  }

  function claimHtml(claim) {
    const pill = { yes: "pass", partly: "partial", no: "fail" }[claim.supported] || "na";
    const label = { yes: "Supported", partly: "Partly supported", no: "Not supported" }[claim.supported] || claim.supported;
    return `
      <div class="claim">
        <div class="c-head">
          <h4>${esc(claim.claim)}</h4>
          <span class="pill ${pill}"><span class="dot"></span>${esc(label)}</span>
        </div>
        ${claim.quote ? `<blockquote class="quote">"${highlight(claim.quote)}"${claim.page ? `<span class="page">p.${claim.page}</span>` : ""}</blockquote>` : ""}
        ${claim.why ? `<p>${esc(claim.why)}</p>` : ""}
      </div>`;
  }

  function render() {
    const score = Number(data.score || 0);
    const bandColor = BAND_COLOR[data.band] || "#5eead4";
    const stats = data.stats || {};
    const counts = data.counts || {};

    const html = `
      <div class="report-top reveal">
        <div>
          <div class="kicker" style="font-size:12px;letter-spacing:.16em;text-transform:uppercase;color:#63708a">Reproducibility report</div>
        </div>
        <div class="report-actions">
          <button class="btn btn-ghost" id="dl-json">JSON</button>
          <button class="btn btn-ghost" id="dl-md">Markdown</button>
          <button class="btn btn-ghost" id="print-btn">Print / PDF</button>
          <a class="btn btn-primary" href="/">Audit another</a>
        </div>
      </div>

      <section class="report-hero reveal">
        <div class="score-wrap">
          ${ringSvg(score, bandColor)}
          <div class="band" style="color:${bandColor}">${esc(data.band)}</div>
        </div>
        <div class="report-head">
          <div class="kicker">${esc((data.paper && data.paper.paper_type) || "paper")} · ${data.paper ? data.paper.pages : "?"} pages</div>
          <h1>${esc(data.paper ? data.paper.title : "Untitled paper")}</h1>
          <p class="summary">${esc(data.summary)}</p>
          <div class="meta-row">
            <span class="meta-chip ok"><b>${stats.evidence_verified || 0}/${stats.checks || 12}</b> verdicts carry a verified quote</span>
            <span class="meta-chip"><b>${stats.elapsed_s || 0}s</b> audit time</span>
            <span class="meta-chip"><b>${esc(stats.model || "rules only")}</b></span>
            <span class="meta-chip">${esc((data.engine || "ReproCheck"))}</span>
          </div>
          <div class="counts">
            <div class="count"><div class="n" style="color:#34d399">${counts.pass || 0}</div><div class="l">pass</div></div>
            <div class="count"><div class="n" style="color:#fbbf24">${counts.partial || 0}</div><div class="l">partial</div></div>
            <div class="count"><div class="n" style="color:#fb7185">${counts.fail || 0}</div><div class="l">fail</div></div>
            <div class="count"><div class="n" style="color:#94a3b8">${counts.na || 0}</div><div class="l">n/a</div></div>
          </div>
        </div>
      </section>

      ${data.top_fixes && data.top_fixes.length ? `
      <section class="fixes reveal">
        <h3>The three fixes that matter most</h3>
        <ol>
          ${data.top_fixes.map((f) => `<li><b>${esc(f.title)}</b> - ${esc(f.fix)}<span class="w">${f.weight} pts · ${esc(f.verdict)}</span></li>`).join("")}
        </ol>
      </section>` : ""}

      <div class="toolbar reveal">
        <span class="title">All twelve checks</span>
        <button class="filter on" data-filter="all">All</button>
        <button class="filter" data-filter="pass">Pass</button>
        <button class="filter" data-filter="partial">Partial</button>
        <button class="filter" data-filter="fail">Fail</button>
      </div>
      <div class="cards" id="checks">
        ${(data.checks || []).map(cardHtml).join("")}
      </div>

      ${data.claims && data.claims.length ? `
      <div class="toolbar reveal" style="margin-top:48px"><span class="title">Claims vs evidence</span></div>
      <div class="claims reveal">${data.claims.map(claimHtml).join("")}</div>` : ""}

      ${(data.conflicts && data.conflicts.length) ? `
      <div class="notice reveal">
        <b>${data.conflicts.length} check${data.conflicts.length > 1 ? "s" : ""} where the rules and the model disagree.</b>
        Both readings are kept in the report rather than resolved silently.
        <ul>${data.conflicts.map((c) => `<li>${esc(c.check)}: rules said <b>${esc(c.rules_say)}</b>, the model said <b>${esc(c.model_says)}</b>.</li>`).join("")}</ul>
      </div>` : ""}

      ${(data.warnings && data.warnings.length) ? `
      <div class="notice reveal"><b>Audit notes</b><ul>${data.warnings.map((w) => `<li>${esc(w)}</li>`).join("")}</ul></div>` : ""}

      <section class="method reveal">
        <div>
          <h5>How the score is built</h5>
          Twelve checks, weighted to 100. Each verdict is pass (1.0), partial (0.5) or fail (0), and n/a is removed from the denominator.
        </div>
        <div>
          <h5>How evidence is verified</h5>
          Every quote is normalized and searched in the paper text, exact first, then fuzzy with an 0.82 similarity floor. Anything below that is reported as unverified.
        </div>
        <div>
          <h5>What this is not</h5>
          A reading of the paper, not a re-execution. It cannot tell you the code runs, only whether the paper gives you what running it would need.
        </div>
      </section>

      <div class="report-footer">
        <div>Generated ${esc(data.generated_at || "")} · ${esc(data.id || "")}</div>
        <div>${esc((data.paper && (data.paper.source || data.paper.filename)) || "")}</div>
      </div>`;

    $("#report").innerHTML = html;

    // animate ring + counter
    const meter = $(".meter");
    const num = $("#score-num");
    requestAnimationFrame(() => {
      if (meter) meter.style.strokeDashoffset = meter.dataset.target;
    });
    const target = Number(num && num.dataset.target) || 0;
    const started = performance.now();
    const tick = (now) => {
      const p = Math.min(1, (now - started) / 1500);
      const eased = 1 - Math.pow(1 - p, 3);
      if (num) num.textContent = Math.round(target * eased);
      if (p < 1) requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);

    if (window.ReproViz) window.ReproViz.setVerdicts((data.checks || []).map((c) => c.verdict));

    wireInteractions();
  }

  function wireInteractions() {
    const els = Array.from(document.querySelectorAll(".reveal, .card"));
    const vh = window.innerHeight || 800;
    els.forEach((el) => {
      if (el.getBoundingClientRect().top > vh * 0.95) el.classList.add("pre");
    });
    if ("IntersectionObserver" in window) {
      const io = new IntersectionObserver((entries) => {
        entries.forEach((e) => {
          if (e.isIntersecting) {
            e.target.classList.add("in");
            io.unobserve(e.target);
          }
        });
      }, { threshold: 0.06, rootMargin: "0px 0px -6% 0px" });
      els.forEach((el) => io.observe(el));
      setTimeout(() => {
        document.querySelectorAll(".pre:not(.in)").forEach((el) => {
          if (el.getBoundingClientRect().top < (window.innerHeight || 800)) el.classList.add("in");
        });
      }, 800);
    } else {
      els.forEach((el) => el.classList.add("in"));
    }

    document.querySelectorAll(".filter").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll(".filter").forEach((b) => b.classList.remove("on"));
        btn.classList.add("on");
        const mode = btn.dataset.filter;
        document.querySelectorAll(".card").forEach((card) => {
          const show = mode === "all" || card.dataset.verdict === mode;
          card.style.display = show ? "" : "none";
        });
      });
    });

    document.querySelectorAll(".card").forEach((card) => {
      card.addEventListener("pointermove", (e) => {
        if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
        const rect = card.getBoundingClientRect();
        const px = (e.clientX - rect.left) / rect.width - 0.5;
        const py = (e.clientY - rect.top) / rect.height - 0.5;
        card.style.transform = `perspective(900px) rotateX(${(-py * 1.6).toFixed(2)}deg) rotateY(${(px * 1.6).toFixed(2)}deg) translateY(-2px)`;
      });
      card.addEventListener("pointerleave", () => { card.style.transform = ""; });
    });

    const dlJson = $("#dl-json");
    if (dlJson) dlJson.addEventListener("click", () => {
      download(JSON.stringify(data, null, 2), slug() + ".json", "application/json");
    });
    const dlMd = $("#dl-md");
    if (dlMd) dlMd.addEventListener("click", () => {
      download(markdown(), slug() + ".md", "text/markdown");
    });
    const printBtn = $("#print-btn");
    if (printBtn) printBtn.addEventListener("click", () => window.print());
  }

  function slug() {
    const title = (data.paper && data.paper.title) || "reprocheck";
    return title.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 60) || "reprocheck";
  }

  function download(content, filename, type) {
    const blob = new Blob([content], { type: type + ";charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    setTimeout(() => URL.revokeObjectURL(url), 2000);
  }

  function markdown() {
    const lines = [];
    lines.push("# ReproCheck report: " + ((data.paper && data.paper.title) || "paper"));
    lines.push("");
    lines.push(`**Score ${data.score}/100 - ${data.band}**  `);
    lines.push(data.band_blurb || "");
    lines.push("");
    lines.push(`- Evidence verified: ${(data.stats || {}).evidence_verified}/${(data.stats || {}).checks}`);
    lines.push(`- Generated: ${data.generated_at}`);
    lines.push("");
    lines.push("## Summary");
    lines.push("");
    lines.push(data.summary);
    lines.push("");
    lines.push("## Checks");
    lines.push("");
    lines.push("| Check | Weight | Verdict | Evidence |");
    lines.push("| --- | --- | --- | --- |");
    (data.checks || []).forEach((c) => {
      const q = (c.quote || "").replace(/\|/g, "/").slice(0, 150);
      lines.push(`| ${c.title} | ${c.weight} | ${LABEL[c.verdict] || c.verdict}${c.evidence_verified ? " (verified)" : ""} | ${q} |`);
    });
    if (data.claims && data.claims.length) {
      lines.push("");
      lines.push("## Claims vs evidence");
      lines.push("");
      data.claims.forEach((c) => lines.push(`- **${c.claim}** - ${c.supported}. ${c.why}`));
    }
    if (data.top_fixes && data.top_fixes.length) {
      lines.push("");
      lines.push("## The three fixes that matter most");
      lines.push("");
      data.top_fixes.forEach((f, i) => lines.push(`${i + 1}. **${f.title}** - ${f.fix}`));
    }
    lines.push("");
    lines.push("---");
    lines.push("Generated by ReproCheck. Every verdict is tied to a quote checked against the paper text.");
    return lines.join("\n");
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", render);
  else render();
})();
