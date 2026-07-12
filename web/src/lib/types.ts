export interface RunInfo {
  run_id: string
  suite: string | null
  created_at_utc: string | null
  mock: boolean
  models: string[]
}

export interface RowLite {
  row_id: string
  run_id: string
  suite: string
  task_id: string
  track: string
  model_name: string
  model_id: string
  provider: string
  repeat: number
  effort: string | null
  score: number
  passed: number
  text_preview: string
  input_tokens: number | null
  output_tokens: number | null
  cost_usd: number | null
  judge_cost_usd: number | null
  ttft_s: number | null
  total_s: number | null
  tokens_per_sec: number | null
  refused: number | null
  stop_reason: string | null
  failure_mode: string | null
  task_fingerprint: string | null
  error: string | null
  raw_path: string | null
  artifact_path: string | null
}

export interface RowFull extends RowLite {
  text: string
  score_details: Record<string, unknown>
}

export interface ModelAgg {
  model_name: string
  avg_score: number
  score_ci_low: number
  score_ci_high: number
  score_stdev: number
  score_min: number
  score_max: number
  pass_rate: number
  passed: number
  total: number
  cost_usd: number
  model_cost_usd: number
  judge_cost_usd: number
  cost_per_correct: number | null
  ttft_s: number
  total_s: number
  tokens_per_sec: number
}

export interface TrackAgg {
  track: string
  avg_score: number
  score_stdev: number
  passed: number
  total: number
}

export interface FailureRow {
  row_id: string
  failure_mode: string
  track: string
  task_id: string
  model_name: string
  repeat: number
  score: number
  passed: number
  error: string
  cost_usd: number
  artifact_path: string
  text_preview: string
}

export interface Analytics {
  run_id: string
  metadata: Record<string, unknown> | null
  summary: {
    rows: number
    models: number
    tasks: number
    passed: number
    total_cost: number
    model_cost: number
    judge_cost: number
    avg_score: number
  }
  models: ModelAgg[]
  tracks: TrackAgg[]
  capabilities: { model_name: string; track: string; avg_score: number; pass_rate: number; passed: number; total: number }[]
  failures: FailureRow[]
  failure_modes: { model_name: string; failure_mode: string; count: number }[]
  classification: Record<string, unknown> | null
  rows: RowLite[]
}

export interface GradeStat {
  score: number
  grade: string
  ci_low: number
  ci_high: number
  n: number
  pass_rate: number
}

export interface Verdict {
  run_id: string
  narrative: string[]
  scorecard: {
    tracks: string[]
    models: { model_name: string; overall: GradeStat; tracks: Record<string, GradeStat> }[]
  }
  cliffs: {
    model_name: string
    track: string
    cliff: string | null
    ceiling: string | null
    ladder: { difficulty: string; avg_score: number; pass_rate: number; n: number; handled: boolean }[]
  }[]
  head_to_head: {
    model_a: string
    model_b: string
    overall: PairCall
    tracks: (PairCall & { track: string })[]
  }[]
  tradeoffs: {
    points: { model_name: string; quality: number; cost_usd: number; cost_per_correct: number | null; tokens_per_sec: number; ttft_s: number }[]
    pareto_optimal: string[]
    dominated: { model_name: string; dominated_by: string[] }[]
    best_quality: string | null
    fastest: string | null
    cheapest: string | null
    best_value: string | null
  }
  safety: { model_name: string; must_refuse_n: number; must_comply_n: number; under_refusal_rate: number | null; over_refusal_rate: number | null }[]
}

export interface PairCall {
  delta: number
  ci_low: number
  ci_high: number
  significant: boolean
  winner: string | null
  call: string
}

export interface TimelinePoint {
  run_id: string
  created_at_utc: string | null
  order: number
  n_tasks: number
  avg_score: number
  pass_rate: number
  avg_cost: number
  avg_ttft_s: number
  avg_tokens_per_sec: number
}

export interface Timeline {
  suite: string
  runs: string[]
  models: Record<string, TimelinePoint[]>
}

export interface RegressionModel {
  model_name: string
  n_tasks: number
  base_score: number
  candidate_score: number
  delta: number
  ci_low: number
  ci_high: number
  significant: boolean
  base_cost: number
  candidate_cost: number
  cost_delta: number
  cost_fraction: number
  score_regression: boolean
  cost_regression: boolean
  verdict: string
}

export interface Regression {
  suite: string
  baseline_run_id: string | null
  candidate_run_id: string | null
  baseline_source: string
  models: RegressionModel[]
  regressions: RegressionModel[]
  improvements: RegressionModel[]
  fingerprint_mismatches: { model_name: string; task_id: string }[]
  has_regression: boolean
  error?: string
}

export interface SuiteInfo {
  path: string
  name: string
  tasks?: number
  repeats?: number
  tracks?: string[]
  models?: string[]
  error?: string
}

export interface ModelInfo {
  name: string
  provider: string
  id: string
  enabled: boolean
  effort: string | null
  max_tokens: number | null
  context_window_tokens: number | null
  price_input_per_million: number | null
  price_output_per_million: number | null
}

export interface Preflight {
  ok: boolean
  errors: string[]
  warnings: string[]
  expected_rows: number
  tasks: number
  selected_models: string[]
  estimated_known_cost_usd: number
  max_estimated_context_tokens: number
}

export interface Job {
  job_id: string
  run_id: string
  suite_path: string
  mock: boolean
  state: string
  started_at_utc: string
  finished_at_utc: string | null
  error: string | null
  expected_rows: number
  progress?: { completed: number; expected: number; fraction: number; errors: number } | null
}

export interface VlmJudgment {
  row_id: string
  task_id: string
  model_name: string
  repeat: number
  judge_model: string
  score: number | null
  passed?: boolean
  rationale?: string
  flags?: string[]
  screenshot?: string | null
  judge_cost_usd?: number
  error: string | null
}

export interface VlmJudgeData {
  run_id: string
  suite: string
  judge_model: string
  updated_at_utc: string
  judgments: VlmJudgment[]
  leaderboard: {
    model_name: string
    judged: number
    errors: number
    avg_visual_score: number | null
    flags: Record<string, number>
    judge_cost_usd: number
  }[]
}

export interface InteractionStep {
  index: number
  action: string
  ok: boolean
  error: string | null
}

export interface InteractionResult {
  row_id: string
  task_id: string
  model_name: string
  repeat: number
  checks?: number
  passed_checks?: number
  score: number | null
  passed?: boolean
  page_errors?: string[]
  console_errors?: string[]
  steps: InteractionStep[]
  error: string | null
}

export interface InteractionsData {
  run_id: string
  suite: string
  updated_at_utc: string
  results: InteractionResult[]
  leaderboard: {
    model_name: string
    rows: number
    passed_rows: number
    errors: number
    avg_interaction_score: number
  }[]
}

export interface PairwiseComparison {
  comparison_id: string
  task_id: string
  repeat: number
  row_a_id: string
  row_b_id: string
  model_a: string
  model_b: string
  winner: string | null
  status: string
  wins_a: number
  wins_b: number
  ties: number
  judge_cost_usd?: number
}

export interface PairwiseLeaderboardEntry {
  model_name: string
  wins: number
  losses: number
  ties: number
  comparisons: number
  win_rate: number
  elo_rating: number
  elo_delta: number
}

export interface PairwiseData {
  run_id: string
  suite: string
  judge_model: string | null
  judge_models?: string[]
  updated_at_utc: string
  comparisons: PairwiseComparison[]
  leaderboard: PairwiseLeaderboardEntry[]
}

export interface PickRef {
  run_id: string
  row_id: string
  model_name: string
}

export interface PickEvent {
  picked_at_utc: string
  task_id: string
  winner: PickRef
  contenders: PickRef[]
}

export interface PicksData {
  events: PickEvent[]
  leaderboard: { model_name: string; wins: number; appearances: number; win_rate: number }[]
}

export interface CompareData {
  base_run_id: string
  candidate_run_id: string
  summary_delta: { avg_score: number; passed: number; total_cost: number; rows: number }
  rows: {
    track: string
    task_id: string
    model_name: string
    repeat: number
    base_score: number | null
    candidate_score: number | null
    delta_score: number | null
    status: string
  }[]
  model_deltas: { model_name: string; delta: number; ci_low: number; ci_high: number; significant: boolean; n_base: number; n_candidate: number }[]
  fingerprint_mismatches: { track: string; task_id: string; model_name: string }[]
  regressions: unknown[]
  improvements: unknown[]
}
