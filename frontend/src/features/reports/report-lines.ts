import type { ReportLine } from '../../api/ledger-types.ts'

export interface MergedLine extends ReportLine {
  /** The amount in the comparison period; "0" if the account had none. */
  previous: string
}

/** The accounts of either period, by code, each with its amount in both. */
export function mergeLines(current: ReportLine[], previous: ReportLine[] = []): MergedLine[] {
  const merged = new Map<number, MergedLine>()
  for (const line of previous) {
    merged.set(line.account_id, { ...line, amount: '0', previous: line.amount })
  }
  for (const line of current) {
    merged.set(line.account_id, { ...line, previous: merged.get(line.account_id)?.previous ?? '0' })
  }
  return [...merged.values()].sort((a, b) => a.code.localeCompare(b.code))
}
