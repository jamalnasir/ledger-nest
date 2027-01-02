export interface Consolidation {
  date_from: string
  date_to: string
  currency: string
  companies: { id: number; name: string; currency: string; rate: string; profit: string }[]
  rows: {
    code: string
    name: string
    type: 'asset' | 'liability' | 'equity' | 'income' | 'expense'
    amounts: string[]
    total: string
    /** Between companies of the group: shown, but left out of every total. */
    eliminated: boolean
  }[]
  totals: Record<string, string>
  profit: string
  /** What the accounts between companies fail to cancel by. */
  elimination_difference: string
}

export interface Forecast {
  as_of: string
  opening_cash: string
  weeks: { week_start: string; inflow: string; outflow: string; balance: string }[]
  lowest_balance: string
  lowest_week: string
  receivables: string
  payables: string
  loan_payments: string
}

export interface LatePayer {
  customer_id: number
  customer_name: string
  average_days_late: number
  payments_counted: number
  open: string
  overdue: string
  rating: 'on_time' | 'late' | 'very_late'
}

export interface Anomaly {
  kind: string
  detail: string
  entry_id: number | null
  entry_number: number | null
  entry_date: string
  amount: string
  source_type: string | null
  source_id: number | null
}

export interface RevenueSchedule {
  id: number
  invoice_id: number
  invoice_number: string
  customer_name: string
  description: string
  amount: string
  start_date: string
  months: number
  status: 'active' | 'done' | 'cancelled'
  recognised: string
  deferred: string
  recognised_through: string | null
}

export interface Client {
  organisation_id: number
  organisation_name: string
  role: string
  companies: number
  currency: string
  cash: string
  receivables_overdue: string
  payables_overdue: string
  drafts: number
  unmatched_bank_lines: number
  pending_approvals: number
  last_entry_date: string | null
}
