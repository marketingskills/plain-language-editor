"""Role, grammar, fact scope and fail-closed regression tests."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import spacy

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/plainlint.py"
sys.path.insert(0, str(SCRIPT.parent))
from plainlint import audit
from plainlint_content import Block, read_blocks
from plainlint_rules import AuditConfig


class SemanticTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.nlp = spacy.load("en_core_web_sm")

    def check(self, text, role="prose", config=None):
        return audit([Block(1, text, role)], self.nlp, seo=True, config=config)

    def test_labelled_fixture_precision_and_recall(self):
        cases = json.loads((ROOT / "tests/semantic-fixtures.json").read_text())
        tp = fp = fn = 0
        for case in cases:
            rule = case["rule"]
            with self.subTest(case=case["accepted"], rule=rule):
                accepted = self.check(case["accepted"], case["role"])
                findings = {item["rule"] for item in accepted["findings"]}
                self.assertFalse(any(f["severity"] == "error" for f in accepted["findings"]), findings)
                fp += int(rule in findings)
                if rule:
                    rejected = self.check(case["rejected"], case["role"])
                    detected = {(item["rule"], item["severity"]) for item in rejected["findings"]}
                    match = (rule, case["expected_severity"]) in detected
                    tp += int(match)
                    fn += int(not match)
                    self.assertTrue(match, detected)
                for expected in case.get("expected_facts", []):
                    found = []
                    for fact in accepted["fact_candidates"]:
                        evidence = dict(subject=fact["subject"], predicate=fact["predicate"],
                                        object=fact["object"]["text"] if fact["object"] else None)
                        found.extend([evidence] + [evidence | v for v in fact["values"]])
                    self.assertTrue(any(expected.items() <= item.items() for item in found), found)
        print(f"Labelled rule pairs: TP={tp}, FP={fp}, FN={fn}")
        self.assertEqual((fp, fn), (0, 0))

    def test_fact_fields_and_spans(self):
        config = AuditConfig({"entities": {"R-410A": ["R410A"]}})
        text = ("R410A had a median advertised price of $10.40 per pound in the US for new "
                "25 lb cylinders on December 4, 2026, across 3 independent sellers.")
        fact, = self.check(text, config=config)["fact_candidates"]
        self.assertEqual(fact["entity"], "R-410A")
        self.assertEqual(fact["values"][0]["value"], "10.40")
        self.assertEqual(fact["values"][0]["unit"], "$/lb")
        self.assertEqual({"geography", "measurement_basis", "condition", "observation_date",
                          "cylinder_weight", "sample_size"}, set(fact["qualifiers"]))
        for entries in fact["qualifiers"].values():
            for value in entries:
                self.assertEqual(text[value["start"]:value["end"]], value["text"])
        fact, = self.check("R410A does not contain chlorine.", config=config)["fact_candidates"]
        self.assertEqual([x["text"] for x in fact["negation"]], ["not"])
        self.assertNotIn("geography", fact["qualifiers"])

    def test_html_headings_roles_and_quotes(self):
        html = """
        <header><p>TODO</p></header><main><h1>R-32 properties</h1>
        <p>R-32 is difluoromethane.</p>
        <h2 id="pressure">What is the pressure?</h2>
        <table class="pressure"><caption>The chart lists gauge pressures.</caption>
          <tr><td>Advertised, not transacted.</td></tr></table>
        <p>A seller wrote <q>Condition: new — in stock.</q> in the listing.</p>
        <form><label>Condition:</label><p>TODO</p></form></main>"""
        config = AuditConfig({"answer_contracts": [{"path": "/", "heading": "#pressure",
            "structured": "table.pressure", "opening": "gauge pressures"}]})
        blocks = read_blocks(html, ".html", config)
        report = audit(blocks, self.nlp, seo=True, config=config, path="/")
        self.assertEqual(report["metrics"]["answered_headings"], 2)
        self.assertFalse(any(f["severity"] == "error" for f in report["findings"]), report["findings"])
        self.assertTrue(any(b.location["heading"] == "What is the pressure?" for b in blocks if b.role == "caption"))

    def test_missing_contracts_are_errors(self):
        config = AuditConfig({
            "answer_contracts": [{"path": "/", "heading": "#price", "opening": "median"}],
            "fact_contracts": [{"path": "/", "selector": "#fact", "fact_type": "price",
                                "require": ["measurement_basis", "observation_date"]}],
        })
        report = audit(read_blocks('<main><h1 id="price">Price</h1><p id="fact">R-32 costs $9.</p></main>',
                                   ".html", config), self.nlp, seo=True, config=config, path="/")
        self.assertEqual({f["rule"] for f in report["findings"] if f["severity"] == "error"}, {"A-02", "SEO-06"})

    def test_scoped_contradictions(self):
        config = AuditConfig({"entities": {"R-410A": []}})
        template = "R-410A had a median advertised price of ${} per pound in the US for new 25 lb cylinders on {}."
        first = template.format("10.40", "December 4, 2026")
        different_date = template.format("12.00", "December 3, 2026")
        same_date = template.format("12.00", "December 4, 2026")
        report = audit([(1, first), (2, different_date), (3, same_date)], self.nlp, seo=True, config=config)
        finding, = [f for f in report["findings"] if f["rule"] == "C-02"]
        self.assertEqual((finding["line"], finding["other_location"]["line"]), (3, 1))

    def test_cli_fails_closed(self):
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            page = folder / "test.md"
            page.write_text("# A heading without prose\n")
            command = [sys.executable, SCRIPT, "audit", page, "--profile", "seo", "--format", "json"]
            result = subprocess.run(command, capture_output=True, text=True)
            self.assertEqual((result.returncode, result.stdout), (2, ""))
            page.write_text("# Test\n\nThat is $10 per pound.\n\nEstimated, not measured.\n")
            result = subprocess.run(command, capture_output=True, text=True)
            self.assertEqual(result.returncode, 1)
            report, = json.loads(result.stdout)
            self.assertTrue(any(f["rule"] == "H-01" and f["line"] == 5 for f in report["findings"]))
            page.write_text("# Test\n\nR-32 is difluoromethane.\n")
            result = subprocess.run(command, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            result = subprocess.run([*command, "--model", "absent_pipeline"], capture_output=True, text=True)
            self.assertEqual((result.returncode, result.stdout), (2, ""))

    def test_numeric_scope_rule_requires_comparable_basis(self):
        config = AuditConfig({"entities": {"R-32": []}})
        first = "R-32 had a median advertised price of $10 per pound in the US for new 25 lb cylinders on December 4, 2026."
        second = first.replace("advertised price of $10", "delivered price of $12")
        report = audit([(1, first), (2, second)], self.nlp, seo=True, config=config)
        self.assertNotIn("C-02", [finding["rule"] for finding in report["findings"]])

    def test_repetition_exception_keeps_both_locations(self):
        text = "The benchmark counts each independent seller only once."
        config = AuditConfig({"exceptions": [{"path": "/", "dom": "main:nth-of-type(1) > p:nth-of-type(2)",
            "rule": "R-01", "excerpt": text, "other_excerpt": text,
            "reason": "The standalone fact is also the chart caption."}]})
        report = audit(read_blocks(f"<main><p>{text}</p><p>{text}</p></main>", ".html", config),
                       self.nlp, seo=True, config=config, path="/")
        repeat, = [f for f in report["findings"] if f["rule"] == "R-01"]
        self.assertIn("chart caption", repeat["exception"])
        self.assertEqual(repeat["other_location"]["dom"], "main:nth-of-type(1) > p:nth-of-type(1)")
        with self.assertRaises(ValueError):
            AuditConfig({"rules": {"H-02": "warning"}})

    def test_crawl_rejects_non_local_and_incomplete_http_responses(self):
        import argparse
        from unittest.mock import patch
        from plainlint_content import documents

        with tempfile.TemporaryDirectory() as name:
            manifest = Path(name) / "routes.json"
            manifest.write_text(json.dumps(["/", "/missing/"]))
            args = argparse.Namespace(command="crawl", inputs=["http://example.com"], manifest=manifest)
            with self.assertRaisesRegex(ValueError, "loopback"):
                list(documents(args))
            args.inputs = ["http://127.0.0.1:8123"]
            with patch("plainlint_content.build_opener") as build:
                response = build.return_value.open.return_value.__enter__.return_value
                response.status = 404
                with self.assertRaisesRegex(ValueError, "expected HTTP 200"):
                    list(documents(args))

    def test_mini_lm_similarity_when_installed(self):
        import os
        snapshot = os.environ.get("PLAINLINT_TEST_EMBEDDINGS")
        if not snapshot:
            self.skipTest("local pinned embedding model not requested")
        from sentence_transformers import SentenceTransformer

        model = SentenceTransformer(snapshot, local_files_only=True, device="cpu")
        report = audit([(1, "The benchmark counts each independent seller only once."),
                        (2, "Each independent seller is counted once in the benchmark.")],
                       self.nlp, seo=True, embed=model)
        self.assertTrue(any(f["rule"] == "R-02" for f in report["findings"]), report["findings"])
