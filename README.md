# Can AI write Blood? 🩸

![Blood 0.0.30](https://img.shields.io/badge/Blood-0.0.30-ff4d6d) ![Tasks](https://img.shields.io/badge/tasks-24-5a1626) ![License MIT](https://img.shields.io/badge/license-MIT-green) ![No fabricated numbers](https://img.shields.io/badge/results-real%20only-blue)

![Demo](docs/demo.svg)

![Leaderboard](docs/leaderboard.svg)

**The first LLM benchmark for the Blood programming language** — graded by the compiler itself.

Blood went public on 2026-12-22. No LLM was trained on it. So: give several models the same tasks in this brand-new language, grade with `blood check` + `blood test`, publish a leaderboard and the common mistakes.

## Status (honest)

Phase 1 (task suite, grading harness, repair loop, leaderboard) is done and verified against baselines. **First real model run is in:** Muse Spark 1.3, run through Muse with no external API key, answering from the published prompts only (no reference solutions, no hidden tests, no compiler iteration on attempt 1). Other models are pending API keys and labeled pending. No fabricated results, ever.

## First results

| Model | Compiles | pass@1 | After 1 repair round |
|---|---|---|---|
| Reference solutions (baseline) | 100% | 100% | — |
| **Muse Spark 1.3** | **8.3%** (2/24) | **8.3%** (2/24) | **41.7%** (10/24) |
| Empty stub (baseline) | 46% | 0% | — |

**The common mistake:** 22 of 24 first attempts died on Rust-isms — `let mut` (removed in Blood; locals are mutable until borrowed) and `Vec::new()` (Blood paths use dots: `Vec.new()`). The model writes Rust-flavored Blood because Blood postdates its training. One repair round feeding the compiler diagnostics back fixed 8 more tasks — that self-correction jump is exactly what an agent-first language is betting on.

Raw outputs: `results/muse-spark-1.3/` (attempt + repair + diagnostics). Re-grade them yourself with the harness.

## Failure analysis

Scores say when a model fails; [`docs/failure-analysis.md`](docs/failure-analysis.md) says why. `python3 -m harness.analyze --write` classifies every published diagnostic into a fine-grained taxonomy, breaks results down by tier, and tracks how failures move after repair feedback. For the first run: attempt 1 failed on `let mut` 18 times and `Vec::new()` 4 times; after repair the survivors were mostly string indexing (`s[i]` instead of `s.byte(i)`, 6 tasks) — the kind of thing compiler feedback alone does not teach. Machine-readable output: `results/failure-analysis.json`.

Baseline proof the grader discriminates (Blood 0.0.30, 24 tasks):

| Baseline | Compiles | pass@1 |
|---|---|---|
| Reference solutions | 100% | 100% |
| Empty stub | 46% | 0% |

## Reproducibility audit (2027-01-02)

Published numbers are only worth trusting if anyone can reproduce them from
the published artefacts alone. `harness/regrade.py` re-grades every raw
attempt and repair under `results/muse-spark-1.3/` with the real compiler
and hidden tests — no API keys, no model calls:

```bash
python3 -m harness.regrade --write --check-claimed
```

Result: **pass@1 2/24 and 10/24 after repair, exactly matching the claims
above** (`results/regrade-report.json`). The repair loop is also no longer
single-shot: `--repair-rounds N` feeds diagnostics back for up to N rounds
and records `repair_rounds_used` per task, so repair *depth* — how many
feedback rounds a pass needed — is measurable on the next model runs.
Harness tests: 17/17.

## The benchmark

- **24 tiered tasks** (8 easy / 8 medium / 8 hard): strings, ownership-heavy collections, parsers, RPN, Roman numerals, bracket matching, CSV, two-sum…
- Each task: published prompt (`tasks/<id>/prompt.md`), exact signature, hidden tests, and a reference solution verified with `blood check`/`blood test`.
- **Grading:** candidate code is dropped into a throwaway Blood package with the hidden tests; `blood check` decides *compiles*, `blood test` decides *passes*. Timeouts on every invocation.
- **Metrics:** compile rate, pass@1 / pass@k (unbiased estimator), and **repair rate** — feed the compiler diagnostics back once and measure self-correction. That last number is the interesting one for an agent-first language.
- **Error taxonomy:** ownership / syntax / effects / hallucinated-stdlib / type, classified from diagnostics.

## Methodology & fairness

- Identical published prompts for every model; prompt SHA-256 recorded per result.
- Raw model outputs are saved and published (`results/`) — anyone can re-grade them.
- Temperature 0, Blood version pinned (0.0.30); rerun script included so anyone can reproduce.
- Contamination note: tasks are original and Blood postdates model training cutoffs we know of; as Blood enters training data, monthly reruns will show it. That trend is part of the point.
- Results schema: `results/schema.json`.

## Run it

```bash
# prove the grader (no keys needed)
python3 -m harness.run --baseline

# real model run (OpenAI-compatible endpoint)
OPENAI_API_KEY=... python3 -m harness.run --model <model-id> --attempts 5
OPENROUTER_API_KEY=... python3 -m harness.run --model <model-id> \
  --base-url https://openrouter.ai/api/v1 --api-key-env OPENROUTER_API_KEY
```

Leaderboard page is generated to `docs/index.html` (GitHub Pages-ready).

## Needed for more models

API keys for the models to rank: OpenAI, Anthropic, Google Gemini, and/or OpenRouter (one OpenRouter key covers many open models). Keys stay in env vars, never committed.

## CV line

Built the first LLM benchmark for the Blood language: 24 tiered tasks graded by compiler+tests, pass@k + repair-loop self-correction metrics, error taxonomy, and a public leaderboard with published prompts and raw outputs.

## License

MIT. Blood itself: https://github.com/anomalyco/blood

## Repo metadata (suggested)

- **Description:** The first LLM benchmark for the Blood programming language — 24 tiered tasks graded by `blood check` + `blood test`, pass@k + repair-loop metrics, public leaderboard.
- **Topics:** `blood-lang`, `llm-benchmark`, `llm-evaluation`, `ai-agents`, `programming-languages`, `compiler`, `pass-at-k`, `code-generation`
- **Website:** GitHub Pages from `docs/` (leaderboard).
