# ReproCheck

**Every claim, checked.** ReproCheck audits a research paper for reproducibility across twelve weighted checks, and ties every verdict to a quote it verified inside the paper. If the engine cannot find the sentence, the check is reported as unverified instead of guessed.

**Live demo:** https://ali0044-reprocheck.hf.space (hosted on Hugging Face Spaces, rules engine only, no model key; it may take a minute to wake up). Static demo: https://alouakhalid.github.io/reprocheck/

<p>
  <img alt="Python" src="https://img.shields.io/badge/python-3.9%2B-5eead4?style=flat-square">
  <img alt="No dependencies" src="https://img.shields.io/badge/runtime%20deps-0-38bdf8?style=flat-square">
  <img alt="Tests" src="https://img.shields.io/badge/tests-24%20passing-34d399?style=flat-square">
  <img alt="License" src="https://img.shields.io/badge/license-MIT-a78bfa?style=flat-square">
</p>

![ReproCheck landing page](assets/screenshots/landing.png)

---

## The problem

Replication is where science either holds or quietly breaks. In the largest direct replication effort in psychology, 97% of original studies reported significant results and 36% of the replications did ([Open Science Collaboration, *Science* 349:6251, 2015](https://www.science.org/doi/10.1126/science.aac4716)). The gap is rarely fraud. It is missing detail: no seeds, no settings table, code that was never released, a headline claim that outruns the results.

A reviewer, an editor, or a student deciding what to build on has no fast way to ask one question:

> If I tried to reproduce this paper, what exactly would I be missing?

ReproCheck answers that in about twenty seconds, and shows its work.

## What it does

1. **Reads the paper.** Extracts clean text, page boundaries and sections from any PDF (PyMuPDF, falling back to `pdftotext`, then `pypdf`).
2. **Runs deterministic detectors.** Regular-expression layers find repository links, "available on request" phrasing, seed mentions, hyperparameter vocabulary, GPU hours, variance language, split descriptions, and reproducibility statements, with the page each hit came from.
3. **Reads for meaning.** An open-weight model served by Groq judges all twelve checks at once against page-marked excerpts, and must return a verbatim quote plus a page number for each verdict.
4. **Verifies the evidence.** Every quote is normalized and searched in the paper text, exact first, then fuzzy with an 0.82 similarity floor. A quote that cannot be found downgrades the check to *unverified*, and the report says so.
5. **Scores and ranks fixes.** Weighted score out of 100, a band, and the three changes that would most improve reproducibility.

![ReproCheck report](assets/screenshots/report.png)

## The twelve checks

| # | Check | Weight | Fails when |
| --- | --- | --- | --- |
| 1 | Code availability | 12 | No repo, or "available on request" |
| 2 | Data availability | 10 | Data unnamed, private, or request-only |
| 3 | Random seeds | 8 | Nondeterminism never addressed |
| 4 | Hyperparameters | 10 | Settings needed to re-train are missing |
| 5 | Environment | 8 | No versions, no hardware |
| 6 | Compute budget | 4 | No GPU hours or training time |
| 7 | Splits and preprocessing | 8 | Inputs cannot be rebuilt |
| 8 | Metrics and uncertainty | 10 | Bare point estimates, no spread |
| 9 | Comparable baselines | 8 | Baselines or protocol unclear |
| 10 | Runs and variance | 6 | No statement of how many runs |
| 11 | Reproducibility statement | 6 | Nothing released, nothing said |
| 12 | Claims vs evidence | 10 | Headlines outrun the results |

Weights sum to 100. Pass = 1.0, partial = 0.5, fail = 0, and not-applicable checks leave the denominator.

## Why the evidence layer matters

Most "AI reviews your paper" tools produce a plausible paragraph. Plausible is the failure mode: a confident sentence with nothing behind it is exactly what a researcher cannot afford to act on.

ReproCheck treats every model verdict as a claim to be checked:

- the model must return a **verbatim quote** and a **page number**;
- the engine searches the paper for that quote, exactly and then fuzzily;
- a verdict whose quote is not found is marked **unverified**, and the card shows it in red;
- when the rule-based layer and the model disagree on a strong verdict (pass vs fail), the report keeps **both readings** instead of picking one silently.

That is also why the app works with no API key at all: the rule-based layer produces a complete report, labelled as rules-only, and the model pass upgrades it.

## Quickstart

```bash
git clone https://github.com/Alouakhalid/reprocheck.git
cd reprocheck

# optional: better PDF handling
pip install pymupdf

# the web app (no other dependencies)
export GROQ_API_KEY=...          # optional, enables the model pass
python -m reprocheck serve --port 8000
# open http://localhost:8000
```

Audit from the command line:

```bash
python -m reprocheck audit samples/2106.09685.pdf            # markdown to stdout
python -m reprocheck audit --arxiv 1706.03762 --out reports   # html + md + json
python -m reprocheck audit samples/2006.11239.pdf --no-llm    # rule-based only
```

Run the tests:

```bash
python -m unittest discover -s tests -v
```

## Architecture

```
            PDF / arXiv id
                  |
        +---------v----------+
        |  extract.py        |  text, page map, sections, page-marked excerpts
        +---------+----------+
                  |
     +------------+-------------+
     |                          |
+----v------+            +------v--------+
| signals.py|            |  llm.py       |  Groq chat completions, model fallback
| 14 regex  |            |  JSON parsing |
| detectors |            +------+--------+
+----+------+                   |
     |        +-----------------v--------+
     +------->|  audit.py                |  merge, verify quotes, score
              +-----------+--------------+
                          |
              +-----------v-------------+
              |  report.py              |  standalone HTML, markdown, JSON
              +-----------+-------------+
                          |
              +-----------v-------------+
              |  server.py              |  stdlib http.server + SSE progress
              +-------------------------+
```

No web framework, no build step, no database. `server.py` is `http.server` with server-sent events for the live audit stage; reports are written to `reports/<id>.{html,json,md}` and the HTML is fully self-contained, so a report can be emailed or archived and still works.

## What the report contains

- **Score and band**: Reproducible (80+), Partly reproducible (60-79), Fragile (35-59), Not reproducible (below 35).
- **Twelve cards**, each with the verdict, the quote, the page, why the check matters, the specific fix, the confidence, and what the rule-based layer said.
- **Claims vs evidence**: up to four headline claims, each judged supported, partly supported or unsupported, with the sentence that decides it.
- **The three fixes that matter most**, ordered by weight.
- **Disagreements and audit notes** when the two layers conflict or the model was unavailable.
- **Exports**: JSON, markdown, and a printable page.

## Evaluation

Three real papers, audited end to end (see `samples/`):

| Paper | Score | Band | Checks (pass / partial / fail) | Verified evidence | Model pass | Audit time |
|---|---|---|---|---|---|---|
| Attention Is All You Need (1706.03762) | **73** | Partly reproducible | 8 / 1 / 3 | 12/12 | qwen/qwen3.8-27b | 5.0s |
| LoRA (2106.09685) | **72** | Partly reproducible | 8 / 0 / 4 | 12/12 | rules only | 0.5s |
| DDPM (2006.11239) | **54** | Fragile | 6 / 0 / 6 | 12/12 | rules only | 1.3s |

Reproduce any row with `python -m reprocheck audit samples/<file> --out reports`.

## Limitations, stated plainly

- **A reading, not a re-execution.** ReproCheck cannot tell you the code runs. It tells you whether the paper gives you what running it would need.
- **Scanned PDFs are not supported** (no OCR layer yet). The engine refuses them rather than guessing.
- **Section detection is heuristic.** Excerpts are anchored on headings plus keyword windows, so a paper with unusual typography may get a thinner read; the report's rule-based layer still covers it.
- **Verdicts are judgments.** The quote is verifiable; the interpretation of the quote is not. That is why the quote is always shown next to the verdict.
- **The model pass is rate-limited** on a free Groq tier. When the quota is gone the app keeps working in rules-only mode and says so in the report.

## Use of AI (disclosed)

The model is part of the product, not a wrapper around it:

- **Extraction and judgment**: an open-weight instruction model served by Groq (`qwen/qwen3.8-27b` by default, with `openai/gpt-oss-20b` and `openai/gpt-oss-120b` as fallbacks) receives page-marked excerpts and returns one structured judgment per check, with quote, page, reason and fix.
- **Guardrail**: every returned quote is verified against the paper before it is allowed to count, which turns a generative step into a checkable one.
- **Deterministic partner**: fourteen regex detectors run first and independently, so no single model call decides a verdict alone.
- **No training data from users**: papers are processed in memory, reports are written to the local `reports/` directory, and nothing is sent anywhere except the excerpts needed for the model call.

## Built for STEM2Connect 2026

ReproCheck was written for the STEM2Connect Online Hackathon (Scientific Research track), November 28-29, 2026. All code in this repository was written during the event; it is not a re-submission of an earlier project. Sample papers under `samples/` are public arXiv papers used as test inputs only, under their own licenses.

## License

MIT. See [LICENSE](LICENSE).
