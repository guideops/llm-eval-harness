import { runFileUrl, useApi } from '@/lib/api'
import type { Analytics } from '@/lib/types'
import { useRunId } from '@/lib/useRun'
import { Badge, Card, Empty, ErrorBox, ScoreText, Spinner } from '@/components/ui'

export default function Showcase() {
  const runId = useRunId()
  const { data, error, loading } = useApi<Analytics>(runId ? `/api/runs/${runId}/analytics` : null)

  if (!runId) return <Empty message="Select a run." />
  if (loading) return <Spinner />
  if (error) return <ErrorBox message={error} />
  if (!data) return null

  const showcase = data.rows.filter((row) => row.track === 'showcase' && row.artifact_path)
  if (showcase.length === 0) return <Empty message="No showcase artifacts in this run." />

  return (
    <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
      {showcase.map((row) => (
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
        </Card>
      ))}
    </div>
  )
}
