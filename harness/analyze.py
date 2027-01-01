"""Failure-mode analysis for benchmark runs.

A leaderboard score says *when* a model fails; this module says *why*.
It classifies the compiler diagnostics already published under results/
into a fine-grained taxonomy (the specific Rust-ism or Blood rule the
model tripped on), breaks pass rates down by task tier, and tracks how
failures move after one compiler-feedback repair round.

Everything here is derived from the saved diagnostics files. No model
is re-run and no number is estimated: if a diagnostics file is missing,
the analysis says so instead of guessing.

Usage:
    python3 -m harness.analyze                 # print report for all runs
    python3 -m harness.analyze --write         # also write docs/failure-analysis.md
                                               # and results/failure-analysis.json
"""
from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"
TASKS = ROOT / "tasks"

# Ordered most-specific first: the first pattern that matches the
# diagnostic text wins, so "let mut" is not swallowed by generic syntax.
# Each entry: (label, needles, plain-language explanation)
TAXONOMY: list[tuple[str, tuple[str, ...], str]] = [
    ("pass", ("passed=1",), "Compiled and passed the hidden tests."),
    ("rustism_let_mut", ("`let mut` was removed", "old_syntax"),
     "Wrote Rust `let mut`; Blood locals are mutable until borrowed, so plain `let` is correct."),
    ("rustism_dot_path", ("a path uses dots",),
     "Wrote Rust `Vec::new()`; Blood paths use dots (`Vec.new()`)."),
    ("rustism_as_cast", ("no `as` cast operator",),
     "Wrote a Rust `as` cast; Blood converts with methods like `.to_i64()`."),
    ("str_indexing", ("does not support `[]` indexing",),
     "Indexed a string with `s[i]`; Blood uses `s.byte(i)` or `s[a..b]`."),
    ("hallucinated_stdlib", ("unbound_name", "no method", "not bound"),
     "Called a name or method that does not exist in Blood's stdlib."),
    ("type_mismatch", ("type_mismatch",),
     "Types did not line up (e.g. `u64` where `i64` was expected) and no conversion was applied."),
    ("ownership", ("ownership", "convention_mismatch", "borrow"),
     "Ownership/borrowing rule violation."),
    ("effects", ("needs {", "effect", "capabilit"),
     "Missing or wrong effect/capability declaration."),
    ("syntax", ("syntax_error", "parse"),
     "Other syntax the Blood parser rejects."),
]

LABELS = {label: why for label, _, why in TAXONOMY}
LABELS["other"] = "Diagnostic did not match a known category; read it raw."


def classify_diagnostic(text: str) -> str:
    """Map one compiler diagnostic blob to a taxonomy label."""
    if not text or not text.strip():
        return "other"
    for label, needles, _ in TAXONOMY:
        if any(n in text for n in needles):
            return label
    return "other"


def task_tiers() -> dict[str, str]:
    tiers = {}
    for d in sorted(TASKS.iterdir()):
        meta_file = d / "task.json"
        if meta_file.exists():
            meta = json.loads(meta_file.read_text())
            tiers[meta["id"]] = meta["tier"]
    return tiers


def analyze_run(run_dir: Path, tiers: dict[str, str] | None = None) -> dict:
    """Analyze one results/<model>/ directory from its diagnostics files."""
    tiers = tiers if tiers is not None else task_tiers()
    first = _load_diagnostics(run_dir / "diagnostics.json")
    repair = _load_diagnostics(run_dir / "repair-diagnostics.json")

    first_labels = {tid: classify_diagnostic(t) for tid, t in first.items()}
    repair_labels = {tid: classify_diagnostic(t) for tid, t in repair.items()}

    # A task counts as passing overall if it passed on attempt 1, or if
    # it was sent to repair and the repair attempt passed.
    final_pass = {
        tid for tid, label in first_labels.items() if label == "pass"
    } | {tid for tid, label in repair_labels.items() if label == "pass"}

    by_tier: dict[str, dict] = {}
    for tid in first_labels:
        tier = tiers.get(tid, "unknown")
        bucket = by_tier.setdefault(tier, {"tasks": 0, "pass_at_1": 0, "pass_after_repair": 0})
        bucket["tasks"] += 1
        bucket["pass_at_1"] += first_labels[tid] == "pass"
        bucket["pass_after_repair"] += tid in final_pass

    # How each first-attempt failure moved after repair feedback.
    transitions = Counter()
    for tid, label in repair_labels.items():
        transitions[(first_labels.get(tid, "unknown"), label)] += 1

    return {
        "model_dir": run_dir.name,
        "tasks_attempted": len(first_labels),
        "pass_at_1": sum(1 for l in first_labels.values() if l == "pass"),
        "repair_attempted": len(repair_labels),
        "pass_after_repair": len(final_pass),
        "first_attempt_failures": dict(Counter(
            l for l in first_labels.values() if l != "pass").most_common()),
        "repair_failures": dict(Counter(
            l for l in repair_labels.values() if l != "pass").most_common()),
        "by_tier": by_tier,
        "repair_transitions": [
            {"from": src, "to": dst, "count": n}
            for (src, dst), n in transitions.most_common()
        ],
        "per_task": {
            tid: {"tier": tiers.get(tid, "unknown"),
                  "first": first_labels[tid],
                  "repair": repair_labels.get(tid)}
            for tid in sorted(first_labels)
        },
    }


def _load_diagnostics(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}
    data = json.loads(path.read_text())
    if not isinstance(data, dict):
        raise ValueError(f"{path} must contain a JSON object of task_id -> diagnostics")
    return data


def discover_runs(results_dir: Path = RESULTS) -> list[Path]:
    return sorted(
        d for d in results_dir.iterdir()
        if d.is_dir() and (d / "diagnostics.json").exists()
    )


def render_markdown(analyses: list[dict]) -> str:
    lines = [
        "# Failure analysis",
        "",
        "Generated by `python3 -m harness.analyze --write` from the published",
        "compiler diagnostics under `results/`. Scores say when a model fails;",
        "this says why, and how failures move after one repair round.",
        "",
    ]
    for a in analyses:
        total = a["tasks_attempted"]
        lines += [
            f"## {a['model_dir']}",
            "",
            f"- pass@1: **{a['pass_at_1']}/{total}**"
            f" ({_pct(a['pass_at_1'], total)})",
            f"- after 1 repair round: **{a['pass_after_repair']}/{total}**"
            f" ({_pct(a['pass_after_repair'], total)}),"
            f" {a['repair_attempted']} tasks sent to repair",
            "",
            "### First-attempt failures",
            "",
            "| Failure mode | Count | What it means |",
            "|---|---|---|",
        ]
        for label, n in a["first_attempt_failures"].items():
            lines.append(f"| `{label}` | {n} | {LABELS.get(label, '')} |")
        if a["repair_failures"]:
            lines += ["", "### Still failing after repair", "",
                      "| Failure mode | Count | What it means |", "|---|---|---|"]
            for label, n in a["repair_failures"].items():
                lines.append(f"| `{label}` | {n} | {LABELS.get(label, '')} |")
        lines += ["", "### By tier", "",
                  "| Tier | Tasks | pass@1 | After repair |", "|---|---|---|---|"]
        for tier in ("easy", "medium", "hard", "unknown"):
            b = a["by_tier"].get(tier)
            if b:
                lines.append(
                    f"| {tier} | {b['tasks']} | {b['pass_at_1']} | {b['pass_after_repair']} |")
        if a["repair_transitions"]:
            lines += ["", "### Repair transitions (first attempt -> repair)", "",
                      "| From | To | Count |", "|---|---|---|"]
            for t in a["repair_transitions"]:
                lines.append(f"| `{t['from']}` | `{t['to']}` | {t['count']} |")
        lines.append("")
    lines += [
        "## Reading this",
        "",
        "First-attempt failures dominated by `rustism_*` labels mean the model is",
        "writing the language it knows (Rust) instead of Blood — expected for a",
        "language younger than its training data. The repair transitions are the",
        "agent-relevant signal: how much compiler feedback alone fixes, and which",
        "failure modes survive it (those need documentation or examples, not just",
        "diagnostics).",
        "",
    ]
    return "\n".join(lines)


def _pct(n: int, total: int) -> str:
    return f"{100 * n / total:.1f}%" if total else "n/a"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--write", action="store_true",
                        help="write docs/failure-analysis.md and results/failure-analysis.json")
    args = parser.parse_args(argv)

    runs = discover_runs()
    if not runs:
        print("No runs with diagnostics.json found under results/ — nothing to analyze.")
        return 1
    analyses = [analyze_run(r) for r in runs]
    report = render_markdown(analyses)
    print(report)
    if args.write:
        (ROOT / "docs" / "failure-analysis.md").write_text(report)
        (RESULTS / "failure-analysis.json").write_text(
            json.dumps(analyses, indent=2) + "\n")
        print("Wrote docs/failure-analysis.md and results/failure-analysis.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
