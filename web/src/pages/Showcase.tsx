import { useEffect, useRef, useState } from 'react'
import { apiGet, apiPost, runFileUrl, useApi } from '@/lib/api'
import type { Analytics, InteractionResult, InteractionsData, Job, VlmJudgeData, VlmJudgment } from '@/lib/types'
import { useRunId } from '@/lib/useRun'
import { Badge, Button, Card, Empty, ErrorBox, ScoreText, Spinner } from '@/components/ui'

export default function Showcase() {
  const runId = useRunId()
  const { data, error, loading } = useApi<Analytics>(runId ? `/api/runs/${runId}/analytics` : null)
  const { data: vlm, reload: reloadVlm } = useApi<VlmJudgeData | null>(runId ? `/api/runs/${runId}/vlm-judge` : null)
  const { data: interactions, reload: reloadInteractions } = useApi<InteractionsData | null>(
    runId ? `/api/runs/${runId}/interactions` : null,
  )

  if (!runId) return <Empty message="Select a run." />
  if (loading) return <Spinner />
  if (error) return <ErrorBox message={error} />
  if (!data) return null

  const showcase = data.rows.filter((row) => row.track === 'showcase' && row.artifact_path)
  if (showcase.length === 0) return <Empty message="No showcase artifacts in this run." />

  const vlmByRow = new Map<string, VlmJudgment>((vlm?.judgments ?? []).map((item) => [item.row_id, item]))
  const interactionByRow = new Map<string, InteractionResult>(
    (interactions?.results ?? []).map((item) => [item.row_id, item]),
  )

  const suitePath = (data.metadata as { suite_path?: string } | null)?.suite_path ?? null

  return (
    <div className="space-y-4">
      {suitePath && (
        <LaunchPanel
          runId={runId}
          suitePath={suitePath}
          hasVlm={!!vlm}
          hasInteractions={!!interactions}
          onVlmDone={reloadVlm}
          onInteractionsDone={reloadInteractions}
        />
      )}
      {(vlm || interactions) && <JudgeLeaderboard vlm={vlm} interactions={interactions} />}
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
        {showcase.map((row) => {
          const visual = vlmByRow.get(row.row_id)
          const interaction = interactionByRow.get(row.row_id)
          return (
            <Card
              key={row.row_id}
              title={
                <span className="flex items-center gap-2 normal-case tracking-normal">
                  <span className="text-[13px] font-semibold text-ink">{row.model_name}</span>
                  <Badge tone="dim">{row.task_id}</Badge>
                  {row.repeat > 1 && <Badge tone="dim">r{row.repeat}</Badge>}
                </span>
              }
              actions={
                <span className="flex items-center gap-2">
                  <ScoreText score={row.score} />
                  <a
                    href={runFileUrl(runId, row.artifact_path!)}
                    target="_blank"
                    rel="noreferrer"
                    className="text-[12px] text-info hover:underline"
                  >
                    open ↗
                  </a>
                </span>
              }
            >
              <iframe
                src={runFileUrl(runId, row.artifact_path!)}
                title={`${row.model_name} ${row.task_id}`}
                sandbox="allow-scripts"
                className="h-96 w-full rounded-md border border-line bg-white"
              />
              {(visual || interaction) && (
                <div className="mt-3 flex flex-wrap items-center gap-2">
                  {visual && <VisualBadges runId={runId} judgment={visual} />}
                  {interaction && <InteractionBadges result={interaction} />}
                </div>
              )}
              {visual?.rationale && (
                <p className="mt-2 text-[12px] leading-relaxed text-ink-dim">{visual.rationale}</p>
              )}
            </Card>
          )
        })}
      </div>
    </div>
  )
}

function useSidecarJob(onDone: () => void) {
  const [jobId, setJobId] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const timer = useRef<number | undefined>(undefined)

  useEffect(() => {
    if (!jobId) return
    timer.current = window.setInterval(async () => {
      try {
        const job = await apiGet<Job>(`/api/jobs/${jobId}`)
        if (job.state === 'completed' || job.state === 'failed') {
          window.clearInterval(timer.current)
          setJobId(null)
          if (job.state === 'failed') setError(job.error ?? 'job failed')
          else onDone()
        }
      } catch (exc) {
        window.clearInterval(timer.current)
        setJobId(null)
        setError((exc as Error).message)
      }
    }, 2000)
    return () => window.clearInterval(timer.current)
  }, [jobId, onDone])

  const launch = async (path: string, body: Record<string, unknown>) => {
    setError(null)
    try {
      const result = await apiPost<{ job_id: string }>(path, body)
      setJobId(result.job_id)
    } catch (exc) {
      setError((exc as Error).message)
    }
  }

  return { running: jobId !== null, error, launch }
}

function LaunchPanel({
  runId,
  suitePath,
  hasVlm,
  hasInteractions,
  onVlmDone,
  onInteractionsDone,
}: {
  runId: string
  suitePath: string
  hasVlm: boolean
  hasInteractions: boolean
  onVlmDone: () => void
  onInteractionsDone: () => void
}) {
  const vlmJob = useSidecarJob(onVlmDone)
  const interactJob = useSidecarJob(onInteractionsDone)

  return (
    <div className="flex flex-wrap items-center gap-2">
      <Button
        variant="primary"
        disabled={vlmJob.running}
        onClick={() => vlmJob.launch(`/api/runs/${runId}/vlm-judge`, { suite_path: suitePath, force: hasVlm })}
      >
        {vlmJob.running ? 'Judging screenshots…' : hasVlm ? 'Re-run visual judge' : 'Run visual judge'}
      </Button>
      <Button
        variant="primary"
        disabled={interactJob.running}
        onClick={() =>
          interactJob.launch(`/api/runs/${runId}/interactions`, { suite_path: suitePath, force: hasInteractions })
        }
      >
        {interactJob.running ? 'Driving artifacts…' : hasInteractions ? 'Re-run interaction evals' : 'Run interaction evals'}
      </Button>
      {vlmJob.error && <ErrorBox message={`visual judge: ${vlmJob.error}`} />}
      {interactJob.error && <ErrorBox message={`interactions: ${interactJob.error}`} />}
    </div>
  )
}

function VisualBadges({ runId, judgment }: { runId: string; judgment: VlmJudgment }) {
  if (judgment.error) return <Badge tone="bad">visual judge: {judgment.error}</Badge>
  const score = judgment.score ?? 0
  const tone = score >= 0.8 ? 'good' : score >= 0.5 ? 'warn' : 'bad'
  return (
    <>
      <Badge tone={tone}>visual {score.toFixed(2)}</Badge>
      {(judgment.flags ?? []).map((flag) => (
        <Badge key={flag} tone="warn">
          {flag.replaceAll('_', ' ')}
        </Badge>
      ))}
      {judgment.screenshot && (
        <a
          href={runFileUrl(runId, judgment.screenshot)}
          target="_blank"
          rel="noreferrer"
          className="text-[12px] text-info hover:underline"
        >
          screenshot ↗
        </a>
      )}
    </>
  )
}

function InteractionBadges({ result }: { result: InteractionResult }) {
  if (result.error) return <Badge tone="bad">interaction: {result.error}</Badge>
  const score = result.score ?? 0
  const tone = score >= 1 ? 'good' : score >= 0.5 ? 'warn' : 'bad'
  const pageErrors = result.page_errors?.length ?? 0
  return (
    <>
      <Badge tone={tone}>
        interaction {result.passed_checks}/{result.checks} checks
      </Badge>
      {pageErrors > 0 && (
        <Badge tone="bad">
          {pageErrors} page error{pageErrors > 1 ? 's' : ''}
        </Badge>
      )}
    </>
  )
}

function JudgeLeaderboard({
  vlm,
  interactions,
}: {
  vlm: VlmJudgeData | null
  interactions: InteractionsData | null
}) {
  const models = new Set<string>()
  const visualByModel = new Map((vlm?.leaderboard ?? []).map((item) => [item.model_name, item]))
  const interactionByModel = new Map((interactions?.leaderboard ?? []).map((item) => [item.model_name, item]))
  visualByModel.forEach((_, name) => models.add(name))
  interactionByModel.forEach((_, name) => models.add(name))
  if (models.size === 0) return null

  return (
    <Card
      title="Visual & interaction judging"
      actions={vlm && <Badge tone="dim">judge: {vlm.judge_model}</Badge>}
    >
      <div className="overflow-x-auto">
        <table className="w-full text-[13px]">
          <thead>
            <tr className="border-b border-line text-left text-[11px] font-semibold uppercase tracking-[0.08em] text-ink-faint">
              <th className="py-1.5 pr-4">Model</th>
              <th className="py-1.5 pr-4">Visual score</th>
              <th className="py-1.5 pr-4">Flags</th>
              <th className="py-1.5 pr-4">Interaction score</th>
              <th className="py-1.5 pr-4">Passed rows</th>
            </tr>
          </thead>
          <tbody>
            {[...models].sort().map((name) => {
              const visual = visualByModel.get(name)
              const interaction = interactionByModel.get(name)
              return (
                <tr key={name} className="border-b border-line/50">
                  <td className="py-1.5 pr-4 font-medium text-ink">{name}</td>
                  <td className="py-1.5 pr-4">
                    {visual?.avg_visual_score != null ? <ScoreText score={visual.avg_visual_score} /> : '—'}
                  </td>
                  <td className="py-1.5 pr-4">
                    {visual && Object.keys(visual.flags).length > 0 ? (
                      <span className="flex flex-wrap gap-1">
                        {Object.entries(visual.flags).map(([flag, count]) => (
                          <Badge key={flag} tone="warn">
                            {flag.replaceAll('_', ' ')}×{count}
                          </Badge>
                        ))}
                      </span>
                    ) : (
                      '—'
                    )}
                  </td>
                  <td className="py-1.5 pr-4">
                    {interaction ? <ScoreText score={interaction.avg_interaction_score} /> : '—'}
                  </td>
                  <td className="py-1.5 pr-4 font-mono text-ink-dim">
                    {interaction ? `${interaction.passed_rows}/${interaction.rows}` : '—'}
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
    </Card>
  )
}
