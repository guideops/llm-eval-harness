export function money(value: number | null | undefined): string {
  if (value === null || value === undefined) return 'n/a'
  return `$${value.toFixed(6)}`
}

export function pct(value: number | null | undefined, digits = 0): string {
  if (value === null || value === undefined) return 'n/a'
  return `${(value * 100).toFixed(digits)}%`
}

export function num(value: number | null | undefined, digits = 3): string {
  if (value === null || value === undefined) return 'n/a'
  return value.toFixed(digits)
}

export function signed(value: number | null | undefined, digits = 3): string {
  if (value === null || value === undefined) return 'n/a'
  return `${value >= 0 ? '+' : ''}${value.toFixed(digits)}`
}

export function shortDate(iso: string | null | undefined): string {
  if (!iso) return ''
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  return d.toISOString().slice(0, 16).replace('T', ' ')
}

export function gradeColor(grade: string): string {
  switch (grade) {
    case 'A':
      return 'text-good'
    case 'B':
      return 'text-good/80'
    case 'C':
      return 'text-warn'
    case 'D':
      return 'text-warn/80'
    default:
      return 'text-bad'
  }
}
