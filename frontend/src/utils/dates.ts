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
