import type { ReactNode } from 'react'

export function Card({ title, actions, children, className = '' }: { title?: ReactNode; actions?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={`rounded-lg border border-line bg-panel ${className}`}>
      {(title || actions) && (
        <header className="flex items-center justify-between gap-3 border-b border-line px-4 py-2.5">
          <h2 className="text-[11px] font-semibold uppercase tracking-[0.08em] text-ink-dim">{title}</h2>
          {actions}
        </header>
      )}
      <div className="p-4">{children}</div>
    </section>
  )
}

export function Metric({ label, value, tone }: { label: string; value: ReactNode; tone?: 'good' | 'bad' | 'warn' }) {
  const toneClass = tone === 'good' ? 'text-good' : tone === 'bad' ? 'text-bad' : tone === 'warn' ? 'text-warn' : 'text-ink'
  return (
    <div className="min-w-28 rounded-md border border-line bg-panel-2 px-3 py-2">
      <div className="text-[10px] font-semibold uppercase tracking-[0.08em] text-ink-faint">{label}</div>
      <div className={`mt-0.5 font-mono text-sm ${toneClass}`}>{value}</div>
    </div>
  )
}

export function Badge({ children, tone = 'dim' }: { children: ReactNode; tone?: 'good' | 'bad' | 'warn' | 'info' | 'dim' }) {
  const tones: Record<string, string> = {
    good: 'bg-good/15 text-good border-good/30',
    bad: 'bg-bad/15 text-bad border-bad/30',
    warn: 'bg-warn/15 text-warn border-warn/30',
    info: 'bg-info/15 text-info border-info/30',
    dim: 'bg-panel-2 text-ink-dim border-line',
  }
  return (
    <span className={`inline-flex items-center rounded border px-1.5 py-0.5 font-mono text-[11px] leading-none ${tones[tone]}`}>
      {children}
    </span>
  )
}

export function Button({
  children,
  onClick,
  disabled,
  variant = 'default',
  type = 'button',
}: {
  children: ReactNode
  onClick?: () => void
  disabled?: boolean
  variant?: 'default' | 'primary' | 'danger'
  type?: 'button' | 'submit'
}) {
  const variants: Record<string, string> = {
    default: 'border-line bg-panel-2 text-ink hover:border-ink-faint',
    primary: 'border-accent/50 bg-accent/15 text-accent hover:bg-accent/25',
    danger: 'border-bad/50 bg-bad/10 text-bad hover:bg-bad/20',
  }
  return (
    <button
      type={type}
      onClick={onClick}
      disabled={disabled}
      className={`rounded-md border px-3 py-1.5 text-[13px] font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-40 ${variants[variant]}`}
    >
      {children}
    </button>
  )
}

export function Select({
  value,
  onChange,
  options,
  className = '',
}: {
  value: string
  onChange: (value: string) => void
  options: { value: string; label: string }[]
  className?: string
}) {
  return (
    <select
      value={value}
      onChange={(event) => onChange(event.target.value)}
      className={`rounded-md border border-line bg-panel-2 px-2.5 py-1.5 text-[13px] text-ink outline-none focus:border-accent/60 ${className}`}
    >
      {options.map((option) => (
        <option key={option.value} value={option.value}>
          {option.label}
        </option>
      ))}
    </select>
  )
}

export function Spinner({ label = 'Loading…' }: { label?: string }) {
  return (
    <div className="flex items-center gap-2 py-8 text-ink-dim">
      <span className="size-3.5 animate-spin rounded-full border-2 border-line border-t-accent" />
      <span className="text-[13px]">{label}</span>
    </div>
  )
}

export function ErrorBox({ message }: { message: string }) {
  return (
    <div className="rounded-md border border-bad/40 bg-bad/10 px-3 py-2 font-mono text-[12px] text-bad">
      {message}
    </div>
  )
}

export function Empty({ message }: { message: string }) {
  return <div className="py-8 text-center text-[13px] text-ink-faint">{message}</div>
}

export function ProgressBar({ fraction }: { fraction: number }) {
  const clamped = Math.max(0, Math.min(1, fraction))
  return (
    <div className="h-2 w-full overflow-hidden rounded-full bg-panel-2">
      <div className="h-full rounded-full bg-accent transition-all" style={{ width: `${clamped * 100}%` }} />
    </div>
  )
}

export function ScoreText({ score }: { score: number }) {
  const tone = score >= 0.8 ? 'text-good' : score >= 0.5 ? 'text-warn' : 'text-bad'
  return <span className={`font-mono ${tone}`}>{score.toFixed(2)}</span>
}
