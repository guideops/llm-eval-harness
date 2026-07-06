import { useApi } from '@/lib/api'
import type { Analytics, RunInfo } from '@/lib/types'
import { useRunId } from '@/lib/useRun'
import { Badge, Card, Empty, ErrorBox, Metric, Spinner } from '@/components/ui'
import { money, num, pct, shortDate } from '@/lib/format'
import { useSearchParams } from 'react-router-dom'

export default function Runs() {
  const runId = useRunId()
  const { data: runs, loading: runsLoading } = useApi<RunInfo[]>('/api/runs')
  const { data, error, loading } = useApi<Analytics>(runId ? `/api/runs/${runId}/analytics` : null)
  const [params, setParams] = useSearchParams()

  if (runsLoading) return <Spinner />
  if (!runs || runs.length === 0) return <Empty message="No runs yet. Launch one from New Run or the CLI." />

  return (
    <div className="flex flex-col gap-4">
      {error && <ErrorBox message={error} />}
      {loading && <Spinner label="Loading run analytics…" />}
      {data && (
        <>
          <div className="flex flex-wrap gap-2">
            <Metric label="Rows" value={data.summary.rows} />
            <Metric label="Models" value={data.summary.models} />
            <Metric label="Tasks" value={data.summary.tasks} />
            <Metric label="Passed" value={`${data.summary.passed}/${data.summary.rows}`} />
            <Metric label="Avg score" value={num(data.summary.avg_score)} />
            <Metric label="Total cost" value={money(data.summary.total_cost)} />
            <Metric label="Judge cost" value={money(data.summary.judge_cost)} />
          </div>
          <Card title="Leaderboard">
            <table className="data">
              <thead>
                <tr>
                  <th>Model</th>
                  <th className="num">Avg score</th>
                  <th className="num">95% CI</th>
                  <th className="num">Pass</th>
                  <th className="num">Cost</th>
                  <th className="num">Cost/correct</th>
                  <th className="num">TTFT</th>
                  <th className="num">Tok/s</th>
                </tr>
              </thead>
              <tbody>
                {data.models.map((model) => (
                  <tr key={model.model_name}>
                    <td>{model.model_name}</td>
                    <td className="num">{num(model.avg_score)}</td>
                    <td className="num text-ink-faint">
                      [{num(model.score_ci_low, 2)}, {num(model.score_ci_high, 2)}]
                    </td>
                    <td className="num">{pct(model.pass_rate)}</td>
                    <td className="num">{money(model.cost_usd)}</td>
                    <td className="num">{money(model.cost_per_correct)}</td>
                    <td className="num">{num(model.ttft_s)}s</td>
                    <td className="num">{model.tokens_per_sec.toFixed(1)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Card>
        </>
      )}
      <Card title={`All runs (${runs.length})`}>
        <table className="data">
          <thead>
            <tr>
              <th>Run</th>
              <th>Suite</th>
              <th>Created</th>
              <th>Type</th>
              <th>Models</th>
            </tr>
          </thead>
          <tbody>
            {runs.map((run) => (
              <tr
                key={run.run_id}
                className={run.run_id === runId ? 'bg-panel-2' : 'cursor-pointer'}
                onClick={() => {
                  params.set('run', run.run_id)
                  setParams(params)
                }}
              >
                <td className="font-mono text-[12px]">{run.run_id}</td>
                <td>{run.suite ?? ''}</td>
                <td className="font-mono text-[12px] text-ink-dim">{shortDate(run.created_at_utc)}</td>
                <td>{run.mock ? <Badge tone="warn">mock</Badge> : <Badge tone="good">real</Badge>}</td>
                <td className="text-[12px] text-ink-dim">{(run.models ?? []).join(', ')}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>
    </div>
  )
}
