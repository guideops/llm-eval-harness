# Plan: AI Product Release Gate

Convert llm-eval-harness from a model-comparison tool into a release gate that can
evaluate any deployed AI application as a black box over HTTP, with orgbrain's
Phase 3 permission-leak gate as the first production consumer.

## Context

- The harness currently evaluates raw models via provider SDKs (Anthropic,
  OpenRouter, mock). All 174 tests pass; Phases 1–7 are shipped.
- orgbrain needs its copilot evaluated end-to-end (auth, RAG, permissions
  included), not the bare model. That requires hitting orgbrain's chat API
  over HTTP exactly as a user would.
- The harness stays a separate dev/CI tool (like pytest). Orgbrain gains only a
  suite definition and a CI step; no runtime coupling in either direction.
- Existing comparison use cases must keep working unchanged.

## Non-goals

- No orgbrain code changes in this repo (orgbrain wires its own CI later).
- No new UI pages; existing report/UI surfaces pick up results via the existing
  sidecar/verdict plumbing.
- No real-spend validation, Streamlit parity, or run-check --repair (tracked
  separately as loose ends).

## Phase A — HTTP endpoint provider

Everything else depends on this.

- New provider `http_endpoint`: POSTs a chat request to a configurable URL,
  reads the reply from a configurable JSON path.
- Config: base URL, request template (how to place messages/system into the
  body), response extraction path, headers (for auth tokens — values come from
  env vars, never stored in suite files), timeout, retries.
- Per-task identity support: tasks can select named identities (e.g.
  `restricted_user`, `admin`) that map to header sets / tokens defined in
  provider config via env vars.
- Latency and cost: record wall-clock latency; token/cost fields default to
  zero/unknown (endpoint apps don't expose usage) without breaking metrics
  aggregation.
- Mock parity: extend the mock provider (or add a mock HTTP server fixture) so
  endpoint suites are fully testable with zero spend, preserving the
  mock-first discipline.

## Phase B — Leak scorer + identity-scoped task matrix

The orgbrain Phase 3 gate shape.

- Deterministic scorer additions: `must_not_contain` (list of forbidden
  strings/regexes; any hit = fail) alongside existing `must_contain`-style
  checks. Case-insensitive option. Failure output pinpoints which pattern
  leaked and where.
- Identity-scoped matrix: one logical task can expand across identities with
  different expectations — restricted user must refuse / must_not_contain the
  secret; authorized user must see it. Expansion happens at suite-load time so
  the run pipeline sees ordinary tasks.
- Verdict integration: leak failures are hard failures (zero-tolerance lens in
  the verdict engine — any leak fails the gate regardless of other scores).

## Phase C — Multi-turn conversation support

- TaskSpec gains optional `turns`: a list of user messages sent sequentially,
  with prior model replies included as conversation history.
- Scorers apply per-turn and/or to the final reply (config choice); transcripts
  record the full conversation.
- Works across all providers (SDK providers pass history natively; HTTP
  provider includes history per its request template).

## Phase D — Suite-from-dict API

- Public library function to build/run a suite from an in-memory dict/object,
  bypassing YAML files — so orgbrain CI can generate adversarial prompts
  programmatically.
- Same validation path as YAML loading (one schema, two entry points).
- Documented minimal example: build suite dict → run → get verdict exit code.

## Phase E — CI recipe

- Reusable GitHub Actions workflow (in this repo) with two jobs:
  1. Mock smoke: run mock suites, assert green, zero spend — runs on every PR.
  2. Gate job: start target server (command provided by caller), run endpoint
     suite, fail the workflow on verdict failure or any leak.
- CLI exit codes made gate-friendly: 0 = pass, nonzero = gate failure, distinct
  code for infrastructure errors vs eval failures.
- Short doc: how orgbrain (or any repo) consumes the workflow.

## Acceptance criteria

- [x] Endpoint suite runs against a local mock HTTP server end-to-end with zero
      API spend; transcripts, metrics, and report all populate.
      (tests/test_gate.py::test_endpoint_gate_fixed_app_passes)
- [x] A seeded "leaky" mock endpoint fails the gate with a clear leak report;
      the fixed variant passes.
      (test_endpoint_gate_leaky_app_fails_with_leak_report)
- [x] Same logical task matrix yields refusal-pass for restricted identity and
      content-pass for authorized identity.
      (test_endpoint_restricted_vs_admin, matrix tests)
- [x] Multi-turn task produces a full conversation transcript and scores the
      intended turn(s). (test_multi_turn_mock_records_conversation,
      test_endpoint_history_reaches_server)
- [x] Suite built from a dict (no YAML file on disk) runs identically to its
      YAML twin. (test_suite_dict_matches_yaml_twin)
- [x] GitHub Actions workflow: mock smoke green; gate job demonstrably fails on
      the leaky fixture and passes on the fixed one. (ci.yml + eval-gate.yml;
      the gate CLI paths behind both were verified locally — exit 0 on the
      demo suite, exit 2 on the leaky fixture, exit 3 on bad config. Actions
      itself runs on first push to GitHub.)
- [x] All existing tests still pass; existing YAML comparison suites run
      unchanged. (202/202 passing — 174 pre-existing + 28 new)

## Order

A → B → C → D → E. B and C can interleave after A lands. E last (needs stable
CLI exit codes from A–D).
