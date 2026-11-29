/* ReproCheck :: report.js - renders the audit report from window.__AUDIT__ */

(function () {
  const data = window.__AUDIT__ || {};
  const $ = (sel, root) => (root || document).querySelector(sel);

  const LABEL = { pass: "Pass", partial: "Partial", fail: "Fail", na: "N/A" };
  const BAND_COLOR = {
    Reproducible: "#2e6b4e",
    "Partly reproducible": "#8a5a18",
    Fragile: "#a2681c",
    "Not reproducible": "#a32b33",
  };
  const KEYWORDS = /(github\.com|available|released|seed|learning rate|batch size|epochs|optimizer|gpu|v100|a100|tpu|pytorch|tensorflow|standard deviation|confidence interval|±|error bar|significan|baselines?|reproducib|artifact|checklist|split|test set|runs|seeds|code)/gi;

  function esc(s) {
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }

  function highlight(text) {
    const safe = esc(text);
    let out = "";
    let last = 0;
    safe.replace(KEYWORDS, (match, _g, offset) => {
      out += safe.slice(last, offset);
      out += "<mark>" + match + "</mark>";
      last = offset + match.length;
      return match;
    });
    out += safe.slice(last);
    return out;
  }

  const VERDICT_COLOR = {
    pass: "#2e6b4e",
    partial: "#b07d2a",
    fail: "#a32b33",
    na: "#9aa0a8",
  };

  function typeLabel() {
    const t = (data.paper && data.paper.paper_type) || "";
    if (!t || t === "unknown") return "Paper";
    return t.charAt(0).toUpperCase() + t.slice(1);
  }

  function ringSvg(score, color) {
    const r = 82;
    const c = 2 * Math.PI * r;
    const offset = c * (1 - Math.max(0, Math.min(100, score)) / 100);
    return `
      <div class="ring" id="score-ring">
        <svg width="180" height="180" viewBox="0 0 180 180">
          <circle class="track" cx="90" cy="90" r="${r}" fill="none" stroke-width="5"/>
          <circle class="meter" cx="90" cy="90" r="${r}" fill="none" stroke="${color}" stroke-width="5"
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
    if (check.verify && check.verify.method === "absence") tags.push('<span class="tag good">absence confirmed</span>');
    else if (check.evidence_verified) tags.push('<span class="tag good">quote verified</span>');
    else if (quote) tags.push('<span class="tag bad">quote not found in text</span>');
    tags.push(`<span class="tag ${check.source === "model" ? "model" : ""}">${check.source === "model" ? "model read" : "rule-based"}</span>`);
    tags.push(`<span class="tag">confidence ${esc(check.confidence)}</span>`);
    if (check.rules && check.rules.hint && check.rules.hint !== "unknown") {
      const agree = check.rules.hint === check.verdict;
      tags.push(`<span class="tag ${agree ? "good" : "warn"}">rules said ${esc(check.rules.hint)}</span>`);
    }

    const fix = check.fix ? `<p class="fix"><b>Fix</b>${esc(check.fix)}</p>` : "";

    return `
      <article class="card" id="check-${esc(check.id)}" data-verdict="${esc(check.verdict)}" data-index="${index}" style="transition-delay:${Math.min(index * 40, 320)}ms">
        <div class="card-head">
          <span class="idx">${String(index + 1).padStart(2, "0")}</span>
          <h3>${esc(check.title)}</h3>
          <span class="pill ${esc(check.verdict)}"><span class="dot"></span>${LABEL[check.verdict] || check.verdict}</span>
        </div>
        ${quoteBlock}
        ${check.reason ? `<p class="reason">${esc(check.reason)}</p>` : ""}
        ${fix}
        <div class="card-foot">
          <span>${check.weight} pts</span><span class="sep">/</span>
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
    const bandColor = BAND_COLOR[data.band] || "#8a5a18";
    const stats = data.stats || {};
    const counts = data.counts || {};
    const paper = data.paper || {};

    const html = `
      <div class="report-top reveal">
        <span class="smallcaps">Reproducibility report</span>
        <div class="report-actions">
          <button class="btn btn-ghost" id="dl-json">JSON</button>
          <button class="btn btn-ghost" id="dl-md">Markdown</button>
          <button class="btn btn-ghost" id="print-btn">Print</button>
          <a class="btn btn-primary" href="/">Audit another</a>
        </div>
      </div>

      <div class="report-layout">
        <aside class="rail">
          <div class="score-block reveal">
            ${ringSvg(score, bandColor)}
            <div class="band-line" style="color:${bandColor}"><span class="dot"></span>${esc(data.band)}</div>
            <p class="band-blurb">${esc(data.band_blurb || "")}</p>
            <div class="counts">
              <div class="count"><div class="n" style="color:#2e6b4e">${counts.pass || 0}</div><div class="l">pass</div></div>
              <div class="count"><div class="n" style="color:#a2681c">${counts.partial || 0}</div><div class="l">partial</div></div>
              <div class="count"><div class="n" style="color:#a32b33">${counts.fail || 0}</div><div class="l">fail</div></div>
              <div class="count"><div class="n" style="color:#7a828c">${counts.na || 0}</div><div class="l">n/a</div></div>
            </div>
            <div class="rail-meta">
              <div><span>verified</span><b>${stats.evidence_verified || 0} / ${stats.checks || 12}</b></div>
              <div><span>audit</span><b>${stats.elapsed_s || 0}s</b></div>
              <div><span>model</span><b>${esc(stats.model || "rules only")}</b></div>
              <div><span>engine</span><b>${esc(data.engine || "ReproCheck")}</b></div>
            </div>
            <nav class="rail-index">
              <div class="rail-index-title">The twelve checks</div>
              <ol>
                ${(data.checks || []).map((c, i) => `
                <li><a href="#check-${esc(c.id)}">
                  <span class="dot" style="background:${VERDICT_COLOR[c.verdict] || "#c9c3b4"}"></span>
                  <span class="n">${String(i + 1).padStart(2, "0")}</span>
                  <span class="t">${esc(c.title)}</span>
                </a></li>`).join("")}
              </ol>
            </nav>
          </div>
        </aside>

        <div class="main">
          <div class="report-head reveal">
            <div class="kicker">${esc(typeLabel())} &middot; ${paper.pages || "?"} pages</div>
            <h1>${esc(paper.title || "Untitled paper")}</h1>
            <p class="summary">${esc(data.summary)}</p>
            <div class="meta-row">
              <span class="meta-chip ok"><b>${stats.evidence_verified || 0}/${stats.checks || 12}</b> verdicts carry verified evidence</span>
              <span class="meta-chip"><b>${stats.evidence_quoted || 0}</b> quotes checked</span>
              <span class="meta-chip">${esc(stats.model || "rules only")}</span>
            </div>
          </div>

          ${data.top_fixes && data.top_fixes.length ? `
          <section class="fixes reveal">
            <h3>The three fixes that matter most</h3>
            <ol>
              ${data.top_fixes.map((f) => `<li><b>${esc(f.title)}</b>. ${esc(f.fix)}<span class="w">${f.weight} pts</span></li>`).join("")}
            </ol>
          </section>` : ""}

          <div class="toolbar reveal">
            <span class="title">The twelve checks</span>
            <button class="filter on" data-filter="all">All</button>
            <button class="filter" data-filter="pass">Pass</button>
            <button class="filter" data-filter="partial">Partial</button>
            <button class="filter" data-filter="fail">Fail</button>
          </div>
          <div class="cards" id="checks">
            ${(data.checks || []).map(cardHtml).join("")}
          </div>

          ${data.claims && data.claims.length ? `
          <div class="toolbar reveal" style="margin-top:56px"><span class="title">Claims vs evidence</span></div>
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
              Twelve checks, weighted to 100. Pass is 1.0, partial 0.5, fail 0; not-applicable checks leave the denominator.
            </div>
            <div>
              <h5>How evidence is verified</h5>
              Every quote is normalized and searched in the paper, exact first, then fuzzy with an 0.82 similarity floor. Below that it is reported as unverified.
            </div>
            <div>
              <h5>What this is not</h5>
              A reading of the paper, not a re-execution. It cannot tell you the code runs, only whether the paper gives you what running it would need.
            </div>
          </section>

          <div class="report-footer">
            <div>Generated ${esc(data.generated_at || "")} &middot; ${esc(data.id || "")}</div>
            <div>${esc(paper.source || paper.filename || "")}</div>
          </div>
        </div>
      </div>`;

    $("#report").innerHTML = html;

    const meter = $(".meter");
    const num = $("#score-num");
    requestAnimationFrame(() => {
      if (meter) meter.style.strokeDashoffset = meter.dataset.target;
    });
    const target = Number(num && num.dataset.target) || 0;
    if (num) {
      const started = performance.now();
      const tick = (now) => {
        const p = Math.min(1, (now - started) / 1100);
        const eased = 1 - Math.pow(1 - p, 3);
        num.textContent = String(Math.round(target * eased));
        if (p < 1) requestAnimationFrame(tick);
      };
      requestAnimationFrame(tick);
    }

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
      }, 700);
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
