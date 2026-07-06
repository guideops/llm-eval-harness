import { useEffect, useMemo, useState } from 'react'
import { apiPost, useApi } from '@/lib/api'
import type { Job, ModelInfo, Preflight, SuiteInfo } from '@/lib/types'
import { Badge, Button, Card, Empty, ErrorBox, Metric, ProgressBar, Select, Spinner } from '@/components/ui'
import { money, shortDate } from '@/lib/format'

export default function NewRun() {
  const { data: suites } = useApi<SuiteInfo[]>('/api/suites')
  const { data: models } = useApi<ModelInfo[]>('/api/models?include_disabled=false')
  const { data: efforts } = useApi<string[]>('/api/efforts')
  const { data: jobs, reload: reloadJobs } = useApi<Job[]>('/api/jobs', 3000)

  const [suitePath, setSuitePath] = useState('')
  const [selectedModels, setSelectedModels] = useState<string[]>([])
  const [selectedEfforts, setSelectedEfforts] = useState<string[]>([])
  const [mock, setMock] = useState(true)
  const [force, setForce] = useState(false)
  const [promptCache, setPromptCache] = useState(false)
  const [maxCost, setMaxCost] = useState('')
  const [preflight, setPreflight] = useState<Preflight | null>(null)
  const [preflightError, setPreflightError] = useState<string | null>(null)
  const [launching, setLaunching] = useState(false)
  const [launchError, setLaunchError] = useState<string | null>(null)
  const [watchJob, setWatchJob] = useState<string | null>(null)

  const activeSuite = suitePath || suites?.[0]?.path || ''
  const suiteInfo = suites?.find((suite) => suite.path === activeSuite)

  // Default model selection: suite models when declared, else all enabled.
  useEffect(() => {
    if (!models) return
    const names = models.map((model) => model.name)
    const defaults = suiteInfo?.models?.length ? suiteInfo.models.filter((name) => names.includes(name)) : names
    setSelectedModels(defaults)
  }, [models, suiteInfo])

  const request = useMemo(
    () => ({
      suite_path: activeSuite,
      mock,
      model_names: selectedModels.length ? selectedModels : null,
      max_cost_usd: maxCost ? Number(maxCost) : null,
      effort_values: selectedEfforts.length ? selectedEfforts : null,
      prompt_cache: promptCache,
    }),
    [activeSuite, mock, selectedModels, maxCost, selectedEfforts, promptCache],
  )

  // Live preflight, debounced.
  useEffect(() => {
    if (!activeSuite) return
    const timer = window.setTimeout(() => {
      apiPost<Preflight>('/api/preflight', request)
        .then((result) => {
          setPreflight(result)
          setPreflightError(null)
        })
        .catch((exc: Error) => setPreflightError(exc.message))
    }, 350)
    return () => window.clearTimeout(timer)
  }, [request, activeSuite])

  const launch = async () => {
    setLaunching(true)
    setLaunchError(null)
    try {
      const result = await apiPost<{ job_id: string }>('/api/jobs', { ...request, force })
      setWatchJob(result.job_id)
      reloadJobs()
    } catch (exc) {
      setLaunchError((exc as Error).message)
    } finally {
      setLaunching(false)
    }
  }

  const watched = jobs?.find((job) => job.job_id === watchJob) ?? null

  if (!suites || !models || !efforts) return <Spinner />
  if (suites.length === 0) return <Empty message="No suite YAML files found." />

  const toggle = (list: string[], setList: (next: string[]) => void, value: string) => {
    setList(list.includes(value) ? list.filter((item) => item !== value) : [...list, value])
  }

  return (
    <div className="flex flex-col gap-4">
      <Card title="Launch a run">
        <div className="flex flex-col gap-4">
          <div className="flex flex-wrap items-center gap-3">
            <Select
              value={activeSuite}
              onChange={setSuitePath}
              options={suites.map((suite) => ({ value: suite.path, label: `${suite.name} (${suite.tasks ?? '?'} tasks)` }))}
              className="min-w-72"
            />
            {suiteInfo?.tracks && (
              <span className="flex flex-wrap gap-1">
                {suiteInfo.tracks.map((track) => (
                  <Badge key={track} tone="dim">
                    {track}
                  </Badge>
                ))}
              </span>
            )}
          </div>

          <div>
            <div className="mb-1.5 text-[11px] font-semibold uppercase tracking-[0.08em] text-ink-faint">Models</div>
            <div className="flex flex-wrap gap-1.5">
              {models.map((model) => {
                const active = selectedModels.includes(model.name)
                return (
                  <button
                    key={model.name}
                    type="button"
                    onClick={() => toggle(selectedModels, setSelectedModels, model.name)}
                    className={`rounded-md border px-2.5 py-1 font-mono text-[12px] transition-colors ${
                      active ? 'border-accent/60 bg-accent/15 text-accent' : 'border-line bg-panel-2 text-ink-dim hover:text-ink'
                    }`}
                  >
                    {model.name}
                  </button>
                )
              })}
            </div>
          </div>

          <div>
            <div className="mb-1.5 text-[11px] font-semibold uppercase tracking-[0.08em] text-ink-faint">
              Anthropic effort sweep (optional)
            </div>
            <div className="flex flex-wrap gap-1.5">
              {efforts.map((effort) => {
                const active = selectedEfforts.includes(effort)
                return (
                  <button
                    key={effort}
                    type="button"
                    onClick={() => toggle(selectedEfforts, setSelectedEfforts, effort)}
                    className={`rounded-md border px-2.5 py-1 font-mono text-[12px] transition-colors ${
                      active ? 'border-info/60 bg-info/15 text-info' : 'border-line bg-panel-2 text-ink-dim hover:text-ink'
                    }`}
                  >
                    {effort}
                  </button>
                )
              })}
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-4 text-[13px]">
            <label className="flex items-center gap-1.5">
              <input type="checkbox" checked={mock} onChange={(event) => setMock(event.target.checked)} /> mock provider
            </label>
            <label className="flex items-center gap-1.5">
              <input type="checkbox" checked={force} onChange={(event) => setForce(event.target.checked)} /> force re-run cached rows
            </label>
            <label className="flex items-center gap-1.5">
              <input type="checkbox" checked={promptCache} onChange={(event) => setPromptCache(event.target.checked)} /> Anthropic prompt
              cache
            </label>
            <label className="flex items-center gap-1.5">
              max cost $
              <input
                type="number"
                min="0"
                step="0.1"
                value={maxCost}
                onChange={(event) => setMaxCost(event.target.value)}
                className="w-24 rounded-md border border-line bg-panel-2 px-2 py-1 font-mono text-[12px] outline-none focus:border-accent/60"
                placeholder="none"
              />
            </label>
          </div>

          {preflightError && <ErrorBox message={preflightError} />}
          {preflight && (
            <div className="flex flex-wrap gap-2">
              <Metric label="Ready" value={preflight.ok ? 'yes' : 'no'} tone={preflight.ok ? 'good' : 'bad'} />
              <Metric label="Rows" value={preflight.expected_rows} />
              <Metric label="Tasks" value={preflight.tasks} />
              <Metric label="Models" value={preflight.selected_models.length} />
              <Metric label="Known cost" value={money(preflight.estimated_known_cost_usd)} />
            </div>
          )}
          {preflight?.errors?.map((message, index) => <ErrorBox key={index} message={message} />)}
          {preflight?.warnings?.map((message, index) => (
            <div key={index} className="rounded-md border border-warn/40 bg-warn/10 px-3 py-2 font-mono text-[12px] text-warn">
              {message}
            </div>
          ))}
          {launchError && <ErrorBox message={launchError} />}

          <div>
            <Button variant="primary" onClick={launch} disabled={launching || !preflight?.ok}>
              {launching ? 'Launching…' : 'Launch run'}
            </Button>
          </div>
        </div>
      </Card>

      {watched && (
        <Card title={`Watching ${watched.job_id}`}>
          <div className="flex flex-col gap-2">
            <div className="flex items-center gap-2">
              <Badge tone={watched.state === 'completed' ? 'good' : watched.state === 'failed' ? 'bad' : 'info'}>{watched.state}</Badge>
              <span className="font-mono text-[12px] text-ink-dim">run {watched.run_id}</span>
            </div>
            {watched.progress && (
              <>
                <ProgressBar fraction={watched.progress.fraction} />
                <div className="font-mono text-[12px] text-ink-dim">
                  {watched.progress.completed}/{watched.progress.expected} rows
                  {watched.progress.errors > 0 && <span className="text-bad"> · {watched.progress.errors} errors</span>}
                </div>
              </>
            )}
            {watched.error && <ErrorBox message={watched.error} />}
          </div>
        </Card>
      )}

      <Card title="Job history">
        {!jobs || jobs.length === 0 ? (
          <Empty message="No jobs yet." />
        ) : (
          <table className="data">
            <thead>
              <tr>
                <th>Job</th>
                <th>Run</th>
                <th>State</th>
                <th>Started</th>
                <th className="num">Rows</th>
                <th>Error</th>
              </tr>
            </thead>
            <tbody>
              {jobs.map((job) => (
                <tr key={job.job_id}>
                  <td className="font-mono text-[12px]">{job.job_id}</td>
                  <td className="font-mono text-[12px]">{job.run_id}</td>
                  <td>
                    <Badge tone={job.state === 'completed' ? 'good' : job.state === 'failed' ? 'bad' : 'info'}>{job.state}</Badge>
                  </td>
                  <td className="font-mono text-[12px] text-ink-dim">{shortDate(job.started_at_utc)}</td>
                  <td className="num">{job.expected_rows}</td>
                  <td className="max-w-64 truncate font-mono text-[11px] text-bad">{job.error ?? ''}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>
    </div>
  )
}
