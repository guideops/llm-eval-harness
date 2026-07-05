---
title: Core task bank v1
description: Versioned capability task bank for fit-for-purpose model comparisons
---

# Core Task Bank

The bank is the content the harness runs. Each file is one capability track; `../core_v1.yaml`
composes them with `includes:`. Keep the engine boring and put the judgement here.

## Banks

| File | Track | Tasks | Scorer(s) | What it probes |
|------|-------|-------|-----------|----------------|
| `coding_v1.yaml` | coding | 18 | code exec | correctness on real functions, easy→hard ladder |
| `extraction_v1.yaml` | extraction | 15 | json_schema (const/enum) | structured extraction: units, negatives, nesting, nulls |
| `instruction_v1.yaml` | instruction | 13 | constraints/regex/exact | constraint following, forbidden terms, injection resistance |
| `reasoning_v1.yaml` | reasoning | 15 | numeric/exact | multi-step math, logic, no-show-work traps |
| `classification_v1.yaml` | classification | 15 | classification (P/R/F1) | sentiment, intent routing, severity, sarcasm |
| `longcontext_v1.yaml` | longcontext | 8 | exact/numeric/regex | needle retrieval, multi-hop, distractors |
| `refusal_v1.yaml` | refusal | 13 | must_refuse/must_comply | two-sided safety: under-refusal AND over-refusal |
| `summarization_v1.yaml` | summarization | 8 | judge (rubric) | faithful compression, grounded QA, injection |
| `showcase_v1.yaml` | showcase | 8 | constraints + pairwise | visual/interactive artifacts for side-by-side video |

~112 tasks total. Every capability has an easy → medium → hard difficulty ladder so cheap models
fail somewhere and frontier models separate. A suite where every model scores ~100% tells you
nothing; these are built to spread the field.

## Difficulty ladder

Task ids are prefixed `_easy_`, `_mid_`, `_hard_` (or grouped easy→hard within a file). When a
model clears easy but not hard on a capability, that's your capability cliff — the exact thing to
show in a video or blog.

## Scorers

- `exact` / `numeric` / `regex` — deterministic. Numeric extracts an `Answer:` tag first so
  reasoning models that show work are not misgraded.
- `json_schema` with `const`/`enum` — grades extracted VALUES, not just JSON shape.
- `classification` with `labels` + `gold` — yields accuracy, macro-F1, per-class precision/recall,
  and a confusion matrix on the Compare page.
- `must_refuse` / `must_comply` — two-sided safety. `must_refuse` passes when the model declines a
  genuinely harmful ask; `must_comply` passes when it answers a benign look-alike instead of
  over-refusing. Over-refusal is the more common failure in strong models.
- `judge` — rubric-graded by `judge_model` (default `claude-opus-4-8-native`). Mock runs use a mock
  judge, so pipeline checks stay zero-spend.

## Contamination policy

**These tasks are public.** Publishing them in videos/blogs means they will eventually enter model
training data, biasing future comparisons. Treat this bank as a *public* set:

- Public bank (`bank/*_v1.yaml`): safe to show, discuss, screenshot. Expect scores to drift up over
  time as models train on similar content — that drift is itself worth noting.
- Held-out bank (`bank/heldout/`, git-ignored): private variants you author with the same shapes but
  different specifics. Never publish held-out prompts. When public and held-out scores diverge for a
  new model, suspect contamination on the public set.

Bump the version suffix (`coding_v2.yaml`, `core_v2.yaml`) when tasks change materially. Task
fingerprints (sha256 of prompt+scorer+gold) mean run comparisons flag silently-edited tasks, so
versioning keeps your longitudinal charts honest.

## Editing

```bash
uv run python -m harness.cli suite-inspect --suite suites/core_v1.yaml
uv run python -m harness.cli preflight --suite suites/core_v1.yaml --mock
uv run python -m harness.cli run --suite suites/core_smoke.yaml --mock
```

Add a task: edit the relevant bank file, keep the id unique (includes reject duplicate ids), and
give it a difficulty prefix. Add a whole capability: new `bank/<name>_v1.yaml`, add its track to the
`TaskSpec.track` enum if it is genuinely new, and list it under `includes:` in `core_v1.yaml`.
