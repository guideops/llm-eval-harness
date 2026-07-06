import { useMemo, useState } from 'react'
import { useApi } from '@/lib/api'
import type { Analytics, RowFull, RunInfo } from '@/lib/types'
import { Badge, Card, Empty, ErrorBox, Select, Spinner } from '@/components/ui'
import { money, num } from '@/lib/format'
import { runFileUrl } from '@/lib/api'

function Pane({ runId, model, taskId }: { runId: string; model: string; taskId: string }) {
  const { data: analytics } = useApi<Analytics>(`/api/runs/${runId}/analytics`)
  const row = useMemo(
    () => analytics?.rows.find((entry) => entry.model_name === model && entry.task_id === taskId) ?? null,
    [analytics, model, taskId],
  )
  const { data: full, loading } = useApi<RowFull>(row ? `/api/runs/${runId}/rows/${row.row_id}` : null)

  if (!row) return <Empty message="No matching row." />
  if (loading || !full) return <Spinner />

  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap gap-x-4 gap-y-1 font-mono text-[11px] text-ink-dim">
        <span className={full.passed ? 'text-good' : 'text-bad'}>score {num(full.score, 2)}</span>
        <span>cost {money(full.cost_usd)}</span>
        <span>ttft {num(full.ttft_s)}s</span>
        <span>{(full.tokens_per_sec ?? 0).toFixed(1)} tok/s</span>
        {full.failure_mode && full.failure_mode !== 'none' && <Badge tone="bad">{full.failure_mode}</Badge>}
        {full.task_fingerprint && <span title={full.task_fingerprint}>fp {full.task_fingerprint.slice(0, 8)}</span>}
      </div>
      {full.artifact_path ? (
        <iframe
          src={runFileUrl(runId, full.artifact_path)}
          title={`${model} ${taskId}`}
          sandbox="allow-scripts"
          className="h-96 w-full rounded-md border border-line bg-white"
        />
      ) : (
        <pre className="max-h-96 overflow-auto whitespace-pre-wrap rounded-md bg-bg p-3 font-mono text-[12px] leading-relaxed">
          {full.text || '(empty)'}
        </pre>
      )}
    </div>
  )
}

export default function SideBySide() {
  const { data: runs } = useApi<RunInfo[]>('/api/runs')
  const [baseRun, setBaseRun] = useState('')
  const [candidateRun, setCandidateRun] = useState('')
  const activeBase = baseRun || runs?.[0]?.run_id || ''
  const activeCandidate = candidateRun || runs?.[0]?.run_id || ''

  const { data: baseAnalytics } = useApi<Analytics>(activeBase ? `/api/runs/${activeBase}/analytics` : null)
  const { data: candidateAnalytics } = useApi<Analytics>(activeCandidate ? `/api/runs/${activeCandidate}/analytics` : null)

  const [task, setTask] = useState('')
  const [baseModel, setBaseModel] = useState('')
  const [candidateModel, setCandidateModel] = useState('')

  if (!runs) return <Spinner />
  if (runs.length === 0) return <Empty message="No runs yet." />

  const baseTasks = [...new Set(baseAnalytics?.rows.map((row) => row.task_id) ?? [])].sort()
  const candidateTasks = new Set(candidateAnalytics?.rows.map((row) => row.task_id) ?? [])
  const sharedTasks = baseTasks.filter((id) => candidateTasks.has(id))
  const activeTask = task && sharedTasks.includes(task) ? task : sharedTasks[0] ?? ''

  const baseModels = [...new Set(baseAnalytics?.rows.filter((row) => row.task_id === activeTask).map((row) => row.model_name) ?? [])].sort()
  const candidateModels = [
    ...new Set(candidateAnalytics?.rows.filter((row) => row.task_id === activeTask).map((row) => row.model_name) ?? []),
  ].sort()
  const activeBaseModel = baseModel && baseModels.includes(baseModel) ? baseModel : baseModels[0] ?? ''
  const activeCandidateModel = candidateModel && candidateModels.includes(candidateModel) ? candidateModel : candidateModels[0] ?? ''

  const baseFp = baseAnalytics?.rows.find((row) => row.task_id === activeTask && row.model_name === activeBaseModel)?.task_fingerprint
  const candidateFp = candidateAnalytics?.rows.find(
    (row) => row.task_id === activeTask && row.model_name === activeCandidateModel,
  )?.task_fingerprint
  const fingerprintMismatch = Boolean(baseFp && candidateFp && baseFp !== candidateFp)

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center gap-3">
        <Select value={activeTask} onChange={setTask} options={sharedTasks.map((id) => ({ value: id, label: id }))} className="min-w-64" />
        {fingerprintMismatch && <ErrorBox message="Task fingerprint mismatch — this task changed between the two runs." />}
      </div>
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
        <Card
          title="Baseline"
          actions={
            <div className="flex gap-2">
              <Select value={activeBase} onChange={setBaseRun} options={runs.map((run) => ({ value: run.run_id, label: run.run_id }))} />
              <Select value={activeBaseModel} onChange={setBaseModel} options={baseModels.map((name) => ({ value: name, label: name }))} />
            </div>
          }
        >
          {activeTask && activeBaseModel ? <Pane runId={activeBase} model={activeBaseModel} taskId={activeTask} /> : <Empty message="Pick a task." />}
        </Card>
        <Card
          title="Candidate"
          actions={
            <div className="flex gap-2">
              <Select
                value={activeCandidate}
                onChange={setCandidateRun}
                options={runs.map((run) => ({ value: run.run_id, label: run.run_id }))}
              />
              <Select
                value={activeCandidateModel}
                onChange={setCandidateModel}
                options={candidateModels.map((name) => ({ value: name, label: name }))}
              />
            </div>
          }
        >
          {activeTask && activeCandidateModel ? (
            <Pane runId={activeCandidate} model={activeCandidateModel} taskId={activeTask} />
          ) : (
            <Empty message="Pick a task." />
          )}
        </Card>
      </div>
    </div>
  )
}
