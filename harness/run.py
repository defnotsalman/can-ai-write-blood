"""Model runner + repair loop + leaderboard generator.

Real model runs need API keys (env vars, never committed):
  OPENAI_API_KEY, ANTHROPIC_API_KEY, GEMINI_API_KEY, OPENROUTER_API_KEY
Without keys, `--baseline` grades the reference solutions (must pass)
and an empty stub (must fail) to prove the grader discriminates.
No LLM numbers are ever fabricated: pending models are labeled pending.
"""
from __future__ import annotations
import argparse, hashlib, json, os, sys, urllib.request
from pathlib import Path
from .grade import ROOT, TASKS, grade_candidate, list_tasks, summarize, RESULT_SCHEMA, BLOOD_VERSION_PIN

PENDING_MODELS = [
    {"model": "gpt-5.x (OpenAI)", "needs": "OPENAI_API_KEY"},
    {"model": "claude-sonnet/opus (Anthropic)", "needs": "ANTHROPIC_API_KEY"},
    {"model": "gemini (Google)", "needs": "GEMINI_API_KEY"},
    {"model": "open models via OpenRouter", "needs": "OPENROUTER_API_KEY"},
]

def extract_code(text: str) -> str:
    if "```" in text:
        parts = text.split("```")
        for p in parts[1::2]:
            p = p.strip()
            if p.startswith("blood"):
                p = p[5:].strip()
            if "namespace" in p or "fn solve" in p:
                return p
    return text.strip()

def call_openai_compatible(base_url: str, api_key: str, model: str, prompt: str) -> str:
    body = json.dumps({"model": model, "messages": [{"role": "user", "content": prompt}], "temperature": 0}).encode()
    req = urllib.request.Request(base_url.rstrip("/") + "/chat/completions", data=body,
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=180) as r:
        return json.loads(r.read())["choices"][0]["message"]["content"]

def run_model(model: str, base_url: str, api_key: str, attempts: int = 1, repair: bool = True, out_dir: Path | None = None, repair_rounds: int = 1, caller=None, grader=None):
    """pass@k sampling + up to `repair_rounds` repair rounds.

    Each round feeds the latest compiler diagnostics back to the model and
    re-grades. Records carry `repair_rounds_used` so repair *depth* (how
    many feedback rounds a pass needed) is measurable, not just pass/fail
    after one round. `caller`/`grader` are injectable for offline tests.
    """
    caller = caller or (lambda prompt: call_openai_compatible(base_url, api_key, model, prompt))
    grader = grader or grade_candidate
    records = []
    out_dir = out_dir or (ROOT / "results" / model.replace("/", "_"))
    out_dir.mkdir(parents=True, exist_ok=True)
    for task in list_tasks():
        prompt = (TASKS / task["id"] / "prompt.md").read_text()
        for attempt in range(1, attempts + 1):
            raw = caller(prompt)
            raw_path = out_dir / f"{task['id']}-a{attempt}.txt"
            raw_path.write_text(raw)
            res = grader(task["id"], extract_code(raw))
            repaired = False
            repair_rounds_used = 0
            rounds = repair_rounds if repair else 0
            while not res.passes and repair_rounds_used < rounds:
                repair_rounds_used += 1
                fix_prompt = prompt + f"\n\nYour previous code failed with these Blood diagnostics:\n{res.diagnostics[-2000:]}\nReturn the complete corrected file only."
                raw2 = caller(fix_prompt)
                suffix = "-repair" if repair_rounds_used == 1 else f"-repair{repair_rounds_used}"
                (out_dir / f"{task['id']}-a{attempt}{suffix}.txt").write_text(raw2)
                res = grader(task["id"], extract_code(raw2))
                repaired = res.passes
            records.append({"model": model, "task_id": task["id"], "tier": task["tier"],
                "attempt": attempt, "compiles": res.compiles, "passes": res.passes,
                "repaired": repaired, "repair_rounds_used": repair_rounds_used,
                "error_class": res.error_class,
                "blood_version": BLOOD_VERSION_PIN,
                "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(),
                "raw_output_path": str(raw_path.relative_to(ROOT)) if raw_path.is_relative_to(ROOT) else str(raw_path)})
    return records

def run_baseline():
    records = []
    for task in list_tasks():
        ref = (TASKS / task["id"] / "reference.blood").read_text()
        res = grade_candidate(task["id"], ref)
        records.append({"model": "reference-solution (baseline)", "task_id": task["id"], "tier": task["tier"],
            "attempt": 1, "compiles": res.compiles, "passes": res.passes, "repaired": False,
            "error_class": res.error_class, "blood_version": BLOOD_VERSION_PIN,
            "prompt_sha256": "", "raw_output_path": f"tasks/{task['id']}/reference.blood"})
        stub = "namespace bench\n\n" + task["signature"] + " {\n    0\n}\n" if "-> i64" in task["signature"] else "namespace bench\n"
        res2 = grade_candidate(task["id"], stub)
        records.append({"model": "empty-stub (baseline)", "task_id": task["id"], "tier": task["tier"],
            "attempt": 1, "compiles": res2.compiles, "passes": res2.passes, "repaired": False,
            "error_class": res2.error_class, "blood_version": BLOOD_VERSION_PIN,
            "prompt_sha256": "", "raw_output_path": ""})
    return records

def leaderboard_html(summary: dict, pending: list[dict]) -> str:
    rows = "".join(f"<tr><td>{r['model']}</td><td>{r['tasks_attempted']}</td><td>{r['compile_rate']:.0%}</td><td>{r['pass_at_1']:.0%}</td><td>{r['repair_rate']:.0%}</td></tr>" for r in summary["rows"])
    pend = "".join(f"<tr><td>{p['model']}</td><td colspan=4>pending — needs {p['needs']}</td></tr>" for p in pending)
    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<title>Can AI write Blood? — LLM leaderboard</title>
<style>body{{font-family:system-ui;max-width:760px;margin:40px auto;padding:0 16px;background:#14060a;color:#f5e9ec}}
table{{border-collapse:collapse;width:100%}}td,th{{border-bottom:1px solid #5a1626;padding:8px;text-align:left}}
h1{{color:#ff4d6d}}</style></head><body>
<h1>Can AI write Blood? 🩸</h1>
<p>LLMs graded on {summary.get('task_count','?')} tiered tasks in Blood {summary['blood_version']} — a language no model was trained on. Prompts and raw outputs are published for fairness.</p>
<table><tr><th>Model</th><th>Tasks</th><th>Compiles</th><th>pass@1</th><th>Repair rate</th></tr>{rows}{pend}</table>
<p>Baselines prove the grader discriminates; real model rows appear only after keyed runs. No fabricated numbers.</p>
</body></html>"""

def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--baseline", action="store_true")
    ap.add_argument("--model"); ap.add_argument("--base-url", default="https://api.openai.com/v1")
    ap.add_argument("--api-key-env", default="OPENAI_API_KEY"); ap.add_argument("--attempts", type=int, default=1)
    ap.add_argument("--repair-rounds", type=int, default=1, help="compiler-feedback repair rounds per attempt")
    args = ap.parse_args(argv)
    if args.baseline:
        records = run_baseline()
    elif args.model:
        key = os.environ.get(args.api_key_env)
        if not key:
            print(f"missing {args.api_key_env}; model run pending, not fabricated", file=sys.stderr); return 2
        records = run_model(args.model, args.base_url, key, args.attempts, repair_rounds=args.repair_rounds)
    else:
        ap.print_help(); return 1
    (ROOT / "results").mkdir(exist_ok=True)
    (ROOT / "results" / "records.json").write_text(json.dumps(records, indent=2))
    (ROOT / "results" / "schema.json").write_text(json.dumps(RESULT_SCHEMA, indent=2))
    summary = summarize(records); summary["task_count"] = len(list_tasks())
    (ROOT / "docs").mkdir(exist_ok=True)
    (ROOT / "docs" / "index.html").write_text(leaderboard_html(summary, PENDING_MODELS))
    print(json.dumps(summary, indent=2))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
