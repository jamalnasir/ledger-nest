/** Today in the user's own time zone, as YYYY-MM-DD. */
export function todayIso(): string {
  const now = new Date()
  const pad = (value: number) => String(value).padStart(2, '0')
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`
}

/**
 * Shows a YYYY-MM-DD date in the user's format. The parts are read directly, because
 * `new Date('2027-01-01')` means midnight UTC, which is the day before in the Americas.
 */
export function formatDate(iso: string): string {
  const [year, month, day] = iso.split('-').map(Number)
  return new Date(year, month - 1, day).toLocaleDateString()
}

function toIso(value: Date): string {
  return value.toISOString().slice(0, 10)
}

/** The date `days` after a YYYY-MM-DD date (before it, if negative). */
export function addDays(iso: string, days: number): string {
  const [year, month, day] = iso.split('-').map(Number)
  return toIso(new Date(Date.UTC(year, month - 1, day + days)))
}

/** The same day `years` later. 29 February becomes 28 February in a year without one. */
export function addYears(iso: string, years: number): string {
  const [year, month, day] = iso.split('-').map(Number)
  const lastDay = new Date(Date.UTC(year + years, month, 0)).getUTCDate()
  return toIso(new Date(Date.UTC(year + years, month - 1, Math.min(day, lastDay))))
}

/** The number of days from one YYYY-MM-DD date to another. */
export function daysBetween(from: string, to: string): number {
  return Math.round((Date.parse(to) - Date.parse(from)) / 86_400_000)
}
