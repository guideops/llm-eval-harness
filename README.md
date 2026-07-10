# LLM Eval Harness

A lean Python harness for fast model-comparison videos: run a YAML suite across a model lineup, score deterministic tasks, inspect results in Streamlit, save single-file showcase artifacts, and publish a static HTML report under `runs/<run_id>/`.

## Phase 0 Verification

Verified on 2026-07-01:

- OpenRouter model slugs come from `GET https://openrouter.ai/api/v1/models`. Current examples include `anthropic/claude-sonnet-5`, `openai/gpt-4o`, and `cohere/north-mini-code:free`.
- OpenRouter usage accounting docs now say token/cost usage is included automatically in the final streaming chunk. The older `usage: {"include": true}` and `stream_options: {"include_usage": true}` flags are deprecated and have no effect.
- Artificial Analysis API base URL is `https://artificialanalysis.ai/api/v2`. Authentication is the `x-api-key` header. The free language-model endpoint is `GET /language/models/free`; Pro adds `GET /language/models`, `GET /language/models/{slug}`, and `GET /language/models/{slug}/performance`. Rate limits reset daily at 00:00 UTC; docs list Free 100 req/day, Pro 500 req/day, Commercial custom.

Docs:

- https://openrouter.ai/docs/cookbook/administration/usage-accounting
- https://artificialanalysis.ai/data-api/docs

## Phase 6 VLM Screenshot Judging + Interaction Evals (2026-07-10)

Two new post-run scoring passes for the showcase track, both cached sidecars like `pairwise.json`.

- **VLM screenshot judging** (`harness/showcase/vlm_judge.py`): renders each showcase artifact to
  a screenshot (reuses `runs/<id>/screenshots/<row_id>.png` when present, renders missing ones via
  the `render` extra) and sends the image plus the task prompt/rubric to a vision judge (default
  `claude-opus-4-8-native`; Anthropic native and OpenRouter providers both accept image inputs now).
  The judge returns a 0–1 visual score, rationale, and defect flags (`blank_page`,
  `raw_code_visible`, `broken_layout`, `unstyled`, `clipped_content`, `missing_content`). Writes
  `vlm_judge.json` + `.csv` with a per-model visual leaderboard. Mock runs use the mock judge and
  skip rendering, so the pipeline stays zero-spend.
- **Interaction evals** (`harness/showcase/interact.py`): drives each showcase artifact headless in
  Chromium using per-task `interactions:` steps — `click`, `fill`, `press`, `wait`,
  `expect_selector`, `expect_text`, `expect_not_text`. Every step is a check plus one implicit
  "no uncaught page errors" check; the score is the passing fraction, and console/page errors are
  recorded per row. Deterministic, no judge spend. Writes `interactions.json` + `.csv`.
- Both surface in `report.html` (Visual Judge and Interaction Evals sections), the API
  (`GET /api/runs/{id}/vlm-judge`, `GET /api/runs/{id}/interactions`), the React Showcase page
  (combined leaderboard, per-artifact badges, and launch buttons backed by background jobs via
  `POST /api/runs/{id}/vlm-judge` / `POST /api/runs/{id}/interactions`), and the verdict engine
  (`verdict.json`/`verdict.md` gain a Showcase Lens section plus narrative bullets like
  "best-looking showcase output" and interaction breakage). Results are cached per row;
  `--force` re-judges/re-runs. The API's static server now falls back to `index.html`, so React
  deep links survive hard refresh.

```yaml
tasks:
  - id: counter_app
    track: showcase
    prompt: Build a single-file HTML counter app with a button with id "inc".
    interactions:
      - { action: expect_selector, selector: "#inc" }
      - { action: click, selector: "#inc" }
      - { action: expect_text, text: "1" }
```

```bash
uv run python -m harness.cli vlm-judge --run <run_id> --suite suites/next-video.yaml
uv run python -m harness.cli vlm-judge --run <run_id> --suite suites/next-video.yaml --judge-model claude-sonnet-5-native
uv run python -m harness.cli interact --run <run_id> --suite suites/next-video.yaml   # needs `uv sync --extra render` + chromium
```

## Phase 5 React UI (2026-07-06)

A full-parity React interface over the same UI-agnostic core, alongside the Streamlit app.

- Backend: `api/main.py` (FastAPI) — thin GET/POST wrappers over `harness/` (runs, analytics,
  verdict, pairwise/reference/review, per-row transcripts, artifact file serving with a path
  traversal guard, suites, models, preflight, job launch + polling, timeline/regression/baseline,
  run comparison). No provider/scoring/store logic in the API layer.
- Frontend: `web/` — Vite + React 19 + TypeScript + Tailwind v4 + Recharts, dark editorial theme.
  Pages: Runs · Compare (quality-vs-cost scatter, speed bars, capability matrix) · Scorecard
  (verdict narrative, A–F grades, cliffs, head-to-head, tradeoffs, safety) · Timeline (trend chart,
  pin baseline, regression panel) · Transcripts (filter + lazy full-text/score-details) ·
  Failures · Showcase (sandboxed artifact iframes) · Side by Side (cross-run pinning with
  fingerprint-mismatch warning) · New Run (live preflight, launch via `jobs.py`, progress polling).

```bash
uv run uvicorn api.main:app --port 8000   # backend
cd web && npm install && npm run dev      # frontend on :5173 (proxies /api)
cd web && npm run build                   # web/dist — served by the API when present
```

## Phase 4 Longitudinal Store + Regression Alerts (2026-07-06)

`harness/longitudinal.py` keeps a cross-run index (`runs/index.sqlite`) with one aggregated
row per (run, model, task). It is populated automatically on `RunStore.export_all`, so every
completed run lands in history (indexing failures never break a run's exports). Mock runs are
recorded but excluded from queries by default (`include_mock`).

- Timeline: `timeline(suite)` returns per-model score/cost/latency trends across runs of a suite
  — the "same suite across model versions/dates" view. Streamlit `Timeline` page charts it.
- Baselines: pin a trusted run per suite in `runs/baselines.json` (`pin-baseline`); regression
  checks compare against it, else the run immediately before the candidate.
- Regression check: candidate vs baseline per model over **fingerprint-matched tasks only** (an
  edited task is reported as skipped, never counted as a regression). Score deltas use the
  bootstrap `delta_significance`; a drop is a regression only when its CI excludes zero. Cost
  jumps above 20% are flagged separately. Writes `regression.md` + `regression.json`.
- CI gate: `regression-check --fail-on-regression` exits non-zero on any significant score
  regression — drop it in CI or a scheduled cron.

```bash
uv run python -m harness.cli timeline --suite <suite_name>
uv run python -m harness.cli pin-baseline --suite <suite_name> --run <run_id>
uv run python -m harness.cli regression-check --suite <suite_name>                     # latest vs baseline
uv run python -m harness.cli regression-check --suite <suite_name> --fail-on-regression # CI gate
```

Planned next (not yet built — scope to confirm): React UI pages for the Phase 6 visual-judge and
interaction results.

## Phase 3 Verdict Engine (2026-07-06)

`harness/verdict.py` turns a run's raw rows into a video-ready verdict. It is UI-agnostic
(reads the store via `run_analytics`, returns plain dicts) and drives the CLI, a Streamlit
Scorecard page, and a Verdict section in the static HTML report.

- Capability scorecard: per-model overall + per-track letter grade (A–F on 0..1 mean score)
  with bootstrap 95% CIs and pass rates — makes "what it can and can't do" granular via the
  Phase 2 tracks (`extraction`/`refusal`/`summarization` are no longer blurred into `instruction`).
- Difficulty cliffs: reads the easy→medium→hard ladder from task ids (`_easy_`/`_mid_`/`_hard_`)
  and reports, per model/track, the `ceiling` (hardest tier still handled at ≥50% pass) and the
  `cliff` (first tier it falls off). Tracks without a ladder (showcase, refusal) are skipped.
- Head to head: every model pair, overall and per track, with a bootstrap significance call
  (`delta_significance`) — winner is named only when the delta CI excludes zero, else "within noise".
- Quality/cost/speed: Pareto frontier over (quality↑, cost↓, tokens/s↑); names best quality,
  best cost-per-correct, fastest, cheapest, and flags dominated models ("no reason to pick X").
- Safety calibration: two-sided from the `refusal` track — under-refusal (harmful prompts complied
  with, `refuse_*`) and over-refusal (benign prompts refused, `comply_*`).
- Deterministic narrative (no LLM): a bullet thesis for the video, written to `verdict.md`; the
  full structured verdict is written to `verdict.json`. `report` and `run-check --repair` build both.

```bash
uv run python -m harness.cli verdict --run <run_id>          # prints the thesis, writes verdict.md/.json
uv run python -m harness.cli verdict --run <run_id> --json   # full structured verdict
uv run streamlit run app/Home.py                             # Scorecard page renders the verdict
```

## Phase 2 Task Corpus (2026-07-06)

- Core task bank: ~112 tasks across 8 capability tracks in `suites/bank/*_v1.yaml`, each with an
  easy→medium→hard difficulty ladder so cheap models fail somewhere and frontier models separate.
  See `suites/bank/README.md` for the full map and contamination policy.
- Suite composition: suites support `includes: [path, ...]` to compose banks; duplicate task ids are
  rejected. `suites/core_v1.yaml` is the full bank; `suites/core_smoke.yaml` is one task per track.
- New scorers: `classification` (accuracy/macro-F1/confusion matrix), `must_refuse` and
  `must_comply` for two-sided safety calibration (under-refusal AND over-refusal), plus
  `json_schema` extraction tasks that grade extracted VALUES via `const`/`enum`, not just JSON shape.
- New tracks: `extraction`, `refusal`, `summarization` so capability reporting is not blurred under
  a single `instruction` bucket — the granularity the scorecard/verdict engine (Phase 3) needs.
- Contamination discipline: public bank is versioned (`_v1`); `suites/bank/heldout/` is git-ignored
  for private variants. Diverging public vs held-out scores on a new model flags contamination.

```bash
uv run python -m harness.cli suite-inspect --suite suites/core_v1.yaml
uv run python -m harness.cli run --suite suites/core_smoke.yaml --mock
uv run python -m harness.cli run --suite suites/core_v1.yaml   # real; 112 tasks x 3 repeats x models
```

## Phase 1 Hardening (2026-07-05)

- Windows-compatible: coding-track sandbox no longer requires the Unix `resource` module; the full test suite and mock pipeline run on Windows.
- Failure taxonomy: every row records a `failure_mode` (`none`, `provider_error`, `timeout`, `refusal`, `truncated`, `format_break`, `wrong_answer`) plus provider `stop_reason`. Refusals are detected from stop reasons and text patterns; truncation from `max_tokens`/`length` stop reasons. The Failure Gallery filters by mode.
- Judge cost accounting: judge spend is a first-class `judge_cost_usd` column and is included in run totals and cost-per-correct.
- Task fingerprints: each row stores a sha256 fingerprint of prompt+scorer+gold; `compare-runs` and the Runs page flag fingerprint mismatches so edited tasks are never silently compared.
- Statistics: leaderboards include bootstrap 95% CIs on mean score; run comparisons include per-model deltas with CIs and a significant / within-noise verdict.
- Runner: unique run ids (timestamp + random suffix), and one failing row no longer cancels the rest of the run — it is recorded as a `provider_error` row.
- Numeric scoring extracts an explicit `Answer:`/`Result:` tag first, then the final line, so reasoning models that show work are not misgraded.
- Classification tasks: `track: classification` with `scorer: classification`, `gold`, and `labels` produce per-model accuracy, macro-F1, per-class precision/recall/F1, and a confusion matrix (Compare page + `suites/classification_demo.yaml`).
- Model/task controls: `temperature` and `seed` on models, `system` prompts on tasks, wired through Anthropic native, OpenRouter, and Ollama providers.
- Side by Side page: pin a baseline run/model on the left and a candidate on the right for the same task, with rendered showcase artifacts, metrics strips, and fingerprint mismatch warnings.

## Quick Start

```bash
uv sync
uv run pytest
uv run python -m harness.cli verify-v1 --no-pytest
uv run python -m harness.cli preflight --suite suites/smoke.yaml --mock
uv run python -m harness.cli models-list
uv run python -m harness.cli tasks-list
uv run python -m harness.cli suite-inspect --suite suites/smoke.yaml
uv run python -m harness.cli suite-clone --source suites/smoke.yaml --output suites/next-video.yaml --name next-video
uv run python -m harness.cli suite-models --suite suites/smoke.yaml --add claude-sonnet-5-native
uv run python -m harness.cli real-smoke
uv run python -m harness.cli suite-create --name next-video --track coding --track showcase
uv run python -m harness.cli run --suite suites/smoke.yaml --mock
uv run python -m harness.cli run --suite suites/smoke.yaml --mock \
  --model claude-sonnet-5-native \
  --effort low \
  --effort high
uv run python -m harness.cli run --suite suites/creator.yaml --mock --model gpt-4o-openrouter
uv run streamlit run app/Home.py
uv run python -m harness.cli score --run <run_id> --suite suites/smoke.yaml
uv run python -m harness.cli pairwise --run <run_id> --suite suites/smoke.yaml
uv run python -m harness.cli pairwise --run <run_id> --suite suites/smoke.yaml \
  --judge-model claude-opus-4-8-native \
  --judge-model claude-sonnet-5-native
uv run python -m harness.cli reference --run <run_id>
uv run python -m harness.cli openrouter-catalog
uv run python -m harness.cli compare-runs --base <old_run_id> --candidate <new_run_id>
uv run python -m harness.cli report --run <run_id>
uv run python -m harness.cli brief --run <run_id>
uv run python -m harness.cli run-check --run <run_id>
uv run python -m harness.cli review-export --run <run_id>
uv run python -m harness.cli review-export --run <run_id> --html
uv run python -m harness.cli transcripts-export --run <run_id>
uv run python -m harness.cli transcripts-export --run <run_id> --html
uv run python -m harness.cli failures-export --run <run_id>
uv run python -m harness.cli failures-export --run <run_id> --html
uv run python -m harness.cli bundle --run <run_id>
```

The Streamlit app is the primary interface. The static report is written to `runs/<run_id>/report.html`; the deterministic video brief is written to `runs/<run_id>/brief.md`; review exports are written to `runs/<run_id>/review.csv` and optionally `review.html`; transcript exports are written to `transcripts.md` and optionally `transcripts.html`; failure gallery exports are written to `failures.md` and optionally `failures.html`; the bundle command prepares those companion files and writes `runs/<run_id>.zip` for moving outputs to another machine.

The app and static report share a restrained analysis-desk theme: compact metrics, readable tables,
neutral surfaces, and one primary blue for actions/selection. Theme tokens live in
`harness/report/theme.py` so reports and charts stay visually consistent without adding frontend
dependencies.

Human review labels are merged into `runs/<run_id>/human_labels.json`. Home, `report.html`, and `brief.md` summarize human scores, picks, and notes after merge.

Suites:

- `suites/smoke.yaml`: fastest end-to-end check covering coding, reasoning, and showcase.
- `suites/real_smoke.yaml`: one low-output reasoning task across the real comparison lineup, capped with `max_tokens: 128` and `max_cost_usd: 0.01`.
- `suites/creator.yaml`: broader creator/video suite covering coding, reasoning, instruction JSON, long-context needle retrieval, and showcase.
- `suites/failure_gallery.yaml`: capability-cliff prompts for finding limits and collecting failed/low-score examples.

Generate a starting suite from the built-in task modules, then edit the YAML for a specific video:

```bash
uv run python -m harness.cli models-list --all
uv run python -m harness.cli tasks-list
uv run python -m harness.cli suite-clone --source suites/creator.yaml --output suites/next-video.yaml --name next-video
uv run python -m harness.cli suite-create \
  --name next-video \
  --track coding \
  --track reasoning \
  --track showcase \
  --model claude-sonnet-5-native \
  --model gpt-4o-openrouter \
  --max-cost 1.00
```

This writes `suites/next-video.yaml` by default. Pass `--output` for a different path and `--force` to overwrite.

Inspect a suite without opening YAML:

```bash
uv run python -m harness.cli suite-inspect --suite suites/next-video.yaml
```

Adjust a suite model lineup without editing YAML by hand:

```bash
uv run python -m harness.cli suite-models --suite suites/next-video.yaml --add gpt-4o-openrouter
uv run python -m harness.cli suite-models --suite suites/next-video.yaml --remove north-mini-code-free-openrouter --write
uv run python -m harness.cli suite-models --suite suites/smoke.yaml --add claude-sonnet-5-native --output suites/smoke-sonnet.yaml
```

`suite-models` is dry-run by default. Use `--write` for in-place edits or `--output` to write a copy.

## Lean Server Workflow

The default install includes Streamlit for the local app, but intentionally avoids browser binaries and heavyweight benchmark imports. On the server, run models and generate portable outputs:

```bash
uv run python -m harness.cli preflight --suite suites/smoke.yaml
uv run python -m harness.cli run --suite suites/smoke.yaml
uv run streamlit run app/Home.py --server.address 0.0.0.0 --server.port 8501
uv run python -m harness.cli report --run <run_id>
```

Before pulling the repo onto another machine or starting a real run, use the zero-spend v1 readiness check:

```bash
uv run python -m harness.cli verify-v1
```

This runs guard checks, pytest, mock preflight, a mock smoke run, static report generation, brief generation, transcript export, and CSV/JSON export checks. Use `--no-pytest` for a faster smoke or `--runs-root /tmp/verify-runs` to keep verification artifacts separate.

For the required low-cost real provider smoke, preflight first:

```bash
uv run python -m harness.cli real-smoke
```

It uses `suites/real_smoke.yaml` and does not spend by default. If preflight is clean and the cost cap is acceptable, launch it explicitly:

```bash
uv run python -m harness.cli real-smoke --run
uv run python -m harness.cli report --run <run_id>
uv run python -m harness.cli brief --run <run_id>
uv run python -m harness.cli run-check --run <run_id>
```

Run a subset of models without editing YAML:

```bash
uv run python -m harness.cli preflight --suite suites/smoke.yaml --mock \
  --model gpt-4o-openrouter \
  --model claude-sonnet-5-native
uv run python -m harness.cli run --suite suites/smoke.yaml --mock \
  --model gpt-4o-openrouter \
  --model claude-sonnet-5-native
```

`preflight` checks suite shape, unknown model names, expected rows, estimated context usage, required provider keys, and selected Ollama availability before a run starts. The New Run page shows the same gate and blocks launches with errors.

Context checks are conservative estimates based on prompt word count plus the model's configured `max_tokens`. Models with `context_window_tokens` configured will error if a task cannot fit and warn near 80% of the window. Models without a configured window are listed as unknown instead of guessed.

OpenRouter real runs read token counts and USD cost from the final streamed usage payload. The provider does not send the deprecated usage include flags documented in older examples.

Refresh the OpenRouter model catalog when you want current slugs, pricing, and context limits for lineup edits:

```bash
uv run python -m harness.cli openrouter-catalog
uv run python -m harness.cli openrouter-sync-models
uv run python -m harness.cli openrouter-sync-models --write
```

The first command writes `runs/model_catalog/openrouter_models.json` and `.csv`. `openrouter-sync-models` is dry-run by default and shows proposed `harness/models.yaml` pricing/context updates from the cached catalog; pass `--write` only when you want to apply them. Normal preflight stays offline and only uses `harness/models.yaml`, so the server remains lean and predictable.

Use `--max-cost` or suite-level `max_cost_usd` to block a run if known-price models exceed your cap. The estimate is conservative for models with configured pricing and warns when pricing is unknown.

```bash
uv run python -m harness.cli preflight --suite suites/smoke.yaml --max-cost 1.00
uv run python -m harness.cli run --suite suites/smoke.yaml --max-cost 1.00
```

Anthropic native effort sweeps can compare the same model at several effort settings without
editing `harness/models.yaml`. Each swept setting is stored as a separate model row such as
`claude-sonnet-5-native-effort-low`, so reports, transcripts, and run comparisons work normally.
The sweep applies only to Anthropic native models; OpenRouter/Ollama models in the same run are
left unchanged and preflight warns about them.

```bash
uv run python -m harness.cli preflight --suite suites/smoke.yaml --mock \
  --model claude-sonnet-5-native \
  --effort low \
  --effort high
uv run python -m harness.cli run --suite suites/smoke.yaml --mock \
  --model claude-sonnet-5-native \
  --effort low \
  --effort high
```

Prompt-cache sweeps are opt-in with `--prompt-cache` or `prompt_cache: true` on a task. For
Anthropic native calls, the harness marks the prompt text block with ephemeral cache control and
records cache usage in the raw completion JSON. OpenRouter, Ollama, and mock runs ignore the
provider-specific cache request; preflight warns when selected real models cannot use it. Cost
preflight remains conservative and does not subtract cache-read discounts.

```bash
uv run python -m harness.cli preflight --suite suites/smoke.yaml --mock \
  --model claude-sonnet-5-native \
  --effort low \
  --effort high \
  --prompt-cache
uv run python -m harness.cli run --suite suites/smoke.yaml --mock \
  --model claude-sonnet-5-native \
  --effort low \
  --effort high \
  --prompt-cache
```

Local Ollama models are optional. Check service/model visibility:

```bash
uv run python -m harness.cli ollama-status
```

The default Ollama URL is `http://127.0.0.1:11434`; override with `OLLAMA_BASE_URL`. `harness/models.yaml` includes a disabled `llama3.1-8b-ollama` template. Explicit `--model` selection can use disabled/template entries:

```bash
ollama serve
uv run python -m harness.cli run --suite suites/smoke.yaml --model llama3.1-8b-ollama
```

Suite YAML can tune transient provider retries:

```yaml
timeout_s: 60
max_retries: 1
retry_backoff_s: 0.5
```

Use `scorer: judge` for rubric-scored tasks. The judge defaults to `claude-opus-4-8-native`;
override it per suite with `judge_model`. Mock runs use a mock judge, so this path stays
zero-spend during pipeline checks.

```yaml
judge_model: claude-opus-4-8-native
tasks:
  - id: explanation_quality
    track: instruction
    prompt: Explain why prompt caching changes eval economics.
    scorer: judge
    rubric: Score clarity, correctness, and concrete tradeoffs.
```

For showcase tasks, run pairwise judging after the model run. The harness anonymizes outputs as
Answer A/B and asks each judge twice per pair with positions swapped. Results are written to
`runs/<run_id>/pairwise.json` and `runs/<run_id>/pairwise.csv`; `report.html` includes them when
present. The pairwise leaderboard includes win/loss/tie counts plus a deterministic ELO rating
starting at 1000, which is useful when the same showcase task has several model outputs.

```bash
uv run python -m harness.cli pairwise --run <run_id> --suite suites/smoke.yaml
uv run python -m harness.cli pairwise --run <run_id> --suite suites/smoke.yaml \
  --judge-model claude-opus-4-8-native \
  --judge-model claude-sonnet-5-native
uv run python -m harness.cli report --run <run_id>
```

The app can browse runs, compare models, inspect transcripts, embed showcase artifacts, launch mock or real runs through `harness/jobs.py`, generate/download reports and bundles, and merge a filled `review.csv` back into `human_labels.json`. Then copy `runs/<run_id>/` to a workstation for editing or screenshot capture. The report links directly to each generated showcase HTML file, so server-side screenshots are optional.

Compare/report metrics include average score, pass rate, cost, cost per correct answer, TTFT, output speed, score variance, capability by track, and pairwise ELO when showcase judging has been run. Score variance is most useful when a suite uses repeats or mixes several tracks.

The app includes a Failure Gallery page. It surfaces failed or low-score rows with transcript previews and artifact links, so capability cliffs are easy to collect for a video.

Generate a Markdown video brief without spending tokens:

```bash
uv run python -m harness.cli brief --run <run_id>
```

The brief summarizes headline metrics, model leaderboard, track results, failure examples, showcase artifacts, pairwise results, and suggested video beats.

Check a run for completeness before moving it to another machine:

```bash
uv run python -m harness.cli run-check --run <run_id>
uv run python -m harness.cli run-check --run <run_id> --repair
```

This validates row count against `run.json`, raw completion files, showcase artifacts, and generated exports. Missing reports/briefs/transcripts are warnings; missing rows or raw files are errors. `--repair` regenerates derived CSV/JSON/report/brief/transcript files, then checks again.

Use run-to-run comparison when covering model updates or suite changes:

```bash
uv run python -m harness.cli compare-runs --base <old_run_id> --candidate <new_run_id>
uv run python -m harness.cli compare-runs --base <old_run_id> --candidate <new_run_id> --brief
```

This writes JSON/CSV under `runs/<candidate>/comparisons/`. `--brief` also writes a Markdown
delta brief with headline movement, biggest improvements/regressions, coverage changes, and
suggested video beats. The Runs page provides the same comparison interactively and can export
the Markdown brief.

Artificial Analysis reference data is optional and cached per run:

```bash
uv run python -m harness.cli reference --run <run_id>
```

This writes `runs/<run_id>/reference/artificial_analysis.json` and `.csv`. Reports and the Compare page display the cached snapshot when present; they do not call the API during normal browsing.

Useful SSH copy patterns:

```bash
uv run python -m harness.cli list-runs
uv run python -m harness.cli review-export --run <run_id>
uv run python -m harness.cli review-export --run <run_id> --html
uv run python -m harness.cli transcripts-export --run <run_id>
uv run python -m harness.cli transcripts-export --run <run_id> --html
uv run python -m harness.cli failures-export --run <run_id>
uv run python -m harness.cli failures-export --run <run_id> --html
uv run python -m harness.cli bundle --run <run_id>
scp server:/root/llm-eval-harness/runs/<run_id>.zip .
rsync -a server:/root/llm-eval-harness/runs/<run_id>/ ./<run_id>/
```

For workstation-side screenshot and recording rendering:

```bash
uv sync --extra render
uv run playwright install chromium
uv run python -m harness.cli showcase --run <run_id>
uv run python -m harness.cli showcase --run <run_id> --video --seconds 5 --width 1280 --height 720
uv run python -m harness.cli report --run <run_id>
```

Screenshots are written to `runs/<run_id>/screenshots/`; optional recordings are written to
`runs/<run_id>/recordings/` as `.webm` files. Static reports and the Showcase page link or embed
those files when they exist.

For optional Hugging Face benchmark imports, install the `datasets` extra and write a suite from
explicit question/answer fields. This keeps benchmark pulls out of the lean server path unless
you ask for them.

```bash
uv sync --extra datasets
uv run python -m harness.cli suite-import-hf \
  --dataset <org/dataset> \
  --config <config-name> \
  --split test \
  --name hf-video-suite \
  --output suites/hf-video-suite.yaml \
  --question-field question \
  --answer-field answer \
  --id-field id \
  --model claude-sonnet-5-native \
  --model gpt-4o-openrouter \
  --scorer exact \
  --limit 20
uv run python -m harness.cli preflight --suite suites/hf-video-suite.yaml --mock
```

Optional extras:

```bash
uv sync --extra render    # Playwright screenshot rendering
uv sync --extra datasets  # Hugging Face benchmark imports
uv sync --extra report    # Plotly for richer static exports later
```

## Durable Tailnet Access

For persistent access from Tailscale/Headscale devices, run Streamlit as a systemd service on localhost and expose it through the same Caddy tailnet-only vhost pattern used by `workspace.ts.internal` and `syncthing.ts.internal`.

```bash
chmod +x scripts/run_streamlit.sh
cp deploy/llm-eval-harness.service /etc/systemd/system/llm-eval-harness.service
systemctl daemon-reload
systemctl enable --now llm-eval-harness
systemctl status llm-eval-harness
```

Then add this Caddy block to `/etc/caddy/Caddyfile`:

```caddy
llm-eval.ts.internal {
	bind 100.64.0.1
	tls internal
	reverse_proxy 127.0.0.1:8501
}
```

Reload Caddy:

```bash
caddy validate --config /etc/caddy/Caddyfile
systemctl reload caddy
```

Add the matching Headscale DNS record under `dns.extra_records` in `/etc/headscale/config.yaml` if it is not already present:

```yaml
- { name: "llm-eval.ts.internal", type: "A", value: "100.64.0.1" }
```

Then restart Headscale:

```bash
systemctl restart headscale
```

Then open `https://llm-eval.ts.internal` from any device in your tailnet. This avoids SSH tunnels, avoids Tailscale Serve/Funnel, and keeps Streamlit bound to `127.0.0.1` on the server.

## Real Runs

Copy `.env.example` to `.env` or rely on `/root/agentic-workspace/.env`. Then edit `harness/models.yaml` and `suites/*.yaml`.

```bash
uv run python -m harness.cli run --suite suites/smoke.yaml
```

The runner caches rows by `(suite, task, model, repeat)`. Use `--force` to re-call models.
