# Devpost submission text (STEM2Connect 2026, Scientific Research track)

Paste each block into the matching field. Nothing here mentions any other project.

---

## Project name

ReproCheck

## Tagline (one line)

Every claim, checked: reproducibility audits for research papers, with every verdict tied to a verified quote.

## Inspiration

Replication fails for boring reasons: a missing seed, an incomplete settings table, code that was never released, an abstract that claims more than the results show. In the largest direct replication effort in psychology, 97% of the original studies reported significant results and 36% of the replications did (Open Science Collaboration, Science 349:6251, 2015).

Before building on a paper, a reader has one practical question: **if I tried to reproduce this, what exactly would I be missing?** Today that answer takes hours of reading and a lot of judgment. We wanted it in twenty seconds, with receipts.

## What it does

ReproCheck reads a research paper (PDF or arXiv id) and audits it across twelve weighted reproducibility checks: code availability, data availability, seeds, hyperparameters, environment, compute budget, splits and preprocessing, metrics and uncertainty, comparable baselines, runs and variance, reproducibility statements, and whether the headline claims match the results.

It returns a score out of 100, a band, the three fixes that would most improve reproducibility, and a claim-by-claim verdict on whether the paper's own results support its abstract.

The part we care most about: **every verdict must carry a verbatim quote, and the engine verifies that quote against the paper text before it is allowed to count.** Exact match first, then fuzzy with a similarity floor. A quote that cannot be found is reported as unverified. A check the paper never addresses is reported as an absence, not a guess. And when the rule-based detectors and the model disagree on a strong verdict, the report keeps both readings instead of quietly picking one.

## How we built it

- **Ingestion** (`extract.py`): PyMuPDF with `pdftotext` and `pypdf` fallbacks, producing clean text, a page map, section detection, and a page-marked excerpt bundle built from headings plus keyword anchors, so the model reads the parts that matter and can cite page numbers.
- **Deterministic layer** (`signals.py`): fourteen detectors for repository links, "available on request" phrasing, seed and hyperparameter vocabulary, GPU-hour figures, variance language, split descriptions and artifact statements. Sentence-level evidence, with page numbers.
- **Model layer** (`llm.py`, `audit.py`): an open-weight instruction model served by Groq judges all twelve checks in one structured call and must return a quote, a page, a reason and a concrete fix per check, plus up to four headline claims judged against the results.
- **Evidence verification**: quotes are normalized (ligatures, dashes, hyphenation) and searched in the paper, anchored on the rarest word for speed and recall, then scored with a sequence matcher. Below the floor, the verdict is downgraded to unverified.
- **Scoring**: weights sum to 100; pass 1.0, partial 0.5, fail 0; not-applicable leaves the denominator; bands from Reproducible to Not reproducible.
- **Interface** (`server.py`, `assets/`): a zero-dependency `http.server` app with server-sent events for live progress, and a hand-written canvas 3D renderer for the twelve-node audit lattice, no WebGL and no libraries. Reports export as standalone HTML, markdown and JSON.

## Challenges we ran into

- **Evidence, not prose.** The first version produced confident paragraphs. We threw that away and made the model return a quote and a page for every verdict, then verified the quote mechanically. Getting fuzzy matching right mattered: PDFs break words across lines, use ligatures, and mix dash characters. Anchoring the search on the rarest word in the quote instead of the first one fixed both speed and recall.
- **Section detection.** Papers do not agree on headings: small caps, numbered headings, headings split across lines. We stopped depending on section names alone and anchored excerpts on keyword windows as well, which made the model's reads noticeably better on papers with unusual typography.
- **Honest disagreement.** The rule layer and the model disagree in interesting ways: rules miss a code link in a footnote, the model catches it. We kept both readings in the report instead of collapsing them, which turned a bug into one of the product's better features.
- **No dependencies.** The whole app runs on the Python standard library plus one optional PDF library, so it starts on any machine in one command, including a judge's laptop with no network setup.

## What we learned

- A generative step becomes trustworthy when its output is checkable. The verification layer is thirty lines of code and it changes what the product is.
- Rule-based signals are not a fallback; they are the independent second opinion that makes the model's output auditable.
- Reporting an absence as an absence, and an unverified quote as unverified, is more useful to a researcher than a confident score.

## What's next

- OCR for scanned papers, so the engine can audit older literature.
- A repository mode that clones the linked repo and checks seeds, pinned versions and run instructions in the code, next to what the paper claims.
- A diff view across versions of the same paper (arXiv v1 to v5), which is where reproducibility claims usually change.
- Batch mode for a reading group or a lab: audit a whole bibliography and rank what is safe to build on.

## Built with

Python 3, standard library `http.server` and `urllib`, PyMuPDF, Groq (open-weight models: Qwen 3.8 27B, GPT-OSS 20B/120B), HTML, CSS, vanilla JavaScript, a hand-written canvas 3D renderer.

## Links

- GitHub: https://github.com/Alouakhalid/reprocheck
- Live demo of a real audit: https://alouakhalid.github.io/reprocheck/
- Demo video: (add the YouTube or Vimeo link)

## Disclosure

All code in this repository was written during the hackathon, November 28-29, 2026. It is a new project, not a re-submission of earlier work. The three PDFs under `samples/` are public arXiv papers used only as test inputs.
