# AGENTS.md — LLM Eval Harness

Build spec for Codex. This file is self-contained: build from it directly. Claude authored
it; it embeds current, verified API shapes so you do **not** rely on possibly-stale training
priors (especially for the Anthropic SDK — see the ⚠️ section).

---

## 1. What this is

A lean Python harness that compares frontier + open-source LLMs and produces **credible
metrics** and **visually compelling artifacts** for a YouTube channel that covers model
updates: *what changed, what a model can and can't do, competitors, cost/benefit, speed*.

Primary user: a solo builder/creator. Optimize for **fast time-to-first-comparison** and
**visual output**, not academic-scale rigor. **Do not over-engineer** — ship v1, then iterate
per video. Prefer boring, readable code over abstraction.

Deliberately custom (not built on Inspect AI / promptfoo / Arize): OpenRouter already unifies
providers and returns cost+latency, so a thin harness gets ~80% of a framework's value with
none of the lock-in, and the parts that matter for content (the rendered "build-with-each-model"
gallery + a custom dashboard) are custom regardless.

## 2. Stack & setup

- Python 3.13, managed with **`uv`** (installed). `uv init`, `uv add <pkg>`, `uv run <cmd>`.
- Core deps (see `pyproject.toml`): `anthropic`, `openai` (used against OpenRouter), `httpx`,
  `pydantic`, `pyyaml`, `typer`, `jinja2`, `jsonschema`, `python-dotenv`, and **`streamlit`**
  (the interactive app; bundles pandas/altair). **In-app charts use Streamlit-native**
  (`st.scatter_chart`/`st.bar_chart`/`st.altair_chart`) — no extra chart lib in core. Optional
  extras: `render = [playwright]` (showcase screenshots), `datasets = [datasets]` (HF benchmark
  items), `report = [plotly]` (charts for the static HTML export only). Dev: `pytest`. After the
  render extra: `uv run playwright install chromium`.
- **Interaction: an interactive local Streamlit app is the primary interface (built in v1).**
  The **core (`harness/`) is UI-agnostic** — providers/runner/scoring/store/report are a plain
  library; the CLI, the Streamlit app (`app/`), and the static-HTML export are all thin clients.
  This keeps the door open to a FastAPI/Next.js frontend later without touching the engine.
- Secrets: read from env. Keys already exist in `/root/agentic-workspace/.env`
  (`ANTHROPIC_API_KEY`, `OPENROUTER_API_KEY`, `ARTIFICIAL_ANALYSIS_API_KEY`). Load via a
  `.env` (see `.env.example`); never hardcode keys.
- Optional local models: **Ollama** is installed (start with `ollama serve`; 149 GB free).

## 3. Phase 0 — verify before you build (do this first)

Two request details drift; confirm against live docs and pin what you find in `README.md`:
1. **OpenRouter** current model slugs (`GET https://openrouter.ai/api/v1/models`) and the exact
   flag to include **USD cost** in streamed usage (docs:
   https://openrouter.ai/docs/use-cases/usage-accounting — expected `extra_body={"usage":
   {"include": true}}` plus `stream_options={"include_usage": true}`).
2. **Artificial Analysis** endpoint paths under `https://artificialanalysis.ai/api/v2`
   (docs: https://artificialanalysis.ai/docs). Auth header `x-api-key`. 1000 req/day.

Everything in §5 (Anthropic) is already verified — use it as written.

## 4. Directory layout to create

```
llm-eval-harness/
  pyproject.toml  .env.example  README.md  AGENTS.md
  harness/
    config.py            # pydantic: ModelSpec, TaskSpec, SuiteConfig; loads YAML
    models.yaml          # the model lineup (provider, id, pricing, effort)
    providers/
      base.py            # Provider ABC + Completion dataclass
      openrouter.py      # OpenAI-compatible; GPT/Gemini/OSS; returns USD cost
      anthropic_native.py# Claude fidelity: adaptive thinking, effort, caching, TTFT
      ollama.py          # optional local OSS
      mock.py            # canned completions for zero-cost pipeline tests
    runner.py            # async orchestration: tasks × models × N repeats
    scoring/
      programmatic.py    # exact / normalized-numeric / regex / JSON-schema / constraints
      code_exec.py       # sandboxed unit-test runner (coding track)
      judge.py           # LLM-as-judge: rubric + pairwise, position-swap bias mitigation
    tasks/
      coding.py reasoning.py instruction.py longcontext.py showcase.py
    store.py             # SQLite + raw JSON per run under runs/<ts>/
    jobs.py              # launch a run in a background thread/subprocess; write progress to store
    showcase/render.py   # Playwright: load single-file artifact -> screenshot/thumbnail
    report/
      analytics.py       # UI-agnostic: read store -> chart data + comparison rows (no rendering)
      static_html.py     # Jinja2 (+ plotly `report` extra) -> self-contained static report
      reference.py       # Artificial Analysis pull (third-party baseline panel)
    cli.py               # typer: run / score / report / showcase (thin client over core)
  app/                   # Streamlit interactive app (PRIMARY interface) — thin client, no logic
    Home.py              # entry: `streamlit run app/Home.py`; run picker + summary
    pages/
      1_Compare.py       # side-by-side model comparison + charts (quality/cost/speed)
      2_Transcripts.py   # expand per-task transcripts; filter by track/model/score
      3_Showcase.py      # embed live showcase artifacts (st.components.v1.html / iframe)
      4_New_Run.py       # form: pick suite + models -> jobs.launch(); live progress polled from store
  suites/                # suite YAMLs (smoke.yaml first)
  runs/                  # outputs (gitignored)
  tests/
```

## 5. ⚠️ Anthropic native SDK — CURRENT shapes (your prior is stale; copy this)

Do **not** write `budget_tokens`, `temperature`, or date-suffixed model IDs for these models —
all return HTTP 400.

- **Model IDs:** `claude-opus-4-8`, `claude-sonnet-5` (no date suffix). 1M context, 128K max out.
- **Pricing /1M tokens** (for cost math — native API does *not* return USD):
  `claude-opus-4-8` = **$5 in / $25 out**; `claude-sonnet-5` = **$3 in / $15 out**
  (intro **$2 / $10** through 2026-08-31).
- **Thinking:** `thinking={"type": "adaptive"}` (NOT `budget_tokens`).
- **Effort:** `output_config={"effort": "low"|"medium"|"high"|"xhigh"|"max"}` (nested).
- **No** `temperature` / `top_p` / `top_k`.
- **Usage fields:** `usage.input_tokens`, `usage.output_tokens`,
  `usage.cache_creation_input_tokens`, `usage.cache_read_input_tokens`.
- **Prompt caching:** put `cache_control={"type": "ephemeral"}` on the last stable block;
  confirm hits via `usage.cache_read_input_tokens`.

**Streaming to measure TTFT / TTFA (use this pattern in `anthropic_native.py`):**
```python
import time, anthropic
client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY

t0 = time.perf_counter()
ttft = ttfa = None
parts = []
with client.messages.stream(
    model="claude-opus-4-8",
    max_tokens=8000,
    thinking={"type": "adaptive"},
    output_config={"effort": "high"},
    messages=[{"role": "user", "content": prompt}],
) as stream:
    for event in stream:
        if event.type == "content_block_delta":
            if ttft is None:                       # first token of any kind
                ttft = time.perf_counter() - t0
            if event.delta.type == "text_delta":
                if ttfa is None:                   # first *answer* token (post-thinking)
                    ttfa = time.perf_counter() - t0
                parts.append(event.delta.text)
    final = stream.get_final_message()
total = time.perf_counter() - t0
u = final.usage
cost = (u.input_tokens/1e6)*price_in + (u.output_tokens/1e6)*price_out  # from models.yaml
```

## 6. OpenRouter provider (`openrouter.py`) — one client for GPT / Gemini / OSS

Use the `openai` SDK pointed at OpenRouter. Returns tokens **and USD cost** in usage.
```python
from openai import OpenAI
client = OpenAI(base_url="https://openrouter.ai/api/v1",
                api_key=os.environ["OPENROUTER_API_KEY"])
t0 = time.perf_counter(); ttft = None; parts = []; usage = None
stream = client.chat.completions.create(
    model="openai/gpt-...",                 # resolve real slugs from /api/v1/models (Phase 0)
    messages=[{"role": "user", "content": prompt}],
    stream=True,
    stream_options={"include_usage": True},
    extra_body={"usage": {"include": True}},  # OpenRouter: include USD cost — VERIFY in Phase 0
)
for chunk in stream:
    if chunk.choices and chunk.choices[0].delta.content:
        if ttft is None: ttft = time.perf_counter() - t0
        parts.append(chunk.choices[0].delta.content)
    if getattr(chunk, "usage", None):
        usage = chunk.usage                   # includes .cost when requested
total = time.perf_counter() - t0
```
Route Claude through OpenRouter too for apples-to-apples runs, but prefer
`anthropic_native.py` for the Claude columns in a comparison (better TTFT + caching fidelity).

## 7. Data model & metrics

`Completion` (providers return this): `text, input_tokens, output_tokens, reasoning_tokens,
cached_tokens, cost_usd, ttft_s, ttfa_s, total_s, tokens_per_sec, refused, error, raw`.

Per **(task × model × repeat)** row persisted in SQLite + JSON: the above + `score`,
`effort`, `track`, `run_id`. Run each task **N times** (config) to compute pass-rate,
variance, and temp-0 determinism where the provider allows it. Reporting derives:
quality-vs-cost scatter, **cost-per-correct answer**, TTFT/throughput bars, capability radar,
reliability/variance, plus the rendered showcase gallery.

## 8. Tracks

1. **Coding** — prompt + hidden unit tests; `code_exec.py` runs the model's code in a
   sandbox (Docker preferred; a resource-limited subprocess is acceptable for v1) and scores
   by tests passed. Deterministic and great on video.
2. **Reasoning & math** — question + gold answer (pull GPQA/AIME-style from HF `datasets`);
   score by normalized exact match, fall back to judge.
3. **Instruction & structured output** — format/JSON-schema adherence + constraint checks;
   score with `programmatic.py` (schema-validate, never regex-parse JSON).
4. **Long-context & retrieval** — needle-in-haystack + long-doc QA; score by match.
5. **Showcase Build** — one ambitious spec (e.g. "a single self-contained HTML/JS
   [game/visualization/mini-app]"); each model emits one file; `showcase/render.py` loads it
   headless and screenshots it; score = LLM-judge rubric + a slot for the human's pick. This
   is the visual centerpiece — keep artifacts single-file so they render trivially.

Also seed a small **"capability cliff / failure gallery"** (v2): curated prompts that expose
limits — directly serves the "what it's NOT capable of" content angle.

## 9. Scoring

- `programmatic.py`: exact / normalized-numeric / regex / JSON-schema / constraint checks.
- `code_exec.py`: sandboxed test execution; capture stdout/stderr + pass/fail.
- `judge.py`: strong judge model (configurable; default a model *not* in the lineup, e.g.
  `claude-opus-4-8`) scores via rubric and pairwise; mitigate bias by **anonymizing model
  identity** and **swapping A/B positions** (optionally 2 judges). Parse judge output as JSON.
- Human spot-check: export a CSV/HTML review sheet; merge labels back by row id.

## 10. Conventions

- `async`/`await` + `asyncio.gather` with a concurrency cap; retries with backoff; per-call
  timeout. Providers implement one coroutine `generate(task, model_spec) -> Completion`.
- YAML-driven: a new video = edit `models.yaml` / a suite YAML, not code.
- **Cache aggressively**: never re-call a model for a (task, model, repeat) already stored —
  content iteration must not re-pay. `--force` to override.
- Typed config via pydantic. `pytest` for scorers. Keep functions small and obvious.
- **UI-agnostic core:** all logic lives in `harness/`; `cli.py` and `app/` are thin clients that
  only call it. No provider/scoring/store code inside `app/`.
- **Streamlit long-run pattern:** Streamlit reruns the script top-to-bottom on every interaction,
  so **never run an eval inline**. The "New run" page calls `harness/jobs.py`, which starts the
  run in a **background thread or `subprocess`** (e.g. `python -m harness.cli run …`) that writes
  progress/rows to the SQLite store; the page **polls the store** (with a light auto-refresh) to
  show progress. Wrap store reads in `st.cache_data` (clear on new data) so browsing is snappy.

## 11. Build order

**v1 (ship a first comparison):** config + `models.yaml`; `providers/base|mock|openrouter|
anthropic_native`; `runner`; coding + reasoning tracks + **showcase**; `programmatic` + `judge`
+ `code_exec`; `store`; `jobs` (background run launcher); `showcase/render`; `report`
(`analytics` + `static_html` + CSV/JSON); `cli`; **`app/` Streamlit interface**
(Home + Compare + Transcripts + Showcase + New_Run). Build the core first, then the CLI, then
the app on top — the app must only call the core.
**v2:** instruction + long-context tracks; reliability/variance; Artificial Analysis reference
panel; radar + cost-per-correct; Ollama; failure gallery.
**v3:** pairwise ELO (2-judge); more HF datasets; screen recordings; dashboard theming;
prompt-cache & effort cost sweeps.

## 12. Verification (must pass before calling v1 done)

- `uv run pytest` — scorer unit tests (programmatic, schema, judge-parsing) with fixtures.
- Zero-spend end-to-end: `uv run python -m harness.cli run --suite suites/smoke.yaml --mock`
  → `... report --run <id>` → open `runs/<id>/report.html`; charts + gallery must render.
- App smoke (zero spend): `uv run streamlit run app/Home.py` → browse the mock run, compare
  models side-by-side, expand a transcript, view the embedded showcase artifact, and launch a
  mock run from the New Run page with live progress. No eval logic may execute in the Streamlit
  script itself (it must go through `jobs.py`).
- One real low-cost smoke: 1 task/track × {`claude-opus-4-8`, `claude-sonnet-5`, one OpenRouter
  GPT or Gemini, one OSS} → cost/TTFT/score populate; side-by-side gallery renders.
- Guard greps (must be empty): `budget_tokens`, `temperature=` in `anthropic_native.py`,
  date-suffixed `claude-*-20` IDs.

## 13. Do NOT

- Do **not** use `budget_tokens`, `temperature/top_p/top_k`, or date-suffixed IDs for
  `claude-opus-4-8` / `claude-sonnet-5` (400 errors). See §5.
- Do **not** hardcode OpenRouter slugs from memory — resolve them live (§3).
- Do **not** regex-parse model JSON/tool output — use `json.loads` / schema validation.
- Do **not** build a framework. No plugin systems, no premature abstraction. Smallest thing
  that produces the app, the report, and the gallery.
- Do **not** run evals inline in the Streamlit script (rerun loop) or put provider/scoring/store
  logic in `app/` — go through `harness/jobs.py` and keep the core UI-agnostic.
- Do **not** truncate inputs silently (long-context track especially) — surface the limit.
