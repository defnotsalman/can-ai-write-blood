"""Independent re-grading of published raw outputs.

The leaderboard is only trustworthy if anyone can reproduce it from the
published artefacts alone. This module re-grades every raw attempt (and
repair) saved under ``results/<model>/`` with the real Blood compiler and
hidden tests, then compares the outcome against the numbers claimed in
the README / failure analysis. No API keys, no model calls: pure audit.

Usage:
    python3 -m harness.regrade --model-dir results/muse-spark-1.3 --write
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from .grade import ROOT, BLOOD_VERSION_PIN, grade_candidate, list_tasks
from .run import extract_code

_ATTEMPT_RE = re.compile(r"^(?P<task>.+)-a(?P<attempt>\d+)(?P<repair>-repair)?\.txt$")


def discover_outputs(model_dir: Path) -> list[dict]:
    """List published raw outputs in a model dir, sorted deterministically."""
    known = {t["id"] for t in list_tasks()}
    found = []
    for path in sorted(model_dir.glob("*.txt")):
        m = _ATTEMPT_RE.match(path.name)
        if not m or m.group("task") not in known:
            continue
        found.append({
            "task_id": m.group("task"),
            "attempt": int(m.group("attempt")),
            "phase": "repair" if m.group("repair") else "attempt",
            "path": path,
        })
    return found


def regrade(model_dir: Path, grader=grade_candidate) -> dict:
    """Re-grade all published outputs; return an audit report dict."""
    outputs = discover_outputs(model_dir)
    rows = []
    for item in outputs:
        code = extract_code(item["path"].read_text())
        res = grader(item["task_id"], code)
        rows.append({
            "task_id": item["task_id"],
            "attempt": item["attempt"],
            "phase": item["phase"],
            "compiles": res.compiles,
            "passes": res.passes,
            "error_class": res.error_class,
            "seconds": res.seconds,
            "raw_output_path": str(item["path"].relative_to(ROOT))
            if item["path"].is_relative_to(ROOT) else str(item["path"]),
        })
    attempts = [r for r in rows if r["phase"] == "attempt"]
    repairs = {r["task_id"]: r for r in rows if r["phase"] == "repair"}
    pass_at_1 = sum(1 for r in attempts if r["passes"])
    after_repair = sum(
        1 for r in attempts
        if r["passes"] or (r["task_id"] in repairs and repairs[r["task_id"]]["passes"])
    )
    return {
        "model_dir": str(model_dir.relative_to(ROOT)) if model_dir.is_relative_to(ROOT) else str(model_dir),
        "blood_version": BLOOD_VERSION_PIN,
        "tasks_attempted": len(attempts),
        "compile_passes_attempt1": sum(1 for r in attempts if r["compiles"]),
        "pass_at_1_count": pass_at_1,
        "pass_at_1": round(pass_at_1 / len(attempts), 4) if attempts else 0.0,
        "after_repair_count": after_repair,
        "after_repair_rate": round(after_repair / len(attempts), 4) if attempts else 0.0,
        "rows": rows,
    }


def compare(report: dict, claimed: dict) -> list[str]:
    """Return mismatch descriptions between re-graded and claimed counts."""
    mismatches = []
    for key, expected in claimed.items():
        actual = report.get(key)
        if actual != expected:
            mismatches.append(f"{key}: claimed {expected}, re-graded {actual}")
    return mismatches


# Numbers published in README.md for the first real run.
CLAIMED_MUSE_SPARK = {
    "tasks_attempted": 24,
    "pass_at_1_count": 2,
    "after_repair_count": 10,
}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--model-dir", default="results/muse-spark-1.3")
    ap.add_argument("--write", action="store_true",
                    help="write results/regrade-report.json")
    ap.add_argument("--check-claimed", action="store_true",
                    help="exit 1 if re-graded counts differ from README claims")
    args = ap.parse_args(argv)
    model_dir = Path(args.model_dir)
    if not model_dir.is_absolute():
        model_dir = ROOT / model_dir
    report = regrade(model_dir)
    print(json.dumps({k: v for k, v in report.items() if k != "rows"}, indent=2))
    if args.write:
        out = ROOT / "results" / "regrade-report.json"
        out.write_text(json.dumps(report, indent=2))
        print(f"wrote {out.relative_to(ROOT)}")
    if args.check_claimed:
        mismatches = compare(report, CLAIMED_MUSE_SPARK)
        if mismatches:
            print("MISMATCH vs published claims:")
            for m in mismatches:
                print(" -", m)
            return 1
        print("re-graded counts match published claims")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
