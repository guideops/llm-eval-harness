import { useEffect, useMemo, useState } from 'react'
import { apiPost, runFileUrl, useApi } from '@/lib/api'
import type { Analytics, PairwiseData, PicksData, RowLite, RunInfo } from '@/lib/types'
import { hashString, seededShuffle } from '@/lib/blind'
import { useSidecarJob } from '@/lib/useSidecarJob'
import { Badge, Button, Card, Empty, ErrorBox, ScoreText, Select, Spinner } from '@/components/ui'
import { money, num } from '@/lib/format'

const SLOT_LABELS = ['A', 'B', 'C', 'D']
const SLOT_COLORS = ['text-info', 'text-accent', 'text-good', 'text-warn']

interface Column {
  runId: string
  model: string
}

interface SuiteTask {
  id: string
  prompt?: string
}

function newSeed(): string {
  return Math.random().toString(36).slice(2)
}

export default function CompareRuns() {
  const { data: runs } = useApi<RunInfo[]>('/api/runs')
  const [columns, setColumns] = useState<Column[]>([])
  const [blind, setBlind] = useState(true)
  const [blindSeed, setBlindSeed] = useState(newSeed)
  const [revealed, setRevealed] = useState<Set<number>>(new Set())
  const [taskIdx, setTaskIdx] = useState(0)
  const [fullscreen, setFullscreen] = useState<{ url: string; label: string } | null>(null)

  // Seed two columns from the newest run once runs arrive.
  useEffect(() => {
    if (!runs || runs.length === 0 || columns.length > 0) return
    const first = runs[0]
    const models = first.models.slice(0, 2)
    if (models.length >= 2) {
      setColumns(models.map((model) => ({ runId: first.run_id, model })))
    } else if (models.length === 1) {
      setColumns([
        { runId: first.run_id, model: models[0] },
        { runId: first.run_id, model: models[0] },
      ])
    }
  }, [runs, columns.length])

  // Fixed 4-slot data fetches (constant hook count regardless of column count).
  const a0 = useApi<Analytics>(columns[0] ? `/api/runs/${columns[0].runId}/analytics` : null)
  const a1 = useApi<Analytics>(columns[1] ? `/api/runs/${columns[1].runId}/analytics` : null)
  const a2 = useApi<Analytics>(columns[2] ? `/api/runs/${columns[2].runId}/analytics` : null)
  const a3 = useApi<Analytics>(columns[3] ? `/api/runs/${columns[3].runId}/analytics` : null)
  const p0 = useApi<PairwiseData | null>(columns[0] ? `/api/runs/${columns[0].runId}/pairwise` : null)
  const p1 = useApi<PairwiseData | null>(columns[1] ? `/api/runs/${columns[1].runId}/pairwise` : null)
  const p2 = useApi<PairwiseData | null>(columns[2] ? `/api/runs/${columns[2].runId}/pairwise` : null)
  const p3 = useApi<PairwiseData | null>(columns[3] ? `/api/runs/${columns[3].runId}/pairwise` : null)
  const analytics = [a0.data, a1.data, a2.data, a3.data]
  const pairwise = [p0.data, p1.data, p2.data, p3.data]
  const picks = useApi<PicksData>('/api/picks')

  // Ordered union of showcase task ids across columns (suite order of first column wins).
  const tasks = useMemo(() => {
    const seen = new Set<string>()
    const out: string[] = []
    columns.forEach((_, i) => {
      const rows = analytics[i]?.rows ?? []
      for (const row of rows) {
        if (row.track === 'showcase' && !seen.has(row.task_id)) {
          seen.add(row.task_id)
          out.push(row.task_id)
        }
      }
    })
    return out
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [columns, a0.data, a1.data, a2.data, a3.data])

  const activeTask = tasks[Math.min(taskIdx, Math.max(tasks.length - 1, 0))] ?? ''

  // Resolve one showcase row per column for the active task (min repeat).
  const rows: (RowLite | null)[] = useMemo(
    () =>
      columns.map((col, i) => {
        const candidates = (analytics[i]?.rows ?? []).filter(
          (row) => row.track === 'showcase' && row.model_name === col.model && row.task_id === activeTask,
        )
        if (candidates.length === 0) return null
        return candidates.reduce((best, row) => (row.repeat < best.repeat ? row : best))
      }),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [columns, activeTask, a0.data, a1.data, a2.data, a3.data],
  )

  // Blind permutation: slot -> column index. Stable per (seed, task); Re-blind = new seed.
  const perm = useMemo(() => {
    const indices = columns.map((_, i) => i)
    if (!blind) return indices
    return seededShuffle(indices, hashString(`${blindSeed}:${activeTask}`))
  }, [columns, blind, blindSeed, activeTask])

  useEffect(() => {
    setRevealed(new Set())
  }, [activeTask])

  // Esc exits fullscreen.
  useEffect(() => {
    if (!fullscreen) return
    const handler = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setFullscreen(null)
    }
    window.addEventListener('keydown', handler)
    return () => window.removeEventListener('keydown', handler)
  }, [fullscreen])

  if (!runs) return <Spinner />
  if (runs.length === 0) return <Empty message="No runs yet." />
  if (columns.length < 2) return <Empty message="Need at least two showcase rows to compare." />

  const allRevealed = !blind || revealed.size >= columns.length
  const fingerprints = new Set(rows.filter(Boolean).map((row) => row!.task_fingerprint).filter(Boolean))
  const fingerprintMismatch = fingerprints.size > 1

  const suiteMeta = analytics[0]?.metadata as { suite?: { tasks?: SuiteTask[] }; suite_path?: string } | null
  const promptText = suiteMeta?.suite?.tasks?.find((task) => task.id === activeTask)?.prompt ?? null

  const singleRun = new Set(columns.map((col) => col.runId)).size === 1
  const submitPick = async (slot: number) => {
    const winner = rows[perm[slot]]
    if (!winner) return
    const contenders = rows
      .filter((row): row is RowLite => row !== null)
      .map((row) => ({ run_id: row.run_id, row_id: row.row_id, model_name: row.model_name }))
    await apiPost('/api/picks', {
      task_id: activeTask,
      winner: { run_id: winner.run_id, row_id: winner.row_id, model_name: winner.model_name },
      contenders,
    })
    picks.reload()
  }

  const gridCols = columns.length <= 2 ? 'xl:grid-cols-2' : columns.length === 3 ? 'xl:grid-cols-3' : 'xl:grid-cols-2 2xl:grid-cols-4'

  return (
    <div className="space-y-4">
      <ColumnConfigBar runs={runs} columns={columns} setColumns={setColumns} analytics={analytics} blind={blind} />

      <div className="flex flex-wrap items-center gap-2">
        <TaskStrip tasks={tasks} activeIdx={tasks.indexOf(activeTask)} onSelect={setTaskIdx} />
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <Button onClick={() => setTaskIdx((i) => Math.max(0, i - 1))} disabled={taskIdx <= 0}>
          ‹ Prev
        </Button>
        <Button onClick={() => setTaskIdx((i) => Math.min(tasks.length - 1, i + 1))} disabled={taskIdx >= tasks.length - 1}>
          Next ›
        </Button>
        <span className="font-mono text-[12px] text-ink-faint">
          {tasks.length > 0 ? `${tasks.indexOf(activeTask) + 1} / ${tasks.length}` : '0 / 0'} · {activeTask}
        </span>
        {fingerprintMismatch && <Badge tone="warn">task fingerprint differs across columns</Badge>}
        <span className="flex-1" />
        {blind ? (
          <>
            <Button onClick={() => setRevealed(new Set(columns.map((_, i) => i)))}>Reveal all</Button>
            <Button
              onClick={() => {
                setBlindSeed(newSeed())
                setRevealed(new Set())
              }}
            >
              Re-blind
            </Button>
            <Button variant="primary" onClick={() => setBlind(false)}>
              Blind: on
            </Button>
          </>
        ) : (
          <Button
            variant="primary"
            onClick={() => {
              setBlind(true)
              setBlindSeed(newSeed())
              setRevealed(new Set())
            }}
          >
            Blind: off
          </Button>
        )}
      </div>

      {promptText && <PromptPanel prompt={promptText} />}

      {tasks.length === 0 ? (
        <Empty message="No showcase tasks in the selected runs." />
      ) : (
        <div className={`grid grid-cols-1 gap-4 ${gridCols}`}>
          {perm.map((colIdx, slot) => (
            <ArtifactPane
              key={`${activeTask}:${slot}`}
              slot={slot}
              row={rows[colIdx]}
              column={columns[colIdx]}
              hidden={blind && !revealed.has(slot)}
              onReveal={() => setRevealed((prev) => new Set(prev).add(slot))}
              onPick={() => submitPick(slot)}
              onExpand={(url, label) => setFullscreen({ url, label })}
            />
          ))}
        </div>
      )}

      {allRevealed && (
        <JudgeSection
          columns={columns}
          rows={rows}
          pairwise={pairwise}
          singleRun={singleRun}
          suitePath={suiteMeta?.suite_path ?? null}
          onDone={() => {
            p0.reload()
            p1.reload()
            p2.reload()
            p3.reload()
          }}
        />
      )}

      <PicksSummary picks={picks.data} />

      {fullscreen && (
        <div className="fixed inset-0 z-50 flex flex-col bg-bg">
          <div className="flex items-center justify-between border-b border-line bg-panel px-4 py-2">
            <span className="font-mono text-[12px] text-ink-dim">{fullscreen.label}</span>
            <Button onClick={() => setFullscreen(null)}>✕ Exit preview (Esc)</Button>
          </div>
          <iframe src={fullscreen.url} title="fullscreen preview" sandbox="allow-scripts" className="w-full flex-1 bg-white" />
        </div>
      )}
    </div>
  )
}

function ColumnConfigBar({
  runs,
  columns,
  setColumns,
  analytics,
  blind,
}: {
  runs: RunInfo[]
  columns: Column[]
  setColumns: (cols: Column[]) => void
  analytics: (Analytics | null)[]
  blind: boolean
}) {
  const runOptions = runs.map((run) => ({ value: run.run_id, label: run.run_id }))
  return (
    <div className="relative">
      <div className={`flex flex-wrap items-center gap-3 ${blind ? 'pointer-events-none select-none blur-sm' : ''}`}>
        {columns.map((col, i) => {
          const models = [
            ...new Set(
              (analytics[i]?.rows ?? []).filter((row) => row.track === 'showcase').map((row) => row.model_name),
            ),
          ].sort()
          const modelOptions = (models.length > 0 ? models : [col.model]).map((name) => ({ value: name, label: name }))
          return (
            <div key={i} className="flex items-center gap-1.5 rounded-md border border-line bg-panel px-2 py-1.5">
              <span className={`font-mono text-[12px] font-bold ${SLOT_COLORS[i]}`}>{SLOT_LABELS[i]}</span>
              <Select
                value={col.runId}
                onChange={(runId) => setColumns(columns.map((c, j) => (j === i ? { runId, model: c.model } : c)))}
                options={runOptions}
              />
              <Select
                value={col.model}
                onChange={(model) => setColumns(columns.map((c, j) => (j === i ? { ...c, model } : c)))}
                options={modelOptions}
              />
              {columns.length > 2 && (
                <button
                  type="button"
                  onClick={() => setColumns(columns.filter((_, j) => j !== i))}
                  className="px-1 text-[13px] text-ink-faint hover:text-bad"
                  title="Remove column"
                >
                  ✕
                </button>
              )}
            </div>
          )
        })}
        {columns.length < 4 && (
          <Button onClick={() => setColumns([...columns, { ...columns[columns.length - 1] }])}>+ column</Button>
        )}
      </div>
      {blind && (
        <div className="absolute inset-0 flex items-center justify-center">
          <Badge tone="dim">column setup hidden while blind</Badge>
        </div>
      )}
    </div>
  )
}

function TaskStrip({
  tasks,
  activeIdx,
  onSelect,
}: {
  tasks: string[]
  activeIdx: number
  onSelect: (idx: number) => void
}) {
  if (tasks.length === 0) return null
  return (
    <div className="flex flex-wrap gap-1.5">
      {tasks.map((task, i) => (
        <button
          key={task}
          type="button"
          onClick={() => onSelect(i)}
          className={`rounded-md border px-2.5 py-1 text-[12px] transition-colors ${
            i === activeIdx
              ? 'border-accent/60 bg-accent/15 font-semibold text-accent'
              : 'border-line bg-panel-2 text-ink-dim hover:border-ink-faint hover:text-ink'
          }`}
        >
          {task}
        </button>
      ))}
    </div>
  )
}

function PromptPanel({ prompt }: { prompt: string }) {
  const [open, setOpen] = useState(false)
  return (
    <Card
      title={
        <button type="button" onClick={() => setOpen((v) => !v)} className="uppercase tracking-[0.08em]">
          The prompt {open ? '▾' : '▸'}
        </button>
      }
    >
      {open ? (
        <pre className="max-h-80 overflow-auto whitespace-pre-wrap font-mono text-[12px] leading-relaxed text-ink-dim">
          {prompt}
        </pre>
      ) : (
        <p className="truncate font-mono text-[12px] text-ink-faint">{prompt.split('\n')[0]}</p>
      )}
    </Card>
  )
}

function ArtifactPane({
  slot,
  row,
  column,
  hidden,
  onReveal,
  onPick,
  onExpand,
}: {
  slot: number
  row: RowLite | null
  column: Column
  hidden: boolean
  onReveal: () => void
  onPick: () => Promise<void>
  onExpand: (url: string, label: string) => void
}) {
  const [picked, setPicked] = useState(false)
  const url = row?.artifact_path ? runFileUrl(row.run_id, row.artifact_path) : null

  return (
    <Card
      title={
        <span className="flex items-center gap-2 normal-case tracking-normal">
          <span className={`font-mono text-[13px] font-bold ${SLOT_COLORS[slot]}`}>{SLOT_LABELS[slot]}</span>
          {hidden ? (
            <button type="button" onClick={onReveal} className="text-[12px] text-ink-faint hover:text-ink">
              hidden — tap to reveal
            </button>
          ) : (
            <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
              <span className="text-[13px] font-semibold text-ink">{row?.model_name ?? column.model}</span>
              <span className="font-mono text-[11px] text-ink-faint">{column.runId}</span>
              {row && (
                <span className="flex gap-x-3 font-mono text-[11px] text-ink-dim">
                  <ScoreText score={row.score} />
                  <span>{money(row.cost_usd ?? 0)}</span>
                  <span>ttft {num(row.ttft_s)}s</span>
                  <span>{(row.tokens_per_sec ?? 0).toFixed(1)} tok/s</span>
                </span>
              )}
            </span>
          )}
        </span>
      }
      actions={
        <span className="flex items-center gap-2">
          <button
            type="button"
            title="My pick"
            disabled={!row}
            onClick={async () => {
              await onPick()
              setPicked(true)
              window.setTimeout(() => setPicked(false), 1500)
            }}
            className={`text-[15px] leading-none transition-colors ${picked ? 'text-warn' : 'text-ink-faint hover:text-warn'} disabled:opacity-30`}
          >
            {picked ? '★' : '☆'}
          </button>
          {url && (
            <>
              <button
                type="button"
                onClick={() => onExpand(url, hidden ? `slot ${SLOT_LABELS[slot]}` : `${row!.model_name} · ${row!.task_id}`)}
                className="text-[12px] text-info hover:underline"
              >
                expand ⤢
              </button>
              <a href={url} target="_blank" rel="noreferrer" className="text-[12px] text-info hover:underline">
                open ↗
              </a>
            </>
          )}
        </span>
      }
    >
      {url ? (
        <iframe
          src={url}
          title={`slot ${SLOT_LABELS[slot]}`}
          sandbox="allow-scripts"
          className="h-[28rem] w-full rounded-md border border-line bg-white"
        />
      ) : (
        <div className="flex h-[28rem] w-full items-center justify-center rounded-md border border-line bg-panel-2 text-[13px] text-ink-faint">
          no artifact for this slot
        </div>
      )}
    </Card>
  )
}

function JudgeSection({
  columns,
  rows,
  pairwise,
  singleRun,
  suitePath,
  onDone,
}: {
  columns: Column[]
  rows: (RowLite | null)[]
  pairwise: (PairwiseData | null)[]
  singleRun: boolean
  suitePath: string | null
  onDone: () => void
}) {
  const job = useSidecarJob(onDone)
  const primary = pairwise[0]

  // Per-visible-row judge wins for the active task, matched by row_id.
  const rowIds = new Set(rows.filter(Boolean).map((row) => row!.row_id))
  const taskWins = new Map<string, number>()
  const seen = new Set<string>()
  columns.forEach((col, i) => {
    for (const comp of pairwise[i]?.comparisons ?? []) {
      const key = `${col.runId}:${comp.comparison_id}`
      if (seen.has(key)) continue
      seen.add(key)
      if (comp.winner && comp.winner !== 'tie' && (rowIds.has(comp.row_a_id) || rowIds.has(comp.row_b_id))) {
        taskWins.set(comp.winner, (taskWins.get(comp.winner) ?? 0) + 1)
      }
    }
  })

  return (
    <Card
      title="LLM blind judge"
      actions={
        singleRun &&
        suitePath && (
          <Button
            variant="primary"
            disabled={job.running}
            onClick={() => job.launch(`/api/runs/${columns[0].runId}/pairwise`, { suite_path: suitePath, force: !!primary })}
          >
            {job.running ? 'Judging pairs…' : primary ? 'Re-run blind judge' : 'Run blind judge'}
          </Button>
        )
      }
    >
      {job.error && <ErrorBox message={`pairwise: ${job.error}`} />}
      {!singleRun && (
        <p className="mb-3 text-[12px] text-ink-faint">
          Columns span multiple runs — pairwise judging is per run, so only same-run comparisons appear here.
        </p>
      )}
      {taskWins.size > 0 && (
        <div className="mb-3 flex flex-wrap items-center gap-2">
          <span className="text-[11px] font-semibold uppercase tracking-[0.08em] text-ink-faint">This task</span>
          {[...taskWins.entries()]
            .sort((a, b) => b[1] - a[1])
            .map(([model, wins]) => (
              <Badge key={model} tone="info">
                {model} · {wins} win{wins > 1 ? 's' : ''}
              </Badge>
            ))}
        </div>
      )}
      {primary && singleRun ? (
        <div className="overflow-x-auto">
          <table className="w-full text-[13px]">
            <thead>
              <tr className="border-b border-line text-left text-[11px] font-semibold uppercase tracking-[0.08em] text-ink-faint">
                <th className="py-1.5 pr-4">Model</th>
                <th className="py-1.5 pr-4">ELO</th>
                <th className="py-1.5 pr-4">Win rate</th>
                <th className="py-1.5 pr-4">W / L / T</th>
                <th className="py-1.5 pr-4">Comparisons</th>
              </tr>
            </thead>
            <tbody>
              {primary.leaderboard.map((entry) => (
                <tr key={entry.model_name} className="border-b border-line/50">
                  <td className="py-1.5 pr-4 font-medium text-ink">{entry.model_name}</td>
                  <td className="py-1.5 pr-4 font-mono text-ink">
                    {Math.round(entry.elo_rating)}
                    <span className={`ml-1.5 text-[11px] ${entry.elo_delta >= 0 ? 'text-good' : 'text-bad'}`}>
                      {entry.elo_delta >= 0 ? '+' : ''}
                      {Math.round(entry.elo_delta)}
                    </span>
                  </td>
                  <td className="py-1.5 pr-4 font-mono text-ink-dim">{(entry.win_rate * 100).toFixed(0)}%</td>
                  <td className="py-1.5 pr-4 font-mono text-ink-dim">
                    {entry.wins} / {entry.losses} / {entry.ties}
                  </td>
                  <td className="py-1.5 pr-4 font-mono text-ink-dim">{entry.comparisons}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : singleRun ? (
        <p className="text-[12px] text-ink-faint">No pairwise judging on this run yet.</p>
      ) : null}
    </Card>
  )
}

function PicksSummary({ picks }: { picks: PicksData | null }) {
  if (!picks || picks.leaderboard.length === 0) return null
  return (
    <Card title="Your picks">
      <div className="flex flex-wrap gap-2">
        {picks.leaderboard.map((entry) => (
          <Badge key={entry.model_name} tone={entry.win_rate >= 0.5 ? 'good' : 'dim'}>
            {entry.model_name} · {entry.wins}/{entry.appearances} · {(entry.win_rate * 100).toFixed(0)}%
          </Badge>
        ))}
      </div>
    </Card>
  )
}
