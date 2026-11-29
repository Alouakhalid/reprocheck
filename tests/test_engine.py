"""Tests for the engine. Run with: python -m unittest discover -s tests -v"""

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from reprocheck.audit import AuditOptions, run_audit, verify_quote
from reprocheck.checks import CHECKS, TOTAL_WEIGHT, band_for, score_from
from reprocheck.extract import Document, _heading_key, build_excerpts, clean_text, normalize_for_match
from reprocheck.llm import extract_json
from reprocheck.report import render_html, render_markdown

SAMPLES = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "samples")
LORA = os.path.join(SAMPLES, "2106.09685.pdf")


def fake_doc():
    pages = [
        "ReproCheck: A Test Paper\nJane Doe\n\nAbstract\nWe audit papers. Our code is available at "
        "https://github.com/example/reprocheck and we fix random seeds to 42 for every run.\n\n"
        "1 Introduction\nReproducibility matters because replications fail.\n\n"
        "5 Experiments\nWe train for 100 epochs with Adam, learning rate 1e-4, batch size 32, on 8 V100 GPUs "
        "for 120 GPU hours. We report mean and standard deviation over 5 runs.\n\n"
        "6 Conclusion\nWe conclude that auditing helps.\n\nReferences\n[1] Someone. 2020.",
    ]
    return Document(title="ReproCheck: A Test Paper", pages=pages, sections={
        "abstract": {"text": "We audit papers.", "pages": [1]},
        "conclusion": {"text": "We conclude that auditing helps.", "pages": [1]},
    })


class TestExtract(unittest.TestCase):
    def test_clean_text_dehyphenates(self):
        self.assertEqual(clean_text("lan-\nguage"), "language")

    def test_clean_text_collapses_whitespace(self):
        self.assertEqual(clean_text("a   b\t\tc"), "a b c")

    def test_heading_keys(self):
        self.assertEqual(_heading_key("INTRODUCTION"), "introduction")
        self.assertEqual(_heading_key("5 Experiments"), "experiments")
        self.assertEqual(_heading_key("4. OUR METHOD"), "method")
        self.assertEqual(_heading_key("References"), "references")
        self.assertIsNone(_heading_key("This is a sentence that is not a heading at all, really."))

    def test_normalize_for_match(self):
        self.assertEqual(normalize_for_match("We  report\nresults."), "we report results.")

    def test_excerpts_have_page_markers(self):
        excerpts = build_excerpts(fake_doc())
        self.assertIn("[p.1]", excerpts)
        self.assertIn("experiments", excerpts.lower())


class TestEvidence(unittest.TestCase):
    def setUp(self):
        self.doc = fake_doc()

    def test_exact_quote_verifies(self):
        result = verify_quote("we fix random seeds to 42 for every run", self.doc)
        self.assertTrue(result["verified"])
        self.assertEqual(result["method"], "exact")

    def test_quote_with_wrapping_verifies_fuzzily(self):
        result = verify_quote("we train for 100 epochs with Adam, learning rate 1e-4, batch size 32", self.doc)
        self.assertTrue(result["verified"])

    def test_invented_quote_is_rejected(self):
        result = verify_quote("the authors released a docker image with pinned dependencies", self.doc)
        self.assertFalse(result["verified"])

    def test_empty_quote_is_rejected(self):
        self.assertFalse(verify_quote("", self.doc)["verified"])


class TestScoring(unittest.TestCase):
    def test_weights_sum_to_100(self):
        self.assertEqual(sum(c.weight for c in CHECKS), 100)
        self.assertEqual(TOTAL_WEIGHT, 100)

    def test_all_pass_scores_100(self):
        checks = [{"id": c.id, "verdict": "pass"} for c in CHECKS]
        self.assertEqual(score_from(checks)[0], 100.0)

    def test_all_fail_scores_zero(self):
        checks = [{"id": c.id, "verdict": "fail"} for c in CHECKS]
        self.assertEqual(score_from(checks)[0], 0.0)

    def test_na_is_removed_from_the_denominator(self):
        checks = [{"id": c.id, "verdict": "pass"} for c in CHECKS]
        checks[0]["verdict"] = "na"
        score, weight = score_from(checks)
        self.assertEqual(score, 100.0)
        self.assertEqual(weight, 100 - CHECKS[0].weight)

    def test_bands(self):
        self.assertEqual(band_for(95)[0], "Reproducible")
        self.assertEqual(band_for(65)[0], "Partly reproducible")
        self.assertEqual(band_for(40)[0], "Fragile")
        self.assertEqual(band_for(10)[0], "Not reproducible")


class TestLLMParsing(unittest.TestCase):
    def test_plain_json(self):
        self.assertEqual(extract_json('{"a": 1}'), {"a": 1})

    def test_fenced_json(self):
        self.assertEqual(extract_json('```json\n{"a": 2}\n```'), {"a": 2})

    def test_json_with_prose_around_it(self):
        self.assertEqual(extract_json('Here you go: {"a": 3} hope it helps'), {"a": 3})

    def test_json_with_nested_braces_in_strings(self):
        self.assertEqual(extract_json('{"a": "x {y} z"}'), {"a": "x {y} z"})

    def test_garbage_raises(self):
        with self.assertRaises(Exception):
            extract_json("no json here")


class TestOfflineAudit(unittest.TestCase):
    """The rule-based layer has to stand on its own, with no API key."""

    @classmethod
    def setUpClass(cls):
        cls.result = run_audit(LORA, source="sample", filename="2106.09685.pdf",
                               llm=None, options=AuditOptions(use_llm=False))

    def test_twelve_checks_present(self):
        self.assertEqual(len(self.result["checks"]), 12)
        self.assertEqual({c["id"] for c in self.result["checks"]}, {c.id for c in CHECKS})

    def test_score_in_range(self):
        self.assertGreaterEqual(self.result["score"], 0)
        self.assertLessEqual(self.result["score"], 100)

    def test_rule_evidence_comes_from_the_paper(self):
        for check in self.result["checks"]:
            if check["source"] == "rules" and check["quote"]:
                self.assertTrue(check["evidence_verified"], check["id"])

    def test_reports_render(self):
        html = render_html(self.result)
        self.assertIn("ReproCheck", html)
        self.assertNotIn("__AUDIT_DATA__", html)
        self.assertNotIn("{{INLINE_CSS}}", html)
        md = render_markdown(self.result)
        self.assertIn("# ReproCheck report", md)

    def test_json_is_serialisable(self):
        json.dumps(self.result)


if __name__ == "__main__":
    unittest.main()
