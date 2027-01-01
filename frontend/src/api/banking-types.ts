/** Amounts are decimal strings. On statements, positive is money in and negative money out. */

export interface BankAccount {
  id: number
  name: string
  account_id: number
  account_code: string
  account_name: string
  bank_name: string | null
  account_number: string | null
  is_active: boolean
  ledger_balance: string
  statement_balance: string
  unmatched_lines: number
  /** Statement lines on or before this date are locked. */
  reconciled_to: string | null
}

export interface MatchedEntry {
  journal_line_id: number
  entry_id: number
  entry_number: number | null
  entry_date: string
  description: string
}

export interface StatementLine {
  id: number
  line_date: string
  description: string
  reference: string | null
  amount: string
  locked: boolean
  match: MatchedEntry | null
}

export interface StatementPage {
  items: StatementLine[]
  total: number
}

export interface StatementImport {
  imported: number
  duplicates: number
  locked: number
}

export interface LedgerItem {
  journal_line_id: number
  entry_id: number
  entry_number: number | null
  entry_date: string
  description: string
  amount: string
}

export interface ReconciliationReport {
  as_of: string
  statement_balance: string
  ledger_balance: string
  outstanding: LedgerItem[]
  outstanding_total: string
  not_in_ledger: StatementLine[]
  not_in_ledger_total: string
  unmatched_count: number
}

export interface Reconciliation {
  id: number
  statement_date: string
  statement_balance: string
  ledger_balance: string
  outstanding_total: string
  finished_at: string
}
