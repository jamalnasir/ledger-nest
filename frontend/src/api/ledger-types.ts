export type AccountType = 'asset' | 'liability' | 'equity' | 'income' | 'expense'

export const ACCOUNT_TYPES: { value: AccountType; label: string }[] = [
  { value: 'asset', label: 'Assets' },
  { value: 'liability', label: 'Liabilities' },
  { value: 'equity', label: 'Equity' },
  { value: 'income', label: 'Income' },
  { value: 'expense', label: 'Expenses' },
]

export interface LedgerAccount {
  id: number
  code: string
  name: string
  type: AccountType
  parent_id: number | null
  is_active: boolean
}

export type PeriodStatus = 'open' | 'closed' | 'locked'

export interface Period {
  id: number
  name: string
  start_date: string
  end_date: string
  status: PeriodStatus
}

export interface FiscalYear {
  id: number
  name: string
  start_date: string
  end_date: string
  periods: Period[]
}

export type EntryStatus = 'draft' | 'posted'

/** Amounts are decimal strings such as "1250.0000". */
export interface JournalLine {
  id: number
  line_no: number
  account_id: number
  account_code: string
  account_name: string
  description: string | null
  debit: string
  credit: string
}

export interface JournalEntrySummary {
  id: number
  number: number | null
  status: EntryStatus
  entry_date: string
  description: string
  reference: string | null
  total: string
  reverses_id: number | null
  reversed_by_id: number | null
  created_at: string
  posted_at: string | null
}

export interface JournalEntry extends JournalEntrySummary {
  lines: JournalLine[]
}

export interface JournalPage {
  items: JournalEntrySummary[]
  total: number
}

export interface TrialBalanceRow {
  account_id: number
  code: string
  name: string
  type: AccountType
  debit: string
  credit: string
}

export interface TrialBalance {
  as_of: string
  rows: TrialBalanceRow[]
  total_debit: string
  total_credit: string
}

export interface AccountTransaction {
  entry_id: number
  number: number
  entry_date: string
  description: string
  debit: string
  credit: string
  balance: string
}

export interface AccountLedger {
  account: LedgerAccount
  date_from: string | null
  date_to: string | null
  opening_balance: string
  transactions: AccountTransaction[]
  closing_balance: string
}
