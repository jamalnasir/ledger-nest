export type ExpenseStatus = 'posted' | 'void'

export interface ExpenseLine {
  id: number
  line_no: number
  description: string
  account_id: number
  tax_rate_id: number | null
  tax_percent: string
  /** Without tax, whichever way it was typed. */
  amount: string
  tax_amount: string
  reverse_tax_amount: string
}

/** Something paid for on the spot, from a bank, cash or card account. */
export interface ExpenseSummary {
  id: number
  number: number
  status: ExpenseStatus
  expense_date: string
  paid_from_account_id: number
  paid_from_account_name: string
  vendor_id: number | null
  /** The vendor's name, or the name typed in. */
  payee: string | null
  reference: string | null
  subtotal: string
  tax_total: string
  /** What left the account. */
  total: string
}

export interface Expense extends ExpenseSummary {
  notes: string | null
  branch_id: number | null
  department_id: number | null
  /** The project the document belongs to, if any. */
  project_id: number | null
  prices_include_tax: boolean
  reverse_tax_total: string
  journal_entry_id: number | null
  created_at: string
  voided_at: string | null
  lines: ExpenseLine[]
}

export interface ExpensePage {
  items: ExpenseSummary[]
  total: number
}
