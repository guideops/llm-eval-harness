import { useMemo, useState } from 'react'
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { apiPost, useApi } from '@/lib/api'
import type { Regression, Timeline as TimelineData } from '@/lib/types'
import { Badge, Button, Card, Empty, ErrorBox, Select, Spinner } from '@/components/ui'
import { num, pct, signed } from '@/lib/format'

const PALETTE = ['#e8b04b', '#6ca0f0', '#4cc38a', '#e5484d', '#b58bd9', '#5bc8c8', '#e07b53', '#8a9963']
const METRICS = [
  { value: 'avg_score', label: 'avg score' },
  { value: 'pass_rate', label: 'pass rate' },
  { value: 'avg_cost', label: 'avg cost' },
  { value: 'avg_ttft_s', label: 'avg TTFT (s)' },
  { value: 'avg_tokens_per_sec', label: 'tok/s' },
]

export default function TimelinePage() {
  const [includeMock, setIncludeMock] = useState(true)
  const suitesUrl = `/api/timeline/suites?include_mock=${includeMock}`
  const { data: suites, loading: suitesLoading } = useApi<string[]>(suitesUrl)
  const [suite, setSuite] = useState<string | null>(null)
  const activeSuite = suite && suites?.includes(suite) ? suite : suites?.[0] ?? null
  const [metric, setMetric] = useState('avg_score')

  const { data: timeline, loading } = useApi<TimelineData>(
    activeSuite ? `/api/timeline/${encodeURIComponent(activeSuite)}?include_mock=${includeMock}` : null,
  )
  const { data: regression, reload: reloadRegression } = useApi<Regression>(
    activeSuite ? `/api/regression/${encodeURIComponent(activeSuite)}?include_mock=${includeMock}` : null,
  )
  const { data: baselines, reload: reloadBaselines } = useApi<Record<string, string>>('/api/baselines')
  const [pinRun, setPinRun] = useState('')

  const chartData = useMemo(() => {
    if (!timeline) return []
    return timeline.runs.map((runId, index) => {
      const point: Record<string, unknown> = { run: runId.slice(0, 17), index }
      for (const [model, series] of Object.entries(timeline.models)) {
        const match = series.find((entry) => entry.run_id === runId)
        if (match) point[model] = Number((match as unknown as Record<string, number>)[metric]?.toFixed(4))
      }
      return point
    })
  }, [timeline, metric])

  if (suitesLoading) return <Spinner />
  if (!suites || suites.length === 0)
    return <Empty message="No runs indexed yet. Runs are indexed automatically on export. Toggle mock inclusion if you only have mock runs." />

  const modelNames = timeline ? Object.keys(timeline.models) : []
  const pinned = activeSuite ? baselines?.[activeSuite] : undefined

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center gap-3">
        <Select value={activeSuite ?? ''} onChange={setSuite} options={suites.map((name) => ({ value: name, label: name }))} />
        <Select value={metric} onChange={setMetric} options={METRICS} />
        <label className="flex items-center gap-1.5 text-[13px] text-ink-dim">
          <input type="checkbox" checked={includeMock} onChange={(event) => setIncludeMock(event.target.checked)} />
          include mock runs
        </label>
        {pinned && <Badge tone="info">baseline: {pinned}</Badge>}
      </div>

      {loading && <Spinner />}
      {timeline && (
        <>
          <Card title={`Trend · ${METRICS.find((entry) => entry.value === metric)?.label}`}>
            <ResponsiveContainer width="100%" height={320}>
              <LineChart data={chartData} margin={{ top: 10, right: 20, bottom: 10, left: 0 }}>
                <CartesianGrid stroke="#26282f" strokeDasharray="2 4" />
                <XAxis dataKey="run" stroke="#6b6963" tick={{ fontSize: 10 }} />
                <YAxis stroke="#6b6963" tick={{ fontSize: 11 }} />
                <Tooltip contentStyle={{ background: '#1a1c21', border: '1px solid #26282f', borderRadius: 6, fontSize: 12 }} />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                {modelNames.map((model, index) => (
                  <Line
                    key={model}
                    type="monotone"
                    dataKey={model}
                    stroke={PALETTE[index % PALETTE.length]}
                    strokeWidth={2}
                    dot={{ r: 3 }}
                    connectNulls
                  />
                ))}
              </LineChart>
            </ResponsiveContainer>
          </Card>

          <Card
            title="Baseline"
            actions={
              <div className="flex items-center gap-2">
                <Select
                  value={pinRun || timeline.runs[0] || ''}
                  onChange={setPinRun}
                  options={timeline.runs.map((runId) => ({ value: runId, label: runId }))}
                />
                <Button
                  variant="primary"
                  onClick={async () => {
                    if (!activeSuite) return
                    await apiPost('/api/baselines', { suite: activeSuite, run_id: pinRun || timeline.runs[0] })
                    reloadBaselines()
                    reloadRegression()
                  }}
                >
                  Pin as baseline
                </Button>
              </div>
            }
          >
            {regression?.error ? (
              <Empty message={regression.error} />
            ) : regression ? (
              <div className="flex flex-col gap-3">
                <div className="flex items-center gap-2 text-[13px]">
                  {regression.has_regression ? <Badge tone="bad">REGRESSION</Badge> : <Badge tone="good">ok</Badge>}
                  <span className="font-mono text-[12px] text-ink-dim">
                    {regression.baseline_run_id} ({regression.baseline_source}) → {regression.candidate_run_id}
                  </span>
                </div>
                {regression.regressions.map((model) => (
                  <ErrorBox
                    key={model.model_name}
                    message={`REGRESSION ${model.model_name}: ${num(model.base_score)} → ${num(model.candidate_score)} (Δ ${signed(model.delta)}, CI [${signed(model.ci_low)}, ${signed(model.ci_high)}])`}
                  />
                ))}
                <table className="data">
                  <thead>
                    <tr>
                      <th>Model</th>
                      <th className="num">Base</th>
                      <th className="num">Candidate</th>
                      <th className="num">Δ score</th>
                      <th>Significant</th>
                      <th className="num">Δ cost</th>
                      <th>Verdict</th>
                    </tr>
                  </thead>
                  <tbody>
                    {regression.models.map((model) => (
                      <tr key={model.model_name}>
                        <td>{model.model_name}</td>
                        <td className="num">{num(model.base_score)}</td>
                        <td className="num">{num(model.candidate_score)}</td>
                        <td className="num">{signed(model.delta)}</td>
                        <td>{model.significant ? <Badge tone="warn">yes</Badge> : <Badge tone="dim">no</Badge>}</td>
                        <td className="num">{signed(model.cost_fraction * 100, 0)}%</td>
                        <td>
                          <Badge tone={model.verdict === 'regression' ? 'bad' : model.verdict === 'improvement' ? 'good' : model.verdict.includes('cost') ? 'warn' : 'dim'}>
                            {model.verdict}
                          </Badge>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <Spinner />
            )}
          </Card>

          <Card title="Per-model history">
            <div className="flex flex-col gap-2">
              {Object.entries(timeline.models).map(([model, series]) => (
                <details key={model} className="rounded-md border border-line bg-panel-2">
                  <summary className="cursor-pointer px-3 py-2 text-[13px]">
                    <span className="font-medium">{model}</span>{' '}
                    <span className="font-mono text-[11px] text-ink-faint">latest {num(series[series.length - 1]?.avg_score ?? 0)}</span>
                  </summary>
                  <div className="border-t border-line px-3 py-2">
                    <table className="data">
                      <thead>
                        <tr>
                          <th>Run</th>
                          <th className="num">Tasks</th>
                          <th className="num">Avg score</th>
                          <th className="num">Pass rate</th>
                          <th className="num">Avg cost</th>
                          <th className="num">TTFT</th>
                          <th className="num">Tok/s</th>
                        </tr>
                      </thead>
                      <tbody>
                        {series.map((point) => (
                          <tr key={point.run_id}>
                            <td className="font-mono text-[12px]">{point.run_id}</td>
                            <td className="num">{point.n_tasks}</td>
                            <td className="num">{num(point.avg_score)}</td>
                            <td className="num">{pct(point.pass_rate)}</td>
                            <td className="num">${point.avg_cost.toFixed(6)}</td>
                            <td className="num">{num(point.avg_ttft_s)}s</td>
                            <td className="num">{point.avg_tokens_per_sec.toFixed(1)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </details>
              ))}
            </div>
          </Card>
        </>
      )}
    </div>
  )
}
