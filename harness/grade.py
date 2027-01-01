"""Grading core: candidate Blood code + hidden tests -> verdict.

A candidate is graded in a throwaway Blood package:
  package.blood, main.blood (candidate), hidden_test.blood (ours)
`blood check` decides compiles; `blood test` decides passes.
No candidate code is ever run outside `blood test` in that temp package,
and every invocation has a timeout.
"""
from __future__ import annotations
import json, os, re, shutil, subprocess, tempfile, time
from dataclasses import dataclass, asdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TASKS = ROOT / "tasks"
BLOOD = os.environ.get("BLOOD_BIN", str(Path.home() / ".blood/bin/blood"))
BLOOD_VERSION_PIN = "0.0.30"

PACKAGE = 'Package {\n    name: "bench"\n    version: "0.1.0"\n    entry: "bench.main"\n}\n'
MAIN_STUB = 'namespace bench\n\npub fn main() needs { std.sys.Stdio } fails { std.sys.IoError } {\n    std.sys.Stdio.write_out("bench\\n")?\n}\n'

ERROR_PATTERNS = [
    ("rustism_old_syntax", r"old_syntax|let mut|a path uses dots"),
    ("ownership", r"ownership|move|borrow|convention_mismatch|view"),
    ("syntax", r"syntax|parse|unexpected|untyped_literal"),
    ("effects", r"needs|fails|effect|capabilit"),
    ("hallucinated_stdlib", r"unknown|not found|no such|undefined|unresolved"),
    ("type", r"type|mismatch|expected"),
]

def classify_error(text: str) -> str:
    low = text.lower()
    for name, pat in ERROR_PATTERNS:
        if re.search(pat, low):
            return name
    return "other"

def list_tasks() -> list[dict]:
    out = []
    for d in sorted(TASKS.iterdir()):
        meta = json.loads((d / "task.json").read_text())
        meta["dir"] = str(d)
        out.append(meta)
    return out

@dataclass
class GradeResult:
    task_id: str
    compiles: bool
    passes: bool
    error_class: str | None
    diagnostics: str
    seconds: float

def _run(cmd, cwd, timeout=120):
    try:
        p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout)
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    except subprocess.TimeoutExpired as e:
        return 124, f"timeout after {timeout}s: {e}"

def grade_candidate(task_id: str, code: str, timeout: int = 120) -> GradeResult:
    """Grade one candidate solution for one task."""
    task_dir = TASKS / task_id
    if not task_dir.is_dir():
        raise KeyError(f"unknown task {task_id}")
    hidden = (task_dir / "hidden_test.blood").read_text()
    start = time.time()
    with tempfile.TemporaryDirectory(prefix="bloodbench-") as td:
        pkg = Path(td)
        (pkg / "package.blood").write_text(PACKAGE)
        # candidate code goes in main.blood; ensure a main() exists for entry
        body = code if "fn main" in code else code.rstrip() + "\n\n" + MAIN_STUB.split("\n\n", 1)[1]
        (pkg / "main.blood").write_text(body)
        (pkg / "hidden_test.blood").write_text(hidden)
        rc, out = _run([BLOOD, "check"], pkg, timeout)
        if rc != 0:
            return GradeResult(task_id, False, False, classify_error(out), out[-4000:], round(time.time()-start, 2))
        rc, out = _run([BLOOD, "test"], pkg, timeout)
        passed = rc == 0 and "failed=0" in out and "refused=0" in out
        return GradeResult(task_id, True, passed, None if passed else classify_error(out), out[-4000:], round(time.time()-start, 2))

def pass_at_k(results: list[bool], k: int = 1) -> float:
    """Unbiased pass@k estimator for one task's samples (n >= k)."""
    n = len(results); c = sum(results)
    if n == 0:
        return 0.0
    if n - c < k:
        return 1.0
    from math import comb
    return 1.0 - comb(n - c, k) / comb(n, k)

def summarize(records: list[dict]) -> dict:
    """records: [{model, task_id, tier, compiles, passes, repaired}] -> leaderboard rows."""
    by_model: dict[str, list[dict]] = {}
    for r in records:
        by_model.setdefault(r["model"], []).append(r)
    rows = []
    for model, rs in sorted(by_model.items()):
        tasks = {}
        for r in rs:
            tasks.setdefault(r["task_id"], []).append(r)
        rows.append({
            "model": model,
            "tasks_attempted": len(tasks),
            "compile_rate": round(sum(r["compiles"] for r in rs) / len(rs), 4),
            "pass_at_1": round(sum(pass_at_k([x["passes"] for x in v], 1) for v in tasks.values()) / len(tasks), 4),
            "repair_rate": round(sum(1 for r in rs if r.get("repaired")) / len(rs), 4),
        })
    rows.sort(key=lambda r: -r["pass_at_1"])
    return {"blood_version": BLOOD_VERSION_PIN, "rows": rows}

RESULT_SCHEMA = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "can-ai-write-blood result record",
    "type": "object",
    "required": ["model", "task_id", "tier", "attempt", "compiles", "passes", "repaired", "error_class", "blood_version", "prompt_sha256", "raw_output_path"],
    "properties": {
        "model": {"type": "string"}, "task_id": {"type": "string"},
        "tier": {"enum": ["easy", "medium", "hard"]},
        "attempt": {"type": "integer", "minimum": 1},
        "compiles": {"type": "boolean"}, "passes": {"type": "boolean"},
        "repaired": {"type": "boolean"},
        "error_class": {"type": ["string", "null"]},
        "blood_version": {"type": "string"},
        "prompt_sha256": {"type": "string"},
        "raw_output_path": {"type": "string"},
    },
}
