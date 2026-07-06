import { useCallback, useEffect, useRef, useState } from 'react'

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

export async function apiGet<T>(path: string): Promise<T> {
  const response = await fetch(path)
  if (!response.ok) {
    const body = await response.text()
    throw new ApiError(response.status, body || response.statusText)
  }
  return response.json() as Promise<T>
}

export async function apiPost<T>(path: string, body: unknown): Promise<T> {
  const response = await fetch(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
  if (!response.ok) {
    const text = await response.text()
    throw new ApiError(response.status, text || response.statusText)
  }
  return response.json() as Promise<T>
}

export interface ApiState<T> {
  data: T | null
  error: string | null
  loading: boolean
  reload: () => void
}

/** Fetch on mount (and when `path` changes). Pass null to skip. */
export function useApi<T>(path: string | null, pollMs?: number): ApiState<T> {
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState<boolean>(path !== null)
  const [tick, setTick] = useState(0)
  const alive = useRef(true)

  useEffect(() => {
    alive.current = true
    if (path === null) {
      setData(null)
      setLoading(false)
      return
    }
    setLoading(true)
    apiGet<T>(path)
      .then((result) => {
        if (alive.current) {
          setData(result)
          setError(null)
        }
      })
      .catch((exc: Error) => {
        if (alive.current) setError(exc.message)
      })
      .finally(() => {
        if (alive.current) setLoading(false)
      })
    let timer: number | undefined
    if (pollMs) {
      timer = window.setInterval(() => setTick((t) => t + 1), pollMs)
    }
    return () => {
      alive.current = false
      if (timer) window.clearInterval(timer)
    }
  }, [path, tick, pollMs])

  const reload = useCallback(() => setTick((t) => t + 1), [])
  return { data, error, loading, reload }
}

export function runFileUrl(runId: string, relativePath: string): string {
  const clean = relativePath.replace(/\\/g, '/')
  // Artifact paths in the store are like "runs/<id>/artifacts/x.html" or absolute.
  const marker = `${runId}/`
  const index = clean.lastIndexOf(marker)
  const rel = index >= 0 ? clean.slice(index + marker.length) : clean
  return `/api/runs/${encodeURIComponent(runId)}/files/${rel}`
}
