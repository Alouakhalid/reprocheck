"""Deterministic detectors.

These run before the model and give every check an independent, rule-based
reading. When the rules and the model disagree the report shows both instead
of quietly trusting one.
"""

from __future__ import annotations

import re

from .checks import CHECKS
from .extract import Document, clean_text

CODE_HOSTS = (
    r"github\.com|gitlab\.com|bitbucket\.org|huggingface\.co|zenodo\.org|figshare\.com|"
    r"anonymous\.4open\.science|openreview\.net/attachment|pypi\.org|codeocean\.com|"
    r"colab\.research\.google\.com|kaggle\.com"
)

PATTERNS = {
    "code_link": re.compile(r"(?:https?://)?(?:" + CODE_HOSTS + r")/[^\s)\]\},;]+", re.I),
    "code_on_request": re.compile(r"(?:code|source code|implementation|data)[^.]{0,90}(?:available|provided|shared)[^.]{0,40}(?:upon|on|by) request", re.I),
    "code_future": re.compile(r"(?:code|implementation)[^.]{0,80}(?:will be (?:released|made available)|is (?:being )?released|coming soon)", re.I),
    "code_mention": re.compile(r"\b(?:we (?:release|open[- ]source)|open[- ]sourced|publicly available|open[- ]source (?:code|implementation))\b", re.I),
    "seed": re.compile(r"\b(?:random seeds?|seeds? (?:of|was|were|value)|we seed|fixed seed|seed(?:ed)? (?:with|to)|set the seed|deterministic)\b", re.I),
    "hyper": re.compile(r"\b(?:learning rate|batch size|mini-?batch|epochs?|optimizer|adam|adamw|sgd|weight decay|dropout|warmup|schedule|gradient clipping|momentum)\b", re.I),
    "env": re.compile(r"\b(?:pytorch|tensorflow|jax|flax|mxnet|keras|cuda|cuDNN|python 3\.\d+|v100|a100|h100|a6000|rtx \d{4}|tpu(?: v\d)?|gpu model|nvidia)\b", re.I),
    "compute": re.compile(r"\b(?:\d+(?:\.\d+)?\s*(?:gpu|tpu|v100|a100)[- ]?hours?|gpu[- ]hours?|training (?:took|time)|wall[- ]clock|compute budget|gpu days?)\b", re.I),
    "splits": re.compile(r"(?:\btrain(?:ing)?[/ ](?:set|split|data)\b|\bvalidation set\b|\btest set\b|\bheld[- ]out\b|\bk-?fold\b|\bcross[- ]validation\b|\bsplit(?:s)? (?:of|into) \d|\d+/\d+/\d+ split|\bdata preprocessing\b|\bwe (?:filter|remove|exclude)\b)", re.I),
    "uncertainty": re.compile(r"(?:standard deviation|std\.?\s*dev|confidence interval|\d+%\s*ci\b|error bars?|±\s*\d|\+/-\s*\d|p\s*[<=]\s*0?\.\d+|statistical(?:ly)? significan|significance test|bootstrap(?:ped)? (?:confidence|interval)|interquartile range)", re.I),
    "runs": re.compile(r"\b(?:\d+\s*(?:independent\s*)?(?:runs|seeds|trials|repetitions)|averaged over \d+|mean (?:and standard deviation )?(?:over|of) \d+|we (?:ran|run|repeat(?:ed)?)\b[^.]{0,40}\b\d+)\b", re.I),
    "artifact": re.compile(r"\b(?:reproducibility (?:statement|checklist)|artifact (?:evaluation|appendix|statement)|neurips (?:paper )?checklist|code and data availability|ethics statement|broader impact)\b", re.I),
    "baselines": re.compile(r"\b(?:baselines?|we compare (?:to|with|against)|compared (?:to|with|against)|state[- ]of[- ]the[- ]art|sota|oracle|control (?:method|condition))\b", re.I),
    "public_data": re.compile(r"\b(?:imagenet|cifar|mnist|coco|squad|glue|superglue|wikitext|c4|the pile|common crawl|openwebtext|librispeech|wmt|kitti|nuscenes|pubmed|mimic|celeba|imdb|yelp|amazon reviews|huggingface datasets?|kaggle)\b", re.I),
    "restricted_data": re.compile(r"\b(?:proprietary|confidential|internal (?:data|dataset)|licen[cs]ed data|data (?:cannot|can't) be (?:shared|released)|under (?:a )?nda|patient data)\b", re.I),
}

_HINT_RULES = {
    "code_availability": [
        ("pass", "code_link", "A repository or artifact link appears in the paper."),
        ("partial", "code_on_request", "Code is offered only on request."),
        ("partial", "code_future", "Code is promised for release but is not released in the paper."),
        ("partial", "code_mention", "The paper says code is available without a resolvable location."),
    ],
    "data_availability": [
        ("pass", "public_data", "Named public datasets are used."),
        ("partial", "restricted_data", "Data access is restricted or proprietary."),
        ("partial", "code_on_request", "Data is offered only on request."),
    ],
    "seeds": [("pass", "seed", "Seeds or determinism settings are mentioned.")],
    "hyperparameters": [("pass", "hyper", "Training settings are discussed.")],
    "environment": [("pass", "env", "Software or hardware is named.")],
    "compute": [("pass", "compute", "A compute figure appears.")],
    "data_splits": [("pass", "splits", "Splits or preprocessing are described.")],
    "metrics_uncertainty": [("pass", "uncertainty", "A measure of spread or significance appears.")],
    "baselines": [("pass", "baselines", "Baselines or comparisons are discussed.")],
    "runs_variance": [("pass", "runs", "Repeated runs or seeds are reported.")],
    "artifact_statement": [("pass", "artifact", "An explicit reproducibility or artifact statement appears.")],
}

# a single mention is weak evidence for these: require several distinct hits
_MIN_HITS = {
    "hyperparameters": 3,
    "environment": 2,
    "data_splits": 2,
    "baselines": 2,
    "metrics_uncertainty": 1,
}


def _sentence_around(text: str, start: int, end: int, max_len: int = 320) -> str:
    """Grow a match to the sentence that contains it."""
    left = 0
    for mark in (". ", ".\n", "? ", "! ", "; "):
        idx = text.rfind(mark, 0, start)
        if idx > left:
            left = idx + len(mark)
    rights = [text.find(mark, end) for mark in (". ", ".\n", "? ", "! ")]
    rights = [r for r in rights if r != -1]
    right = min(rights) + 1 if rights else min(len(text), end + 180)
    snippet = text[left:right].strip()
    if len(snippet) > max_len:
        snippet = snippet[:max_len].rsplit(" ", 1)[0] + "..."
    return snippet


def _snippets(doc: Document, regex: re.Pattern, limit: int = 3, width: int = 150):
    found = []
    seen = set()
    for pno, page in enumerate(doc.pages, start=1):
        for m in regex.finditer(page):
            snippet = clean_text(_sentence_around(page, m.start(), m.end())).replace("\n", " ")
            if snippet[:1].islower() or snippet[:1].isdigit():
                if ", " in snippet[:70]:
                    snippet = snippet.split(", ", 1)[1]
                elif " " in snippet:
                    snippet = snippet.split(" ", 1)[1]
                if snippet[:1].isalpha():
                    snippet = snippet[:1].upper() + snippet[1:]
            if m.group(0).lower() not in snippet.lower():
                lo = max(0, m.start() - 90)
                snippet = clean_text(page[lo:min(len(page), m.end() + 110)]).replace("\n", " ")
            key = snippet[:60].lower()
            if key in seen:
                continue
            seen.add(key)
            found.append({"quote": snippet, "page": pno})
            if len(found) >= limit:
                return found
    return found


def detect(doc: Document) -> dict:
    """Return per-check deterministic hints with their evidence."""
    body = doc.body_text()
    raw = {name: _snippets(doc, rx) for name, rx in PATTERNS.items()}
    counts = {name: len(rx.findall(body)) for name, rx in PATTERNS.items()}

    signals = {}
    for check_id, rules in _HINT_RULES.items():
        hint, source, reason = "unknown", None, ""
        evidence = []
        for verdict, pattern_name, explanation in rules:
            hits = counts.get(pattern_name, 0)
            minimum = _MIN_HITS.get(check_id, 1)
            if pattern_name == "code_link" and hits:
                minimum = 1
            if hits >= minimum:
                hint, source, reason = verdict, pattern_name, explanation
                evidence = raw.get(pattern_name, [])[:3]
                break
        if hint == "unknown":
            # explicit absence is itself a finding
            if check_id in ("code_availability", "seeds", "runs_variance", "compute", "artifact_statement"):
                hint = "fail"
                reason = "Nothing in the paper addresses this."
        signals[check_id] = {
            "hint": hint,
            "matched": source,
            "reason": reason,
            "evidence": evidence,
            "counts": {k: v for k, v in counts.items() if v},
        }
    for check in CHECKS:
        signals.setdefault(check.id, {"hint": "unknown", "matched": None, "reason": "", "evidence": [], "counts": {}})
    return signals


def conflicts(signals: dict, verdicts: dict) -> list:
    """Checks where the rules and the model disagree, and both are confident."""
    out = []
    for check_id, signal in signals.items():
        verdict = (verdicts.get(check_id) or {}).get("verdict")
        if not verdict or signal.get("hint") in ("unknown", None):
            continue
        if signal.get("hint") == verdict:
            continue
        strong = {"pass", "fail"}
        if signal.get("hint") in strong and verdict in strong:
            out.append({
                "check": check_id,
                "rules_say": signal.get("hint"),
                "model_says": verdict,
                "rules_reason": signal.get("reason"),
            })
    return out
