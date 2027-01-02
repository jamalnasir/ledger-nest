export interface BudgetSummary {
  id: number
  name: string
  fiscal_year_id: number
  fiscal_year_name: string
  notes: string | null
  total_income: string
  total_expenses: string
}

export interface Budget extends BudgetSummary {
  periods: { id: number; name: string; start_date: string; end_date: string }[]
  /** For each account, one amount for each period of the year. */
  lines: { account_id: number; amounts: string[] }[]
}

export interface BudgetReport {
  budget_id: number
  budget_name: string
  date_from: string
  date_to: string
  rows: {
    account_id: number
    code: string
    name: string
    type: 'income' | 'expense'
    budget: string
    actual: string
    /** Actual less budget. */
    difference: string
  }[]
  income_budget: string
  income_actual: string
  expense_budget: string
  expense_actual: string
  profit_budget: string
  profit_actual: string
}

export interface Instalment {
  instalment: number
  due_date: string
  payment: string
  principal: string
  interest: string
  balance: string
  paid_on: string | null
  payment_id: number | null
  journal_entry_id: number | null
}

export interface LoanSummary {
  id: number
  name: string
  lender: string | null
  principal: string
  annual_rate: string
  term_months: number
  start_date: string
  receipt_entry_id: number | null
  outstanding: string
  paid_instalments: number
  next_due: string | null
}

export interface Loan extends LoanSummary {
  schedule: Instalment[]
  total_interest: string
}

export interface Project {
  id: number
  code: string
  name: string
  customer_id: number | null
  customer_name: string | null
  status: 'active' | 'closed'
  hourly_rate: string | null
  budget: string | null
  notes: string | null
  /** From posted documents that name the project, without tax. */
  income: string
  costs: string
  profit: string
  hours: string
  unbilled_hours: string
  unbilled_amount: string
}

export interface TimeEntry {
  id: number
  project_id: number
  entry_date: string
  person: string
  hours: string
  description: string | null
  billable: boolean
  rate: string
  amount: string
  /** The invoice it is on, once billed. */
  invoice_id: number | null
}

export interface PayrollLine {
  id: number
  line_no: number
  employee_code: string | null
  employee_name: string
  gross: string
  deductions: string
  employer_cost: string
  net: string
}

export interface PayrollSummary {
  id: number
  number: number | null
  status: 'draft' | 'posted' | 'void'
  period_start: string
  period_end: string
  pay_date: string
  source: string
  external_id: string | null
  employees: number
  gross: string
  deductions: string
  employer_cost: string
  net: string
}

export interface PayrollRun extends PayrollSummary {
  notes: string | null
  journal_entry_id: number | null
  lines: PayrollLine[]
}
