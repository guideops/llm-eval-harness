import { useMemo, useState } from 'react'
import { useApi } from '@/lib/api'
import type { Analytics, RowFull } from '@/lib/types'
import { useRunId } from '@/lib/useRun'
import { Badge, Card, Empty, ErrorBox, ScoreText, Select, Spinner } from '@/components/ui'
import { money, num } from '@/lib/format'

function RowDetail({ runId, rowId }: { runId: string; rowId: string }) {
  const { data, error, loading } = useApi<RowFull>(`/api/runs/${runId}/rows/${rowId}`)
  if (loading) return <Spinner label="Loading transcript…" />
  if (error) return <ErrorBox message={error} />
  if (!data) return null
  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap gap-x-5 gap-y-1 font-mono text-[11px] text-ink-dim">
        <span>in {data.input_tokens ?? 0} tok</span>
        <span>out {data.output_tokens ?? 0} tok</span>
        <span>cost {money(data.cost_usd)}</span>
        <span>ttft {num(data.ttft_s)}s</span>
        <span>total {num(data.total_s)}s</span>
        <span>stop {data.stop_reason ?? '?'}</span>
      </div>
      {data.error && <ErrorBox message={data.error} />}
      {Object.keys(data.score_details ?? {}).length > 0 && (
        <pre className="max-h-48 overflow-auto rounded-md bg-bg p-3 font-mono text-[11px] text-ink-dim">
          {JSON.stringify(data.score_details, null, 2)}
        </pre>
      )}
      <pre className="max-h-96 overflow-auto whitespace-pre-wrap rounded-md bg-bg p-3 font-mono text-[12px] leading-relaxed text-ink">
        {data.text || '(empty)'}
      </pre>
    </div>
  )
}

export default function Transcripts() {
  const runId = useRunId()
  const { data, error, loading } = useApi<Analytics>(runId ? `/api/runs/${runId}/analytics` : null)
  const [track, setTrack] = useState('all')
  const [model, setModel] = useState('all')
  const [status, setStatus] = useState('all')

  const rows = useMemo(() => {
    if (!data) return []
    return data.rows.filter((row) => {
      if (track !== 'all' && row.track !== track) return false
      if (model !== 'all' && row.model_name !== model) return false
      if (status === 'passed' && !row.passed) return false
      if (status === 'failed' && row.passed) return false
      return true
    })
  }, [data, track, model, status])

  if (!runId) return <Empty message="Select a run." />
  if (loading) return <Spinner />
  if (error) return <ErrorBox message={error} />
  if (!data) return null

  const tracks = [...new Set(data.rows.map((row) => row.track))].sort()
  const models = [...new Set(data.rows.map((row) => row.model_name))].sort()

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap gap-3">
        <Select
          value={track}
          onChange={setTrack}
          options={[{ value: 'all', label: 'all tracks' }, ...tracks.map((name) => ({ value: name, label: name }))]}
        />
        <Select
          value={model}
          onChange={setModel}
          options={[{ value: 'all', label: 'all models' }, ...models.map((name) => ({ value: name, label: name }))]}
        />
        <Select
          value={status}
          onChange={setStatus}
          options={[
            { value: 'all', label: 'all rows' },
            { value: 'passed', label: 'passed only' },
            { value: 'failed', label: 'failed only' },
          ]}
        />
        <span className="self-center text-[12px] text-ink-faint">{rows.length} rows</span>
      </div>
      <Card title="Transcripts">
        {rows.length === 0 ? (
          <Empty message="No rows match the filters." />
        ) : (
          <div className="flex flex-col gap-1.5">
            {rows.map((row) => (
              <details key={row.row_id} className="rounded-md border border-line bg-panel-2">
                <summary className="flex cursor-pointer flex-wrap items-center gap-2 px-3 py-2 text-[13px]">
                  <Badge tone="dim">{row.track}</Badge>
                  <span className="font-mono text-[12px]">{row.task_id}</span>
                  <span className="text-ink-dim">·</span>
                  <span>{row.model_name}</span>
                  {row.repeat > 1 && <span className="text-[11px] text-ink-faint">r{row.repeat}</span>}
                  <span className="ml-auto flex items-center gap-2">
                    {row.failure_mode && row.failure_mode !== 'none' && <Badge tone="bad">{row.failure_mode}</Badge>}
                    <ScoreText score={row.score} />
                  </span>
                </summary>
                <div className="border-t border-line px-3 py-3">
                  <RowDetail runId={runId} rowId={row.row_id} />
                </div>
              </details>
            ))}
          </div>
        )}
      </Card>
    </div>
  )
}
