import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from harness.grade import list_tasks, pass_at_k, summarize, classify_error, RESULT_SCHEMA
from harness.run import extract_code, leaderboard_html, PENDING_MODELS

class TestHarness(unittest.TestCase):
    def test_tasks_tiered_20_to_30(self):
        tasks = list_tasks()
        self.assertTrue(20 <= len(tasks) <= 30)
        tiers = {t["tier"] for t in tasks}
        self.assertEqual(tiers, {"easy", "medium", "hard"})
        for t in tasks:
            d = Path(t["dir"])
            for f in ("prompt.md", "reference.blood", "hidden_test.blood", "task.json"):
                self.assertTrue((d / f).exists(), f"{t['id']} missing {f}")
    def test_pass_at_k(self):
        self.assertEqual(pass_at_k([True, False], 1), 0.5)
        self.assertEqual(pass_at_k([False, False], 1), 0.0)
        self.assertEqual(pass_at_k([True, True], 2), 1.0)
    def test_classify(self):
        self.assertEqual(classify_error("convention_mismatch: takes move"), "ownership")
        self.assertEqual(classify_error("unknown symbol foo"), "hallucinated_stdlib")
    def test_extract_code(self):
        self.assertIn("namespace bench", extract_code("hi\n```blood\nnamespace bench\n```"))
    def test_summarize_and_html_pending(self):
        recs = [{"model": "m", "task_id": "add", "tier": "easy", "compiles": True, "passes": True, "repaired": False}]
        s = summarize(recs); s["task_count"] = 24
        self.assertEqual(s["rows"][0]["pass_at_1"], 1.0)
        html = leaderboard_html(s, PENDING_MODELS)
        self.assertIn("pending", html)
    def test_schema_required(self):
        self.assertIn("raw_output_path", RESULT_SCHEMA["required"])

if __name__ == "__main__":
    unittest.main()
