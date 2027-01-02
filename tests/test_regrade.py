import sys, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from harness.regrade import discover_outputs, regrade, compare, CLAIMED_MUSE_SPARK
from harness.run import run_model
import harness.run as run_mod

def fake_result(passes, compiles=None):
    return SimpleNamespace(compiles=passes if compiles is None else compiles,
                           passes=passes, error_class=None if passes else "syntax",
                           diagnostics="diag", seconds=0.01)

class TestRegrade(unittest.TestCase):
    def test_discover_real_published_outputs(self):
        found = discover_outputs(Path(__file__).parent.parent / "results" / "muse-spark-1.3")
        attempts = [f for f in found if f["phase"] == "attempt"]
        self.assertEqual(len(attempts), 24)

    def test_regrade_counts_with_fake_grader(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            (d / "add-a1.txt").write_text("namespace bench PASS\n")
            (d / "gcd-a1.txt").write_text("namespace bench\n")
            (d / "gcd-a1-repair.txt").write_text("namespace bench PASS\n")
            (d / "notes.txt").write_text("ignore me")
            report = regrade(d, grader=lambda tid, code: fake_result("PASS" in code))
            self.assertEqual(report["tasks_attempted"], 2)
            self.assertEqual(report["pass_at_1_count"], 1)
            self.assertEqual(report["after_repair_count"], 2)

    def test_compare_flags_mismatch(self):
        self.assertEqual(compare(CLAIMED_MUSE_SPARK, CLAIMED_MUSE_SPARK), [])
        bad = dict(CLAIMED_MUSE_SPARK, pass_at_1_count=99)
        self.assertTrue(compare(bad, CLAIMED_MUSE_SPARK))

class TestMultiRoundRepair(unittest.TestCase):
    def test_repair_depth_recorded(self):
        # Model fails attempt + round 1, passes on round 2 for every task.
        calls = {"n": 0}
        def caller(prompt):
            calls["n"] += 1
            return "```blood\nnamespace bench\n```"
        per_task = {}
        def grader(task_id, code):
            per_task[task_id] = per_task.get(task_id, 0) + 1
            return fake_result(per_task[task_id] >= 3)
        with tempfile.TemporaryDirectory() as td:
            records = run_model("fake-model", "http://unused", "key",
                                repair_rounds=3, out_dir=Path(td),
                                caller=caller, grader=grader)
            self.assertTrue(all(r["passes"] and r["repaired"] for r in records))
            self.assertTrue(all(r["repair_rounds_used"] == 2 for r in records))
            self.assertTrue((Path(td) / "add-a1-repair2.txt").exists())

    def test_repair_rounds_zero_means_no_repair(self):
        def grader(task_id, code):
            return fake_result(False)
        with tempfile.TemporaryDirectory() as td:
            records = run_model("fake-model", "http://unused", "key",
                                repair_rounds=0, out_dir=Path(td),
                                caller=lambda p: "namespace bench", grader=grader)
            self.assertTrue(all(r["repair_rounds_used"] == 0 for r in records))

if __name__ == "__main__":
    unittest.main()
