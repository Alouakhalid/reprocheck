"""Audit orchestration: extract, detect, read with the model, verify, score."""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from difflib import SequenceMatcher

from . import __version__
from .checks import CHECKS, CHECK_BY_ID, TOTAL_WEIGHT, band_for, score_from
from .extract import (
    Document,
    build_excerpts,
    find_page,
    load_document,
    normalize_for_match,
)
from .llm import Groq, LLMError
from .signals import conflicts as find_conflicts
from .signals import detect as detect_signals

SCHEMA_VERSION = "1.0"

SYSTEM_PROMPT = (
    "You are ReproCheck, a meticulous reproducibility auditor for scientific papers. "
    "You judge only what the paper itself states. You never assume the authors did something "
    "they did not write down, and you never reward confident prose. "
    "Every verdict must carry a verbatim quote copied exactly from the supplied text, "
    "8 to 40 words, with the page number from the nearest [p.N] marker. "
    "If the paper does not address a check, use verdict 'fail' and an empty quote. "
    "Be specific to this paper: no generic advice."
)


@dataclass
class AuditOptions:
    use_llm: bool = True
    max_excerpt_chars: int = 20000
    model_chain: list = field(default_factory=list)
    max_claims: int = 4
    verify_threshold: float = 0.82


def _now():
    return datetime.now(timezone.utc).astimezone()


def _iso(dt):
    return dt.isoformat(timespec="seconds")


def _new_id(source: str) -> str:
    seed = f"{source}-{time.time()}-{os.urandom(4).hex()}"
    return "rc_" + hashlib.sha256(seed.encode()).hexdigest()[:12]


# --------------------------------------------------------------------------
# evidence verification
# --------------------------------------------------------------------------

def verify_quote(quote: str, doc: Document, threshold: float = 0.82) -> dict:
    """Check that a quote really appears in the paper. Returns method and ratio."""
    if not quote or len(quote.strip()) < 15:
        return {"verified": False, "method": "empty", "ratio": 0.0}

    parts = [p for p in re.split(r"\s*(?:\.\.\.|…)\s*", quote) if len(p.strip()) > 12] or [quote]
    ratios = []
    for part in parts:
        result = _verify_part(part, doc, threshold)
        ratios.append(result)
    if all(r["verified"] for r in ratios):
        method = "exact" if all(r["method"] == "exact" for r in ratios) else "fuzzy"
        return {"verified": True, "method": method, "ratio": round(min(r["ratio"] for r in ratios), 3)}
    worst = min(ratios, key=lambda r: r["ratio"])
    return {"verified": False, "method": worst["method"], "ratio": worst["ratio"]}


def _token_index(doc: Document):
    """Word list and positions, built once per document."""
    cached = getattr(doc, "_token_index", None)
    if cached is not None:
        return cached
    tokens = normalize_for_match(doc.body_text()).split()
    positions: dict[str, list[int]] = {}
    for i, token in enumerate(tokens):
        positions.setdefault(token, []).append(i)
    doc._token_index = (tokens, positions)
    return doc._token_index


def _verify_part(quote: str, doc: Document, threshold: float) -> dict:
    q = normalize_for_match(quote)
    if len(q) < 15:
        return {"verified": False, "method": "too_short", "ratio": 0.0}
    full = normalize_for_match(doc.body_text())
    if q in full:
        return {"verified": True, "method": "exact", "ratio": 1.0}

    q_tokens = q.split()[:60]
    tokens, positions = _token_index(doc)

    anchors = []
    for offset, token in enumerate(q_tokens):
        spots = positions.get(token) or []
        if len(token) > 3 and spots:
            anchors.append((len(spots), offset, token))
    if not anchors:
        return {"verified": False, "method": "failed", "ratio": 0.0}
    _, anchor_offset, anchor = min(anchors)

    best = 0.0
    for pos in positions[anchor][:80]:
        start = pos - anchor_offset
        if start < 0:
            continue
        window = " ".join(tokens[start: start + len(q_tokens) + 6])
        ratio = SequenceMatcher(None, q, window).ratio()
        if ratio > best:
            best = ratio
            if best >= 0.99:
                break
    return {"verified": best >= threshold, "method": "fuzzy" if best >= threshold else "failed", "ratio": round(best, 3)}


# --------------------------------------------------------------------------
# prompt
# --------------------------------------------------------------------------

def build_messages(doc: Document, excerpts: str, max_claims: int = 4, checks=None,
                   include_claims: bool = True):
    subset = list(checks) if checks else list(CHECKS)
    check_lines = []
    for i, c in enumerate(subset, start=1):
        check_lines.append(
            f"{i}. {c.id} ({c.weight} pts, group {c.group}): {c.question} "
            f"PASS means: {c.pass_means} PARTIAL means: partly stated. FAIL means: {c.fail_means}"
        )
    user = (
        f"PAPER TITLE: {doc.title}\n"
        f"PAGES: {len(doc.pages)}\n\n"
        "EXCERPTS (page markers look like [p.N]):\n"
        f"{excerpts}\n\n"
        "CHECKS TO JUDGE:\n" + "\n".join(check_lines) + "\n\n"
        "Return one JSON object with exactly this shape:\n"
        '{"paper_type": "empirical|theoretical|systems|survey|benchmark|other",\n'
        ' "summary": "2 sentences on what this paper does and how reproducible it is",\n'
        ' "checks": [{"id": "code_availability", "verdict": "pass|partial|fail|na", '
        '"quote": "verbatim text from the paper", "page": 3, "reason": "one sentence", '
        '"fix": "one concrete sentence the authors could do"}],\n'
        ' "claims": [{"claim": "headline claim", "supported": "yes|partly|no", '
        '"quote": "verbatim support or contradiction", "page": 3, "why": "one sentence"}]}\n\n'
        "RULES:\n"
        f"- Include all {len(subset)} check ids listed above, exactly once each.\n"
        "- 'na' only when a check genuinely cannot apply to this kind of paper.\n"
        "- A quote must be copied from the excerpts. Never paraphrase inside a quote. Use \"\" when the paper says nothing.\n"
        "- reason and fix must be specific to this paper, not generic advice.\n"
        + (f"- claims: at most {max_claims} headline empirical claims, judged against the paper's own results.\n"
           if include_claims else "- claims: return an empty list.\n")
        + "- Output JSON only. No prose before or after."
    )
    return [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": user}]




def _is_rate_error(exc) -> bool:
    text = str(exc)
    return "429" in text or "OTPM" in text or "too large" in text.lower()


def _call_with_patience(llm, messages, max_tokens, tries=3):
    last = None
    for attempt in range(tries):
        try:
            return llm.chat_json(messages, max_tokens=max_tokens, temperature=0.0)[0]
        except Exception as exc:  # noqa: BLE001
            last = exc
            if attempt == tries - 1 or not _is_rate_error(exc):
                raise
            time.sleep(62)
    raise last


def _read_paper_batched(llm, doc, excerpts, max_claims):
    """Read the paper in small batches.

    Free Groq tiers cap output tokens per minute, so one request asking for all
    twelve judgments is refused. Three checks per call stays under the cap, and
    a rate-limit reply is waited out rather than dropped.
    """
    try:
        whole = _call_with_patience(llm, build_messages(doc, excerpts, max_claims), 6000)
        if len(whole.get("checks") or []) >= len(CHECKS) - 1:
            return whole
    except Exception:
        pass

    data = {"checks": [], "claims": []}
    size = 3
    for start in range(0, len(CHECKS), size):
        batch = CHECKS[start:start + size]
        messages = build_messages(doc, excerpts, max_claims=0, checks=batch, include_claims=False)
        part = _call_with_patience(llm, messages, 900)
        data["checks"] = list(data.get("checks") or []) + list(part.get("checks") or [])

    if max_claims:
        messages = build_messages(doc, excerpts, max_claims=max_claims, checks=CHECKS[:1],
                                  include_claims=True)
        part = _call_with_patience(llm, messages, 900)
        data["claims"] = part.get("claims") or []
        for key in ("paper_type", "summary"):
            if part.get(key):
                data[key] = part[key]
    return data


# --------------------------------------------------------------------------
# merging
# --------------------------------------------------------------------------

_CUT = re.compile(
    r"(\b(?:Figure|Fig\.|Table|Algorithm|Appendix|References)\s*\d)"
    r"|(\b\d+(?:\.\d+)*\s+[A-Z][A-Z]{3,}\b)"
)


def _tidy_quote(text: str) -> str:
    """Drop caption, section-heading and formula tails that get glued onto a quote."""
    if not text:
        return ""
    m = _CUT.search(text)
    if m and m.start() > 30:
        text = text[: m.start()]
    text = text.strip()
    # a sentence that ends mid-formula is not quotable prose
    if text and text[-1] not in ".!?\"'”":
        cut = max(text.rfind(". "), text.rfind(".”"))
        if cut > 40:
            text = text[: cut + 1]
    return text.strip()


def _prose_ok(text: str) -> bool:
    """True when a quote reads as prose rather than a stray formula fragment."""
    if not text:
        return False
    letters = sum(1 for ch in text if ch.isalpha())
    visible = sum(1 for ch in text if not ch.isspace())
    if visible < 20:
        return False
    if letters / visible < 0.62:
        return False
    symbols = sum(1 for ch in text if ch in "=^{}[]|\\<>~$")
    return symbols / max(1, len(text)) < 0.06


def _fallback_fix(check, verdict):
    if verdict == "pass":
        return ""
    return getattr(check, "fix_hint", "") or f"Report what a replicator needs for {check.title.lower()}."


def merge_check(check, model_entry, signal, doc, threshold):
    """Combine the model's reading with the rule-based signal."""
    model_entry = model_entry or {}
    verdict = (model_entry.get("verdict") or "").strip().lower()
    quote = (model_entry.get("quote") or "").strip()
    reason = (model_entry.get("reason") or "").strip()
    fix = (model_entry.get("fix") or "").strip()

    verify = {"verified": False, "method": "none", "ratio": 0.0}
    source = "rules"
    confidence = "low"

    if verdict in ("pass", "partial", "fail", "na"):
        source = "model"
        if quote:
            verify = verify_quote(quote, doc, threshold)
        if verify["verified"]:
            confidence = "high" if (signal.get("hint") in ("unknown", None) or signal.get("hint") == verdict) else "medium"
        else:
            confidence = "low"
            if quote:
                # keep the reading but say plainly that the quote was not found
                reason = (reason + " (quote could not be located in the paper)").strip()
    else:
        hint = signal.get("hint")
        verdict = hint if hint in ("pass", "partial", "fail") else "fail"
        evidence = signal.get("evidence") or []
        quote = evidence[0]["quote"] if evidence else ""
        reason = signal.get("reason") or "Nothing in the paper addresses this."
        verify = {"verified": bool(quote), "method": "rules" if quote else "none", "ratio": 1.0 if quote else 0.0}

    quote = _tidy_quote(quote)

    # a formula fragment is not a quotable sentence: fall back to the rule layer's evidence
    if quote and not _prose_ok(quote):
        alt = (signal.get("evidence") or [])
        if alt and _prose_ok(alt[0]["quote"]):
            quote = alt[0]["quote"]
            verify = {"verified": True, "method": "rules", "ratio": 1.0}
            confidence = "medium"
        else:
            quote = ""

    if verdict == "fail" and not quote and signal.get("hint") in ("fail", "unknown", None):
        verify = {"verified": True, "method": "absence", "ratio": 1.0}
        confidence = "medium"
        if not reason:
            reason = "The paper does not address this check."

    page = 0
    try:
        page = int(model_entry.get("page") or 0)
    except (TypeError, ValueError):
        page = 0
    if quote and (page <= 0 or page > len(doc.pages)):
        page = find_page(doc, quote)

    if fix.strip().lower().rstrip(".") in ("", "none", "none needed", "n/a", "na", "-"):
        fix = _fallback_fix(check, verdict) if verdict in ("partial", "fail") else ""
    if not reason:
        reason = signal.get("reason") or ""

    return {
        "id": check.id,
        "title": check.title,
        "group": check.group,
        "weight": check.weight,
        "question": check.question,
        "why": check.why,
        "verdict": verdict,
        "confidence": confidence,
        "source": source,
        "quote": quote,
        "page": page,
        "reason": reason,
        "fix": fix,
        "evidence_verified": bool(verify.get("verified")),
        "verify": verify,
        "rules": {
            "hint": signal.get("hint"),
            "reason": signal.get("reason"),
            "evidence": (signal.get("evidence") or [])[:2],
        },
    }


def merge_claims(model_claims, doc, threshold, limit):
    out = []
    for item in (model_claims or [])[:limit]:
        if not isinstance(item, dict):
            continue
        quote = (item.get("quote") or "").strip()
        verify = verify_quote(quote, doc, threshold) if quote else {"verified": False, "method": "none", "ratio": 0.0}
        page = 0
        try:
            page = int(item.get("page") or 0)
        except (TypeError, ValueError):
            page = 0
        if quote and (page <= 0 or page > len(doc.pages)):
            page = find_page(doc, quote)
        out.append({
            "claim": (item.get("claim") or "").strip(),
            "supported": (item.get("supported") or "unclear").strip().lower(),
            "quote": quote,
            "page": page,
            "why": (item.get("why") or "").strip(),
            "verified": bool(verify.get("verified")),
            "verify": verify,
        })
    return out


# --------------------------------------------------------------------------
# main entry
# --------------------------------------------------------------------------

def run_audit(path: str, source: str = "", filename: str = "", llm: Groq | None = None,
              options: AuditOptions | None = None, progress=None) -> dict:
    options = options or AuditOptions()
    started = time.time()
    warnings = []

    def say(stage, message, pct):
        if progress:
            try:
                progress(stage, message, pct)
            except Exception:
                pass

    say("extract", "Reading the PDF", 8)
    doc = load_document(path)
    if doc.char_count < 1200:
        raise ValueError("This PDF has almost no extractable text. Scanned papers are not supported yet.")

    say("signals", "Scanning for deterministic signals", 22)
    signals = detect_signals(doc)
    signal_count = sum(len(s.get("counts") or {}) for s in signals.values())

    excerpts = build_excerpts(doc, options.max_excerpt_chars)
    model_entries = {}
    model_claims = []
    summary = ""
    paper_type = ""
    model_name = ""
    llm_error = ""

    if options.use_llm and llm is not None and llm.available:
        say("read", "Reading the paper with the model", 38)
        try:
            data = _read_paper_batched(llm, doc, excerpts, options.max_claims)
            paper_type = (data.get("paper_type") or "").strip()
            summary = (data.get("summary") or "").strip()
            for entry in data.get("checks") or []:
                if isinstance(entry, dict) and entry.get("id"):
                    model_entries[str(entry["id"]).strip()] = entry
            model_claims = data.get("claims") or []
            model_name = llm.last_model or ""
        except LLMError as exc:
            llm_error = str(exc)[:300]
            warnings.append("Model pass unavailable, so this audit uses the rule-based layer only: " + llm_error)
    else:
        warnings.append("Model pass disabled, so this audit uses the rule-based layer only.")

    say("verify", "Verifying every quote against the text", 66)
    checks = []
    for check in CHECKS:
        checks.append(merge_check(check, model_entries.get(check.id), signals.get(check.id) or {}, doc, options.verify_threshold))

    claims = merge_claims(model_claims, doc, options.verify_threshold, options.max_claims)

    # the honesty check reads from the claims block when the model skipped it
    honesty = next(c for c in checks if c["id"] == "claim_evidence")
    if claims:
        supported = [c["supported"] for c in claims]
        if supported.count("no") >= 1:
            honesty.update({"verdict": "fail", "source": "model", "confidence": "medium",
                            "reason": "At least one headline claim is not supported by the paper's own results.",
                            "quote": next(c["quote"] for c in claims if c["supported"] == "no" and c["quote"]) if any(c["quote"] for c in claims if c["supported"] == "no") else "",
                            "evidence_verified": any(c["verified"] for c in claims if c["supported"] == "no")})
        elif supported.count("partly") >= 1:
            honesty.update({"verdict": "partial", "source": "model", "confidence": "medium",
                            "reason": "At least one headline claim is only partly supported by the results shown.",
                            "evidence_verified": any(c["verified"] for c in claims if c["supported"] == "partly")})
        elif supported and all(s == "yes" for s in supported):
            honesty.update({"verdict": "pass", "source": "model", "confidence": "medium",
                            "reason": "Every extracted headline claim is supported by a quoted result.",
                            "evidence_verified": all(c["verified"] for c in claims)})

    say("score", "Scoring", 84)
    score, counted_weight = score_from(checks)
    band, band_blurb = band_for(score)
    counts = {k: sum(1 for c in checks if c["verdict"] == k) for k in ("pass", "partial", "fail", "na")}
    verified = sum(1 for c in checks if c["evidence_verified"])
    quoted = sum(1 for c in checks if c["quote"])
    conflict_list = find_conflicts(signals, {c["id"]: c for c in checks})
    top_fixes = sorted(
        [c for c in checks if c["verdict"] in ("fail", "partial") and c["fix"]],
        key=lambda c: (c["verdict"] != "fail", -c["weight"]),
    )[:3]

    if not summary:
        summary = (
            f"{score}/100 on reproducibility. "
            f"{counts['pass']} of {len(CHECKS)} checks pass, {counts['fail']} fail."
        )

    result = {
        "schema_version": SCHEMA_VERSION,
        "engine": f"ReproCheck {__version__}",
        "id": _new_id(source or filename or doc.title),
        "generated_at": _iso(_now()),
        "paper": {
            "title": doc.title,
            "source": source,
            "filename": filename,
            "pages": len(doc.pages),
            "characters": doc.char_count,
            "paper_type": paper_type or "unknown",
        },
        "score": score,
        "counted_weight": counted_weight,
        "total_weight": TOTAL_WEIGHT,
        "band": band,
        "band_blurb": band_blurb,
        "summary": summary,
        "counts": counts,
        "checks": checks,
        "claims": claims,
        "conflicts": conflict_list,
        "top_fixes": [{"title": c["title"], "fix": c["fix"], "weight": c["weight"], "verdict": c["verdict"]} for c in top_fixes],
        "stats": {
            "evidence_verified": verified,
            "evidence_quoted": quoted,
            "checks": len(CHECKS),
            "deterministic_signal_groups": signal_count,
            "model": model_name,
            "model_calls": getattr(llm, "calls", 0) if llm else 0,
            "prompt_tokens": getattr(llm, "prompt_tokens", 0) if llm else 0,
            "completion_tokens": getattr(llm, "completion_tokens", 0) if llm else 0,
            "elapsed_s": round(time.time() - started, 1),
            "excerpt_chars": len(excerpts),
        },
        "warnings": warnings,
    }
    say("done", "Report ready", 100)
    return result


def audit_bytes(data: bytes, filename: str = "paper.pdf", source: str = "", **kwargs) -> dict:
    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as fh:
        fh.write(data)
        path = fh.name
    try:
        return run_audit(path, source=source, filename=filename, **kwargs)
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass


def audit_arxiv(arxiv_id: str, **kwargs) -> dict:
    import urllib.request

    clean = re.sub(r"[^0-9v\.]", "", arxiv_id)
    url = f"https://arxiv.org/pdf/{clean}"
    req = urllib.request.Request(url, headers={"User-Agent": "ReproCheck/1.0 (reproducibility audit)"})
    with urllib.request.urlopen(req, timeout=120) as resp:
        data = resp.read()
    return audit_bytes(data, filename=f"{clean}.pdf", source=url, **kwargs)
