import { CartesianGrid, Legend, Scatter, ScatterChart, Tooltip, XAxis, YAxis, ResponsiveContainer, BarChart, Bar } from 'recharts'
import { useApi } from '@/lib/api'
import type { Analytics } from '@/lib/types'
import { useRunId } from '@/lib/useRun'
import { Card, Empty, ErrorBox, Spinner } from '@/components/ui'
import { money, num, pct } from '@/lib/format'

const PALETTE = ['#e8b04b', '#6ca0f0', '#4cc38a', '#e5484d', '#b58bd9', '#5bc8c8', '#e07b53', '#8a9963']

export default function Compare() {
  const runId = useRunId()
  const { data, error, loading } = useApi<Analytics>(runId ? `/api/runs/${runId}/analytics` : null)

  if (!runId) return <Empty message="Select a run." />
  if (loading) return <Spinner />
  if (error) return <ErrorBox message={error} />
  if (!data) return null

  const scatterData = data.models.map((model, index) => ({
    ...model,
    fill: PALETTE[index % PALETTE.length],
  }))
  const speedData = data.models.map((model) => ({
    name: model.model_name,
    'tok/s': Number(model.tokens_per_sec.toFixed(1)),
    'ttft ms': Number(((model.ttft_s || 0) * 1000).toFixed(0)),
  }))

  const trackNames = [...new Set(data.capabilities.map((cap) => cap.track))].sort()
  const modelNames = [...new Set(data.capabilities.map((cap) => cap.model_name))].sort()

  return (
    <div className="flex flex-col gap-4">
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
        <Card title="Quality vs cost">
          <ResponsiveContainer width="100%" height={300}>
            <ScatterChart margin={{ top: 10, right: 20, bottom: 10, left: 0 }}>
              <CartesianGrid stroke="#26282f" strokeDasharray="2 4" />
              <XAxis
                type="number"
                dataKey="cost_usd"
                name="cost"
                stroke="#6b6963"
                tick={{ fontSize: 11 }}
                tickFormatter={(value: number) => `$${value.toFixed(4)}`}
              />
              <YAxis type="number" dataKey="avg_score" name="score" domain={[0, 1]} stroke="#6b6963" tick={{ fontSize: 11 }} />
              <Tooltip
                contentStyle={{ background: '#1a1c21', border: '1px solid #26282f', borderRadius: 6, fontSize: 12 }}
                formatter={(value, name) => (name === 'cost' ? money(Number(value)) : num(Number(value)))}
              />
              {scatterData.map((model) => (
                <Scatter key={model.model_name} name={model.model_name} data={[model]} fill={model.fill} />
              ))}
              <Legend wrapperStyle={{ fontSize: 11 }} />
            </ScatterChart>
          </ResponsiveContainer>
        </Card>
        <Card title="Speed">
          <ResponsiveContainer width="100%" height={300}>
            <BarChart data={speedData} margin={{ top: 10, right: 20, bottom: 10, left: 0 }}>
              <CartesianGrid stroke="#26282f" strokeDasharray="2 4" />
              <XAxis dataKey="name" stroke="#6b6963" tick={{ fontSize: 10 }} />
              <YAxis stroke="#6b6963" tick={{ fontSize: 11 }} />
              <Tooltip contentStyle={{ background: '#1a1c21', border: '1px solid #26282f', borderRadius: 6, fontSize: 12 }} />
              <Legend wrapperStyle={{ fontSize: 11 }} />
              <Bar dataKey="tok/s" fill="#e8b04b" radius={[3, 3, 0, 0]} />
              <Bar dataKey="ttft ms" fill="#6ca0f0" radius={[3, 3, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </Card>
      </div>

      <Card title="Capability matrix (avg score by track)">
        <table className="data">
          <thead>
            <tr>
              <th>Model</th>
              {trackNames.map((track) => (
                <th key={track} className="num">
                  {track}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {modelNames.map((model) => (
              <tr key={model}>
                <td>{model}</td>
                {trackNames.map((track) => {
                  const cell = data.capabilities.find((cap) => cap.model_name === model && cap.track === track)
                  if (!cell) return <td key={track} className="num text-ink-faint">—</td>
                  const tone = cell.avg_score >= 0.8 ? 'text-good' : cell.avg_score >= 0.5 ? 'text-warn' : 'text-bad'
                  return (
                    <td key={track} className={`num ${tone}`}>
                      {num(cell.avg_score, 2)}
                    </td>
                  )
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </Card>

      <Card title="Track readout">
        <table className="data">
          <thead>
            <tr>
              <th>Track</th>
              <th className="num">Avg score</th>
              <th className="num">Passed</th>
              <th className="num">Score SD</th>
            </tr>
          </thead>
          <tbody>
            {data.tracks.map((track) => (
              <tr key={track.track}>
                <td>{track.track}</td>
                <td className="num">{num(track.avg_score)}</td>
                <td className="num">
                  {track.passed}/{track.total} ({pct(track.total ? track.passed / track.total : 0)})
                </td>
                <td className="num">{num(track.score_stdev)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>
    </div>
  )
}
