# Demo script (3 minutes)

Record on macOS: QuickTime Player -> File -> New Screen Recording, or `Cmd+Shift+5`.
Window size 1440x900 or larger. Keep the terminal font at 16pt or bigger.

Total: about 3 minutes. The app is fast, so do not rush the report.

---

## 0:00 - 0:20 | The problem

**Show:** a paper open in a PDF viewer, scrolled to an experiments section.

**Say:** "A replication fails for boring reasons: no seeds, no settings table, code that was never released. In the largest replication study in psychology, 97% of the original studies reported significant results and only 36% of the replications did. Before you build on a paper, you want one answer: what exactly is missing? ReproCheck gives it in twenty seconds."

## 0:20 - 0:40 | Landing page

**Show:** `python -m reprocheck serve --port 8000`, then the browser at localhost:8000. Move the mouse slowly so the 3D lattice reacts.

**Say:** "This is ReproCheck. Drop a paper, or paste an arXiv id. It audits twelve weighted reproducibility checks and ties every verdict to a quote it found in the paper."

## 0:40 - 1:00 | Run an audit

**Show:** click the "LoRA" sample chip. The stage panel appears: extracting, detectors, model read, verifying quotes, scoring.

**Say:** "While it runs: text and page map first, then fourteen deterministic detectors, then a model pass over page-marked excerpts. Each stage is real, streamed from the server."

## 1:00 - 2:10 | The report

**Show:** the report page. Pause on the score ring, then scroll to the checks.

**Say:** "Score: seventy-two out of a hundred, partly reproducible. Eight checks pass, four fail. Every card carries the verdict, the sentence from the paper, and the page. This one - code availability - is verified against the text. This one - compute budget - has no sentence at all, so it is reported as an absence, not a guess."

**Show:** point at a card's footer tags.

**Say:** "Each card also shows what the rule-based layer said, and the confidence. When the rules and the model disagree on a pass versus a fail, the report keeps both instead of hiding the disagreement."

**Show:** scroll to the claims section, then the three fixes.

**Say:** "It also checks whether the headline claims are supported by the paper's own results, and it ends with the three fixes that would most improve reproducibility, weighted."

## 2:10 - 2:40 | Proof that the evidence is real

**Show:** terminal:

```bash
python -m reprocheck audit samples/1706.03762.pdf --no-llm
```

**Say:** "The whole thing also runs with no API key at all: the deterministic layer produces a complete report on its own. And because every quote is checked against the paper text before it counts, a model that invents evidence gets caught instead of published."

**Show:** the JSON export, scrolled to a `"verify": {"verified": true, "method": "fuzzy"}` field.

**Say:** "That is the whole idea: a generative reading, turned into something you can check."

## 2:40 - 3:00 | Close

**Show:** back to the landing page.

**Say:** "ReproCheck. Twelve checks, one score, every verdict sourced. Open source, no dependencies, runs locally. Thanks."

---

## Screens to capture for the Devpost gallery

1. Landing page with the 3D lattice (full window).
2. Live audit stage, mid-run.
3. Report hero: score ring, band, counts.
4. Two or three check cards, including one verified quote and one absence.
5. Claims vs evidence section.
6. The three fixes.
7. Terminal running the CLI in `--no-llm` mode.

## If something fails on the recording

- No API key or quota gone: the report still renders in rules-only mode and says so in an audit note. Say that on camera; it is a feature, not a crash.
- arXiv fetch blocked: use the sample chips, they ship with the repo.
- Slow machine: warm up the model with one audit before recording so the second run is fast.
