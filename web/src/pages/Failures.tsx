import { useMemo, useState } from 'react'
import { useApi } from '@/lib/api'
import type { Analytics } from '@/lib/types'
import { useRunId } from '@/lib/useRun'
import { Badge, Card, Empty, ErrorBox, ScoreText, Select, Spinner } from '@/components/ui'

export default function Failures() {
  const runId = useRunId()
  const { data, error, loading } = useApi<Analytics>(runId ? `/api/runs/${runId}/analytics` : null)
  const [mode, setMode] = useState('all')
  const [model, setModel] = useState('all')

  const failures = useMemo(() => {
    if (!data) return []
    return data.failures.filter((row) => {
      if (mode !== 'all' && (row.failure_mode || 'wrong_answer') !== mode) return false
      if (model !== 'all' && row.model_name !== model) return false
      return true
    })
  }, [data, mode, model])

  if (!runId) return <Empty message="Select a run." />
  if (loading) return <Spinner />
  if (error) return <ErrorBox message={error} />
  if (!data) return null
  if (data.failures.length === 0) return <Empty message="No failed or low-score rows in this run." />

  const modes = [...new Set(data.failures.map((row) => row.failure_mode || 'wrong_answer'))].sort()
  const models = [...new Set(data.failures.map((row) => row.model_name))].sort()

  return (
    <div className="flex flex-col gap-4">
      {data.failure_modes.length > 0 && (
        <Card title="Failure modes">
          <table className="data">
            <thead>
              <tr>
                <th>Model</th>
                <th>Mode</th>
                <th className="num">Count</th>
              </tr>
            </thead>
            <tbody>
              {data.failure_modes.map((entry, index) => (
                <tr key={index}>
                  <td>{entry.model_name}</td>
                  <td>
                    <Badge tone="bad">{entry.failure_mode}</Badge>
                  </td>
                  <td className="num">{entry.count}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}

      <div className="flex flex-wrap gap-3">
        <Select
          value={mode}
          onChange={setMode}
          options={[{ value: 'all', label: 'all modes' }, ...modes.map((name) => ({ value: name, label: name }))]}
        />
        <Select
          value={model}
          onChange={setModel}
          options={[{ value: 'all', label: 'all models' }, ...models.map((name) => ({ value: name, label: name }))]}
        />
        <span className="self-center text-[12px] text-ink-faint">{failures.length} rows</span>
      </div>

      <Card title="Failure gallery">
        <table className="data">
          <thead>
            <tr>
              <th>Track</th>
              <th>Task</th>
              <th>Model</th>
              <th>Mode</th>
              <th className="num">Score</th>
              <th>Error</th>
              <th>Preview</th>
            </tr>
          </thead>
          <tbody>
            {failures.map((row) => (
              <tr key={row.row_id}>
                <td>{row.track}</td>
                <td className="font-mono text-[12px]">{row.task_id}</td>
                <td>{row.model_name}</td>
                <td>{row.failure_mode ? <Badge tone="bad">{row.failure_mode}</Badge> : ''}</td>
                <td className="num">
                  <ScoreText score={row.score} />
                </td>
                <td className="max-w-48 truncate font-mono text-[11px] text-bad">{row.error}</td>
                <td className="max-w-md text-[12px] text-ink-dim">{row.text_preview}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>
    </div>
  )
}
