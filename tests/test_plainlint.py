import importlib.util
import pathlib
import tempfile
import unittest
import spacy

spec = importlib.util.spec_from_file_location("plainlint", pathlib.Path(__file__).resolve().parents[1] / "scripts/plainlint.py")
lint = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lint)

class EditorialTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.nlp = spacy.load("en_core_web_sm")

    def check(self, text):
        return lint.audit([(1,text)], self.nlp, seo=True)

    def test_fragment(self):
        self.assertIn("H-01", [f["rule"] for f in self.check("Advertised, not transacted. Each price comes from a public listing.")["findings"]])

    def test_label(self):
        self.assertIn("H-03", [f["rule"] for f in self.check("Condition: benchmarks compare new refrigerant.")["findings"]])

    def test_complete_contrast(self):
        self.assertFalse(any(f["severity"]=="error" for f in self.check("The figures represent advertised prices, not completed sales.")["findings"]))

    def test_named_fact(self):
        self.assertTrue(self.check("R-410A costs $10 per pound in the US.")["fact_candidates"])

    def test_vague_fact(self):
        self.assertIn("SEO-01", [f["rule"] for f in self.check("That is $10 per pound.")["findings"]])

    def test_repeat(self):
        s="The benchmark counts each independent seller only once."
        r=lint.audit([(1,s),(4,s)],self.nlp)
        self.assertIn("R-01",[f["rule"] for f in r["findings"]])
        r=lint.audit([(1,s),(4,s)],self.nlp,allow_repeat=["independent seller"])
        self.assertNotIn("R-01",[f["rule"] for f in r["findings"]])

    def test_html_roles(self):
        with tempfile.TemporaryDirectory() as d:
            p=pathlib.Path(d)/"page.html"
            p.write_text('<main><h1>Price:</h1><label>Condition:</label><p>Condition: benchmarks compare new refrigerant.</p><table><tr><td>Advertised, not transacted.</td></tr></table></main>')
            self.assertEqual(len(lint.extract(p)),1)
            self.assertTrue(lint.extract(p)[0][1].startswith("Condition:"))

if __name__=="__main__":
    unittest.main()
