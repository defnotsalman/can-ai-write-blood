import json, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from harness.analyze import analyze_run, classify_diagnostic, render_markdown

DIAG = {
    "pass": "ok listed=0 picked=1 executed=1 passed=1 failed=0 skipped=0 refused=0\n",
    "let_mut": "[load] rejected old_syntax: `let mut` was removed; write `let` instead\n",
    "dot_path": "[load] rejected syntax_error: a path uses dots: `Vec.new`\n",
    "as_cast": "[load] rejected syntax_error: Blood has no `as` cast operator; use `.to_i64()`\n",
    "str_index": "[check] rejected type_mismatch: found `str`; `str` does not support `[]` indexing\n",
    "hallucinated": "[load] rejected unbound_name: std.parse_i64 is not bound\n",
    "type": "[check] rejected type_mismatch: expected `i64`, found `u64`\n",
}


class TestClassify(unittest.TestCase):
    def test_each_label(self):
        self.assertEqual(classify_diagnostic(DIAG["pass"]), "pass")
        self.assertEqual(classify_diagnostic(DIAG["let_mut"]), "rustism_let_mut")
        self.assertEqual(classify_diagnostic(DIAG["dot_path"]), "rustism_dot_path")
        self.assertEqual(classify_diagnostic(DIAG["as_cast"]), "rustism_as_cast")
        # str indexing must win over the generic type_mismatch in the same text
        self.assertEqual(classify_diagnostic(DIAG["str_index"]), "str_indexing")
        self.assertEqual(classify_diagnostic(DIAG["hallucinated"]), "hallucinated_stdlib")
        self.assertEqual(classify_diagnostic(DIAG["type"]), "type_mismatch")

    def test_unknown_and_empty(self):
        self.assertEqual(classify_diagnostic("something entirely new"), "other")
        self.assertEqual(classify_diagnostic(""), "other")


class TestAnalyzeRun(unittest.TestCase):
    def _run_dir(self, first, repair=None):
        td = tempfile.mkdtemp()
        d = Path(td)
        (d / "diagnostics.json").write_text(json.dumps(first))
        if repair is not None:
            (d / "repair-diagnostics.json").write_text(json.dumps(repair))
        return d

    def test_counts_tiers_and_transitions(self):
        first = {"add": DIAG["pass"], "gcd": DIAG["let_mut"], "rpn": DIAG["dot_path"]}
        repair = {"gcd": DIAG["pass"], "rpn": DIAG["as_cast"]}
        tiers = {"add": "easy", "gcd": "easy", "rpn": "hard"}
        a = analyze_run(self._run_dir(first, repair), tiers)
        self.assertEqual(a["tasks_attempted"], 3)
        self.assertEqual(a["pass_at_1"], 1)
        self.assertEqual(a["pass_after_repair"], 2)
        self.assertEqual(a["first_attempt_failures"],
                         {"rustism_let_mut": 1, "rustism_dot_path": 1})
        self.assertEqual(a["repair_failures"], {"rustism_as_cast": 1})
        self.assertEqual(a["by_tier"]["easy"],
                         {"tasks": 2, "pass_at_1": 1, "pass_after_repair": 2})
        self.assertIn({"from": "rustism_let_mut", "to": "pass", "count": 1},
                      a["repair_transitions"])

    def test_no_repair_file_is_honest(self):
        a = analyze_run(self._run_dir({"add": DIAG["let_mut"]}), {"add": "easy"})
        self.assertEqual(a["repair_attempted"], 0)
        self.assertEqual(a["pass_after_repair"], 0)
        self.assertEqual(a["per_task"]["add"]["repair"], None)

    def test_real_published_run_matches_readme(self):
        # The published Muse Spark 1.3 diagnostics must reproduce the
        # numbers the README claims: 2/24 pass@1, 10/24 after repair.
        root = Path(__file__).resolve().parent.parent
        a = analyze_run(root / "results" / "muse-spark-1.3")
        self.assertEqual(a["tasks_attempted"], 24)
        self.assertEqual(a["pass_at_1"], 2)
        self.assertEqual(a["pass_after_repair"], 10)
        rustisms = sum(n for label, n in a["first_attempt_failures"].items()
                       if label.startswith("rustism_"))
        self.assertEqual(rustisms, 22)

    def test_markdown_renders(self):
        a = analyze_run(self._run_dir({"add": DIAG["let_mut"]}), {"add": "easy"})
        md = render_markdown([a])
        self.assertIn("rustism_let_mut", md)
        self.assertIn("pass@1", md)


if __name__ == "__main__":
    unittest.main()
