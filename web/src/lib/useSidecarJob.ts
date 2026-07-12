import { useEffect, useRef, useState } from 'react'
import { apiGet, apiPost } from '@/lib/api'
import type { Job } from '@/lib/types'

/** Launch a background sidecar job (vlm-judge / interactions / pairwise) and poll it to completion. */
export function useSidecarJob(onDone: () => void) {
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
