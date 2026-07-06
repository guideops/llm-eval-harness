import { useOutletContext } from 'react-router-dom'

export function useRunId(): string | null {
  const context = useOutletContext<{ runId: string | null }>()
  return context?.runId ?? null
}
