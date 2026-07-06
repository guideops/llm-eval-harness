import { NavLink, Outlet, useSearchParams } from 'react-router-dom'
import { useApi } from '@/lib/api'
import type { RunInfo } from '@/lib/types'
import { Badge, Select } from '@/components/ui'
import { shortDate } from '@/lib/format'

const NAV = [
  { to: '/', label: 'Runs' },
  { to: '/compare', label: 'Compare' },
  { to: '/scorecard', label: 'Scorecard' },
  { to: '/timeline', label: 'Timeline' },
  { to: '/transcripts', label: 'Transcripts' },
  { to: '/failures', label: 'Failures' },
  { to: '/showcase', label: 'Showcase' },
  { to: '/side-by-side', label: 'Side by Side' },
  { to: '/new-run', label: 'New Run' },
]

export function useSelectedRun(runs: RunInfo[] | null): [string | null, (runId: string) => void] {
  const [params, setParams] = useSearchParams()
  const fromUrl = params.get('run')
  const valid = runs?.some((run) => run.run_id === fromUrl) ? fromUrl : null
  const selected = valid ?? runs?.[0]?.run_id ?? null
  const set = (runId: string) => {
    params.set('run', runId)
    setParams(params, { replace: true })
  }
  return [selected, set]
}

export default function Layout() {
  const { data: runs } = useApi<RunInfo[]>('/api/runs')
  const [selected, setSelected] = useSelectedRun(runs)
  const selectedInfo = runs?.find((run) => run.run_id === selected) ?? null

  return (
    <div className="flex min-h-screen">
      <aside className="flex w-52 shrink-0 flex-col border-r border-line bg-panel">
        <div className="border-b border-line px-4 py-4">
          <div className="text-[13px] font-bold tracking-tight text-ink">LLM Eval Harness</div>
          <div className="mt-0.5 text-[11px] text-ink-faint">analysis desk</div>
        </div>
        <nav className="flex flex-col gap-0.5 p-2">
          {NAV.map((item) => (
            <NavLink
              key={item.to}
              to={{ pathname: item.to, search: selected ? `?run=${selected}` : '' }}
              end={item.to === '/'}
              className={({ isActive }) =>
                `rounded-md px-3 py-1.5 text-[13px] transition-colors ${
                  isActive ? 'bg-panel-2 font-semibold text-accent' : 'text-ink-dim hover:bg-panel-2 hover:text-ink'
                }`
              }
            >
              {item.label}
            </NavLink>
          ))}
        </nav>
        <div className="mt-auto p-3 text-[10px] leading-relaxed text-ink-faint">
          API :8000 · UI-agnostic core
        </div>
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex items-center gap-3 border-b border-line bg-panel px-5 py-2.5">
          <span className="text-[11px] font-semibold uppercase tracking-[0.08em] text-ink-faint">Run</span>
          {runs && runs.length > 0 && selected ? (
            <>
              <Select
                value={selected}
                onChange={setSelected}
                options={runs.map((run) => ({ value: run.run_id, label: run.run_id }))}
                className="min-w-72"
              />
              {selectedInfo && (
                <div className="flex items-center gap-2">
                  <Badge tone="info">{selectedInfo.suite ?? 'unknown suite'}</Badge>
                  {selectedInfo.mock && <Badge tone="warn">mock</Badge>}
                  <span className="font-mono text-[11px] text-ink-faint">{shortDate(selectedInfo.created_at_utc)}</span>
                </div>
              )}
            </>
          ) : (
            <span className="text-[13px] text-ink-faint">no runs yet</span>
          )}
        </header>
        <main className="min-w-0 flex-1 overflow-auto p-5">
          <Outlet context={{ runId: selected }} />
        </main>
      </div>
    </div>
  )
}
