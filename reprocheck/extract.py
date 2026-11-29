"""PDF ingestion: clean text, page map, section map, model excerpts."""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass, field

MAX_EXCERPT_CHARS = 20000


# --------------------------------------------------------------------------
# text cleaning
# --------------------------------------------------------------------------

def clean_text(raw: str) -> str:
    if not raw:
        return ""
    s = raw.replace("\u00ad", "")
    s = s.replace("\ufb01", "fi").replace("\ufb02", "fl").replace("\ufb00", "ff")
    for dash in ("\u2010", "\u2011", "\u2012", "\u2013", "\u2014", "\u2212"):
        s = s.replace(dash, "-")
    s = s.replace("\u2019", "'").replace("\u2018", "'")
    s = s.replace("\u201c", '"').replace("\u201d", '"')
    s = re.sub(r"-\s*\n\s*(?=[a-z])", "", s)          # de-hyphenate wrapped words
    s = re.sub(r"[ \t\u00a0]+", " ", s)
    s = re.sub(r"\n\s*\n\s*\n+", "\n\n", s)
    return s.strip()


def normalize_for_match(text: str) -> str:
    """Loose normalization used only for evidence matching."""
    t = text.lower()
    for dash in ("\u2010", "\u2011", "\u2012", "\u2013", "\u2014", "\u2212"):
        t = t.replace(dash, "-")
    t = t.replace("\u00a0", " ")
    t = t.replace("\u2019", "'").replace("\u2018", "'")
    t = re.sub(r"-\s*\n\s*", "", t)
    t = re.sub(r"[^a-z0-9%.,:;/+=<>()\[\]' -]+", " ", t)
    t = re.sub(r"\s+", " ", t)
    return t.strip()


# --------------------------------------------------------------------------
# loaders
# --------------------------------------------------------------------------

def _load_pymupdf(path: str):
    import pymupdf  # type: ignore

    doc = pymupdf.open(path)
    pages = [page.get_text("text") for page in doc]
    meta = dict(doc.metadata or {})
    doc.close()
    return pages, meta


def _load_pdftotext(path: str):
    out = subprocess.run(
        ["pdftotext", "-layout", str(path), "-"],
        capture_output=True, text=True, timeout=180,
    )
    if out.returncode != 0:
        raise RuntimeError(out.stderr[:300] or "pdftotext failed")
    return out.stdout.split("\f"), {}


def _load_pypdf(path: str):
    from pypdf import PdfReader  # type: ignore

    reader = PdfReader(path)
    return [(page.extract_text() or "") for page in reader.pages], {}


def load_pages(path: str):
    errors = []
    for loader in (_load_pymupdf, _load_pdftotext, _load_pypdf):
        try:
            pages, meta = loader(path)
            if pages and sum(len(p.strip()) for p in pages) > 500:
                return [clean_text(p) for p in pages], meta
            errors.append(f"{loader.__name__}: no usable text")
        except Exception as exc:  # pragma: no cover - loader specific
            errors.append(f"{loader.__name__}: {exc}")
    raise RuntimeError("Could not read this PDF. " + " | ".join(errors))


# --------------------------------------------------------------------------
# sections
# --------------------------------------------------------------------------

_COMPACT_HEADINGS = {
    "abstract": "abstract",
    "introduction": "introduction",
    "relatedwork": "related work", "background": "related work", "priorwork": "related work",
    "method": "method", "methods": "method", "methodology": "method", "ourmethod": "method",
    "approach": "method", "ourapproach": "method", "proposedmethod": "method",
    "proposedapproach": "method", "architecture": "method", "model": "method",
    "experiments": "experiments", "experiment": "experiments", "experimentalsetup": "experiments",
    "setup": "experiments", "implementationdetails": "experiments", "trainingdetails": "experiments",
    "experimentalresults": "experiments",
    "results": "results", "evaluation": "results", "analysis": "results", "ablation": "results",
    "ablationstudy": "results", "discussion": "results", "mainresults": "results",
    "conclusion": "conclusion", "conclusions": "conclusion", "concludingremarks": "conclusion",
    "summary": "conclusion",
    "limitations": "limitations", "broaderimpact": "limitations", "ethicsstatement": "limitations",
    "reproducibility": "reproducibility", "reproducibilitystatement": "reproducibility",
    "artifact": "reproducibility", "artifacts": "reproducibility",
    "codeanddataavailability": "reproducibility", "dataavailability": "reproducibility",
    "references": "references", "bibliography": "references",
    "appendix": "appendix", "appendices": "appendix", "supplementarymaterial": "appendix",
    "supplementary": "appendix",
}

_SECTION_ORDER = ["abstract", "introduction", "related work", "method", "experiments",
                  "results", "conclusion", "limitations", "reproducibility", "references", "appendix"]


def _heading_key(line: str):
    s = line.strip()
    if not s or len(s) > 90:
        return None
    if re.search(r"[.?!]$", s) and len(s) > 30:
        return None
    compact = re.sub(r"[\s\.\-\u2013\u2014:,()]+", "", s).lower()
    compact = re.sub(r"^\d+(?:\.\d+)*", "", compact)
    if not compact or compact.isdigit():
        return None
    if compact in _COMPACT_HEADINGS:
        return _COMPACT_HEADINGS[compact]
    for key, canon in _COMPACT_HEADINGS.items():
        if len(compact) <= len(key) + 2 and compact.startswith(key):
            return canon
    return None


def split_sections(pages):
    rows = []
    for pno, page in enumerate(pages, start=1):
        for line in page.splitlines():
            rows.append((pno, line))

    buckets: dict[str, list] = {"preamble": []}
    current = "preamble"
    last_key = None
    for pno, line in rows:
        key = _heading_key(line)
        if key and key != last_key:
            current = key
            last_key = key
            buckets.setdefault(current, []).append((pno, line))
            continue
        if key and key == last_key:
            # repeated running header, not a new section
            continue
        buckets.setdefault(current, []).append((pno, line))

    sections = {}
    for name, items in buckets.items():
        text = clean_text("\n".join(t for _, t in items))
        section_pages = sorted({p for p, t in items if t.strip()})
        sections[name] = {"text": text, "pages": section_pages}
    return sections


_NOTICE = re.compile(
    r"(permission|attribution|copyright|hereby grants|all rights reserved|journalistic|"
    r"scholarly works|reproduce the tables|preprint|under review|workshop)", re.I)


def _looks_like_author_line(line: str) -> bool:
    s = line.strip()
    if "@" in s or re.search(r"\b(university|institute|laborator|inc\.|college|dept)\b", s, re.I):
        return True
    if re.search(r"\d{3,}", s):
        return True
    if len(s) < 70 and re.fullmatch(r"(?:[A-Z][\w.\-]*\s*[*\u2020\u2021\u00b9\u00b2\u00b3\d]*)(?:,\s*[A-Z][\w.\-]*\s*[*\u2020\u2021\u00b9\u00b2\u00b3\d]*)*", s):
        return True
    return False


def _guess_title(pages, meta):
    meta_title = clean_text((meta or {}).get("title") or "")
    if len(meta_title) > 12 and not meta_title.endswith(("-", " ")):
        return meta_title
    if not pages:
        return meta_title or "Untitled paper"
    lines = [ln.strip() for ln in pages[0].splitlines() if ln.strip()]
    buf = []
    for line in lines[:10]:
        if re.match(r"^(abstract|arxiv|doi|preprint)", line, re.I):
            break
        if _NOTICE.search(line) or len(line) > 140:
            continue
        if buf and _looks_like_author_line(line):
            break
        if _heading_key(line):
            break
        buf.append(line)
        if not buf[-1].endswith("-") and len(" ".join(buf)) >= 20:
            break
    title = ""
    for piece in buf:
        if title.endswith("-"):
            title = title[:-1] + piece if piece[:1].isupper() else title + " " + piece
        else:
            title = (title + " " + piece).strip()
    title = re.sub(r"\s+", " ", title).strip(" -")
    if len(title) < 12:
        title = meta_title or title or "Untitled paper"
    return title


# --------------------------------------------------------------------------
# document
# --------------------------------------------------------------------------

@dataclass
class Document:
    title: str
    pages: list
    sections: dict
    meta: dict = field(default_factory=dict)

    @property
    def full_text(self) -> str:
        return "\n\n".join(self.pages)

    @property
    def char_count(self) -> int:
        return sum(len(p) for p in self.pages)

    def body_text(self) -> str:
        """Everything up to the references section."""
        ref = self.sections.get("references")
        if ref and len(ref["text"]) > 400:
            idx = self.full_text.find(ref["text"][:200])
            if idx > 2000:
                return self.full_text[:idx]
        return self.full_text


def load_document(path: str) -> Document:
    pages, meta = load_pages(path)
    sections = split_sections(pages)
    return Document(title=_guess_title(pages, meta), pages=pages, sections=sections, meta=meta)


# --------------------------------------------------------------------------
# excerpts for the model
# --------------------------------------------------------------------------

_ANCHORS = [
    ("experimental setup", r"experimental setup|implementation details|training details|experiment setup|training procedure"),
    ("experiments", r"\bexperiments?\b|we (?:train|evaluate|fine-?tune)"),
    ("hyperparameters", r"hyper-?parameters?|learning rate|batch size|number of epochs"),
    ("results", r"\bresults\b|main results|we report|table \d"),
    ("reproducibility", r"reproducib|artifact|code (?:is|will be) available|release (?:our )?code"),
    ("limitations", r"\blimitations?\b"),
]

_DEFAULT_BUDGET = {"abstract": 2000, "introduction": 1800, "conclusion": 1400}


def _page_index(doc: Document):
    index, offset = [], 0
    for pno, page in enumerate(doc.pages, start=1):
        index.append((offset, offset + len(page), pno))
        offset += len(page) + 2
    return index


def _annotate(doc: Document, start: int, end: int, index=None) -> str:
    """Text between two offsets with [p.N] markers at page boundaries."""
    full = doc.full_text
    start = max(0, min(start, len(full)))
    end = max(start, min(end, len(full)))
    index = index or _page_index(doc)
    out, cursor = [], start
    for p_start, p_end, pno in index:
        if p_end <= start or p_start >= end:
            continue
        a, b = max(start, p_start), min(end, p_end)
        if a > cursor:
            out.append(full[cursor:a])
        out.append(f"\n[p.{pno}] " + full[a:b])
        cursor = b
    if cursor < end:
        out.append(full[cursor:end])
    return re.sub(r"\n{3,}", "\n\n", "".join(out)).strip()


def _first_offset(doc: Document, pattern: str, start: int = 0):
    m = re.compile(pattern, re.I).search(doc.full_text, start)
    return m.start() if m else None


def build_excerpts(doc: Document, budget: int = MAX_EXCERPT_CHARS) -> str:
    """A compact, page-marked bundle of the parts a reproducibility auditor needs."""
    full = doc.full_text
    index = _page_index(doc)
    used_spans: list[tuple[int, int]] = []
    parts: list[str] = []

    def add(label: str, start: int, end: int):
        if end <= start:
            return
        if any(not (end <= a or start >= b) for a, b in used_spans):
            return
        piece = _annotate(doc, start, end, index)
        if len(piece) < 80:
            return
        used_spans.append((start, end))
        parts.append(f"### {label.upper()}\n{piece}")

    # 1. abstract
    abstract = doc.sections.get("abstract")
    if abstract and abstract["text"]:
        off = full.find(abstract["text"][:120])
        add("abstract", off if off > 0 else 0, (off if off > 0 else 0) + _DEFAULT_BUDGET["abstract"])
    else:
        add("abstract", 0, 2000)

    # 2. opening of the paper
    intro_off = _first_offset(doc, r"\bintroduction\b") or 0
    add("introduction", intro_off, intro_off + _DEFAULT_BUDGET["introduction"])

    # 3. anchor windows across the body: setup, experiments, results, reproducibility
    for label, pattern in _ANCHORS:
        pos = 0
        found = 0
        while found < 2:
            off = _first_offset(doc, pattern, pos)
            if off is None:
                break
            window_start = max(0, off - 500)
            add(label if found == 0 else label + " (cont.)", window_start, window_start + 2600)
            pos = off + 2600
            found += 1

    # 4. conclusion
    concl = doc.sections.get("conclusion")
    if concl and concl["text"]:
        off = full.find(concl["text"][:120])
        if off > 0:
            add("conclusion", off, off + _DEFAULT_BUDGET["conclusion"])

    bundle = "\n\n".join(parts)
    if len(bundle) > budget:
        bundle = bundle[:budget].rsplit("\n", 1)[0]

    # 5. any remaining paragraph that talks about artifacts or execution details
    extra = keyword_paragraphs(doc, budget=2600, exclude=bundle)
    if extra:
        bundle += "\n\n### KEYWORD PARAGRAPHS\n" + extra
    return bundle


_KEYWORDS = re.compile(
    r"(code (?:is|will be) (?:available|released)|available (?:at|upon|on) request|github\.com|"
    r"random seed|we seed|fixed seed|hyperparamet|learning rate|batch size|"
    r"gpu[- ]hour|v100|a100|tpu|pytorch|tensorflow|cuda|"
    r"standard deviation|confidence interval|error bar|p ?[<=] ?0\.0|significance|"
    r"we (?:ran|run|repeat)|averaged over|reproduc|artifact|checklist)",
    re.I,
)


def keyword_paragraphs(doc: Document, budget: int = 3000, exclude: str = "") -> str:
    out, used, seen = [], 0, set()
    for pno, page in enumerate(doc.pages, start=1):
        for para in re.split(r"\n\s*\n", page):
            para = para.strip()
            if len(para) < 120 or len(para) > 1200:
                continue
            if not _KEYWORDS.search(para):
                continue
            key = para[:80]
            if key in seen or key in exclude:
                continue
            seen.add(key)
            out.append(f"[p.{pno}] {para}")
            used += len(para)
            if used > budget:
                return "\n\n".join(out)
    return "\n\n".join(out)


def find_page(doc: Document, quote: str) -> int:
    """Best-effort page number for a quote."""
    if not quote:
        return 0
    q = normalize_for_match(quote)[:90]
    if not q:
        return 0
    for pno, page in enumerate(doc.pages, start=1):
        if q in normalize_for_match(page):
            return pno
    return 0


def page_of_offset(doc: Document, offset: int) -> int:
    total = 0
    for pno, page in enumerate(doc.pages, start=1):
        total += len(page) + 2
        if offset < total:
            return pno
    return len(doc.pages)
