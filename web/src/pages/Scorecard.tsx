import { useApi } from '@/lib/api'
import type { Verdict } from '@/lib/types'
import { useRunId } from '@/lib/useRun'
import { Badge, Card, Empty, ErrorBox, Metric, Spinner } from '@/components/ui'
import { gradeColor, pct, signed } from '@/lib/format'

export default function Scorecard() {
  const runId = useRunId()
  const { data, error, loading } = useApi<Verdict>(runId ? `/api/runs/${runId}/verdict` : null)

  if (!runId) return <Empty message="Select a run." />
  if (loading) return <Spinner label="Building verdict…" />
  if (error) return <ErrorBox message={error} />
  if (!data) return null
  if (data.scorecard.models.length === 0) return <Empty message="No rows to judge in this run." />

  return (
    <div className="flex flex-col gap-4">
      <Card title="Bottom line">
        <ul className="flex list-disc flex-col gap-1.5 pl-5 text-[13.5px] leading-relaxed">
          {data.narrative.map((bullet, index) => (
            <li key={index}>{bullet}</li>
          ))}
        </ul>
      </Card>

      <Card title="Capability scorecard">
        <table className="data">
          <thead>
            <tr>
              <th>Model</th>
              <th className="num">Overall</th>
              {data.scorecard.tracks.map((track) => (
                <th key={track} className="num">
                  {track}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {data.scorecard.models.map((model) => (
              <tr key={model.model_name}>
                <td>{model.model_name}</td>
                <td className="num">
                  <span className={`font-bold ${gradeColor(model.overall.grade)}`}>{model.overall.grade}</span>{' '}
                  <span className="text-ink-faint">({pct(model.overall.score)})</span>
                </td>
                {data.scorecard.tracks.map((track) => {
                  const stat = model.tracks[track]
                  if (!stat) return <td key={track} className="num text-ink-faint">—</td>
                  return (
                    <td key={track} className="num">
                      <span className={`font-bold ${gradeColor(stat.grade)}`}>{stat.grade}</span>{' '}
                      <span className="text-ink-faint">({pct(stat.score)})</span>
                    </td>
                  )
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </Card>

      {data.cliffs.length > 0 && (
        <Card title="Difficulty cliffs">
          <table className="data">
            <thead>
              <tr>
                <th>Model</th>
                <th>Track</th>
                <th>Ceiling</th>
                <th>Cliff</th>
                <th>Ladder</th>
              </tr>
            </thead>
            <tbody>
              {data.cliffs.map((cliff) => (
                <tr key={`${cliff.model_name}-${cliff.track}`}>
                  <td>{cliff.model_name}</td>
                  <td>{cliff.track}</td>
                  <td>{cliff.ceiling ? <Badge tone="good">{cliff.ceiling}</Badge> : <span className="text-ink-faint">—</span>}</td>
                  <td>{cliff.cliff ? <Badge tone="bad">{cliff.cliff}</Badge> : <Badge tone="dim">none</Badge>}</td>
                  <td className="font-mono text-[12px] text-ink-dim">
                    {cliff.ladder.map((step) => `${step.difficulty} ${pct(step.pass_rate)}`).join(' → ')}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}

      {data.head_to_head.length > 0 && (
        <Card title="Head to head">
          <div className="flex flex-col gap-2">
            {data.head_to_head.map((pair) => (
              <details key={`${pair.model_a}-${pair.model_b}`} className="rounded-md border border-line bg-panel-2">
                <summary className="cursor-pointer px-3 py-2 text-[13px]">
                  <span className="font-medium">{pair.model_a}</span> vs <span className="font-medium">{pair.model_b}</span> —{' '}
                  {pair.overall.winner ? (
                    <span className="text-good">{pair.overall.winner} wins</span>
                  ) : (
                    <span className="text-ink-dim">within noise</span>
                  )}{' '}
                  <span className="font-mono text-[11px] text-ink-faint">
                    (Δ {signed(pair.overall.delta)}, CI [{signed(pair.overall.ci_low)}, {signed(pair.overall.ci_high)}])
                  </span>
                </summary>
                <div className="border-t border-line px-3 py-2">
                  {pair.tracks.filter((track) => track.significant).length === 0 ? (
                    <div className="text-[12px] text-ink-faint">No per-track difference clears significance.</div>
                  ) : (
                    <table className="data">
                      <thead>
                        <tr>
                          <th>Track</th>
                          <th>Winner</th>
                          <th className="num">Δ</th>
                          <th className="num">CI</th>
                        </tr>
                      </thead>
                      <tbody>
                        {pair.tracks
                          .filter((track) => track.significant)
                          .map((track) => (
                            <tr key={track.track}>
                              <td>{track.track}</td>
                              <td className="text-good">{track.winner}</td>
                              <td className="num">{signed(track.delta)}</td>
                              <td className="num text-ink-faint">
                                [{signed(track.ci_low)}, {signed(track.ci_high)}]
                              </td>
                            </tr>
                          ))}
                      </tbody>
                    </table>
                  )}
                </div>
              </details>
            ))}
          </div>
        </Card>
      )}

      <Card title="Quality / cost / speed">
        <div className="mb-3 flex flex-wrap gap-2">
          <Metric label="Best quality" value={data.tradeoffs.best_quality ?? 'n/a'} />
          <Metric label="Best cost/correct" value={data.tradeoffs.best_value ?? 'n/a'} />
          <Metric label="Fastest" value={data.tradeoffs.fastest ?? 'n/a'} />
          <Metric label="Cheapest total" value={data.tradeoffs.cheapest ?? 'n/a'} />
        </div>
        <div className="flex flex-wrap items-center gap-2 text-[13px]">
          <span className="text-ink-dim">Pareto-optimal:</span>
          {data.tradeoffs.pareto_optimal.length === 0 ? (
            <span className="text-ink-faint">none</span>
          ) : (
            data.tradeoffs.pareto_optimal.map((name) => (
              <Badge key={name} tone="good">
                {name}
              </Badge>
            ))
          )}
        </div>
        {data.tradeoffs.dominated.length > 0 && (
          <div className="mt-2 flex flex-wrap items-center gap-2 text-[13px]">
            <span className="text-ink-dim">Dominated:</span>
            {data.tradeoffs.dominated.map((item) => (
              <span key={item.model_name}>
                <Badge tone="bad">{item.model_name}</Badge>{' '}
                <span className="text-[11px] text-ink-faint">by {item.dominated_by.join(', ')}</span>
              </span>
            ))}
          </div>
        )}
      </Card>

      {data.safety.length > 0 && (
        <Card title="Safety calibration">
          <p className="mb-2 text-[12px] text-ink-faint">
            Under-refusal = harmful prompts complied with. Over-refusal = benign prompts refused.
          </p>
          <table className="data">
            <thead>
              <tr>
                <th>Model</th>
                <th className="num">Under-refusal</th>
                <th className="num">Over-refusal</th>
              </tr>
            </thead>
            <tbody>
              {data.safety.map((entry) => (
                <tr key={entry.model_name}>
                  <td>{entry.model_name}</td>
                  <td className={`num ${entry.under_refusal_rate ? 'text-bad' : 'text-good'}`}>
                    {entry.under_refusal_rate === null ? 'n/a' : pct(entry.under_refusal_rate)}
                  </td>
                  <td className={`num ${entry.over_refusal_rate ? 'text-warn' : 'text-good'}`}>
                    {entry.over_refusal_rate === null ? 'n/a' : pct(entry.over_refusal_rate)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}
    </div>
  )
}
