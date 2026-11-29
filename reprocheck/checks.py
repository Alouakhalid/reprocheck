"""The twelve reproducibility checks and how each one is scored."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Check:
    id: str
    title: str
    weight: int
    group: str
    question: str
    why: str
    pass_means: str
    fail_means: str
    fix_hint: str


CHECKS: list[Check] = [
    Check(
        "code_availability", "Code availability", 12, "Artifacts",
        "Does the paper point to runnable code (a repository, artifact or package) that a reader could actually execute?",
        "Re-implementing a method from prose is where most replication attempts die.",
        "A repository or artifact link that resolves to the implementation.",
        "No code, or code only 'available on request'.",
        fix_hint="Release the implementation in a public repository and link it in the paper.",
    ),
    Check(
        "data_availability", "Data availability", 10, "Artifacts",
        "Does the paper say where the data comes from and whether a reader can obtain the same data?",
        "A result you cannot re-run on the same inputs is a story, not a measurement.",
        "Named public datasets or a documented access route.",
        "Data unnamed, private, or obtainable only by request.",
        fix_hint="Name the datasets and say exactly how a reader can obtain the same version.",
    ),
    Check(
        "seeds", "Random seeds and determinism", 8, "Execution",
        "Are random seeds, sampling temperatures or other nondeterministic settings reported or fixed?",
        "Unseeded runs make a single number unreproducible even with identical code.",
        "Seeds or determinism settings are stated.",
        "Nondeterminism is never addressed.",
        fix_hint="Report the random seeds or determinism settings used for each result.",
    ),
    Check(
        "hyperparameters", "Hyperparameter completeness", 10, "Execution",
        "Are the training settings (optimizer, learning rate, batch size, schedule, epochs) reported in enough detail to re-run training?",
        "Missing hyperparameters force a grid search that usually lands on a different model.",
        "A full settings table or equivalent detail in the text.",
        "Key settings missing or only partly described.",
        fix_hint="Add a settings table with optimizer, learning rate, batch size, schedule and epochs.",
    ),
    Check(
        "environment", "Environment and hardware", 8, "Execution",
        "Does the paper state software versions or the hardware used, so results can be matched?",
        "Framework and hardware changes move numbers by whole points.",
        "Versions and/or hardware named.",
        "Neither versions nor hardware are stated.",
        fix_hint="State the framework and library versions and the hardware used.",
    ),
    Check(
        "compute", "Compute budget", 4, "Execution",
        "Is the compute cost (GPU hours, training time, hardware count) reported?",
        "Compute is the hidden cost of replication and the first thing budgets miss.",
        "A concrete compute figure.",
        "No compute figure.",
        fix_hint="Report GPU hours or wall-clock training time per model size.",
    ),
    Check(
        "data_splits", "Splits and preprocessing", 8, "Execution",
        "Are train/validation/test splits, filtering and preprocessing described well enough to rebuild the exact inputs?",
        "Leakage and silent filtering are the most common cause of results that never come back.",
        "Split sizes and preprocessing are described.",
        "Splits or preprocessing are vague or absent.",
        fix_hint="Describe split sizes, filtering rules and preprocessing steps exactly.",
    ),
    Check(
        "metrics_uncertainty", "Metrics and uncertainty", 10, "Reporting",
        "Are metrics defined, and are results reported with variance, confidence intervals or significance?",
        "A single number without spread hides whether a gain is real.",
        "Metrics defined and uncertainty reported.",
        "Bare point estimates with no measure of spread.",
        fix_hint="Report standard deviations or confidence intervals over multiple runs.",
    ),
    Check(
        "baselines", "Comparable baselines", 8, "Reporting",
        "Are baselines compared under the same data, compute and evaluation protocol?",
        "Baselines run under a different protocol can make any method look better.",
        "Baselines and shared protocol described.",
        "Baselines unnamed, or protocol mismatched or unclear.",
        fix_hint="Run baselines under the same data, compute and evaluation protocol.",
    ),
    Check(
        "runs_variance", "Runs and variance", 6, "Reporting",
        "Does the paper say how many runs or seeds the reported numbers average over?",
        "One run per configuration is a sample size of one.",
        "Number of runs or seeds stated.",
        "No statement about repeated runs.",
        fix_hint="State how many runs or seeds each reported number averages over.",
    ),
    Check(
        "artifact_statement", "Reproducibility statement", 6, "Reporting",
        "Is there an explicit reproducibility, artifact or checklist statement, including what was withheld and why?",
        "An explicit statement tells a replicator what to expect before they start.",
        "A statement covering code, data and restrictions.",
        "No statement at all.",
        fix_hint="Add a reproducibility statement saying what is released and what is withheld.",
    ),
    Check(
        "claim_evidence", "Claims vs evidence", 10, "Honesty",
        "Do the paper's headline claims match what its own results show, without overreach?",
        "Overclaimed abstracts are the most expensive kind of irreproducibility: the result exists, the claim does not.",
        "Headline claims are supported by the reported results.",
        "Claims go beyond, or are unsupported by, the results shown.",
        fix_hint="Tighten the headline claims so each one is backed by a result in the paper.",
    ),
]

CHECK_BY_ID = {c.id: c for c in CHECKS}
TOTAL_WEIGHT = sum(c.weight for c in CHECKS)
VERDICT_VALUE = {"pass": 1.0, "partial": 0.5, "fail": 0.0, "na": None}

BANDS = [
    (80, "Reproducible", "A replicator has what they need. Most of the hard parts are documented."),
    (60, "Partly reproducible", "The main pieces are there, but at least one gap will cost a replicator real time."),
    (35, "Fragile", "Enough is missing that a replication would likely diverge from the reported numbers."),
    (0, "Not reproducible", "A reader cannot rebuild this from the paper as written."),
]


def band_for(score: float):
    for threshold, label, blurb in BANDS:
        if score >= threshold:
            return label, blurb
    return BANDS[-1][1], BANDS[-1][2]


def score_from(checks: list) -> tuple[float, float]:
    """Weighted score (0-100) and the weight actually counted."""
    num = 0.0
    den = 0.0
    for c in checks:
        value = VERDICT_VALUE.get(c["verdict"], None)
        if value is None:
            continue
        weight = CHECK_BY_ID.get(c["id"]).weight if c["id"] in CHECK_BY_ID else 1
        num += weight * value
        den += weight
    if not den:
        return 0.0, 0.0
    return round(100.0 * num / den, 1), round(den, 1)
