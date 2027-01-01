/** Amounts are decimal strings such as "1250.0000". */

export interface Customer {
  id: number
  name: string
  email: string | null
  phone: string | null
  address: string | null
  tax_number: string | null
  payment_terms_days: number
  is_active: boolean
  /** What the customer still owes on posted invoices. */
  balance: string
}

export interface TaxRate {
  id: number
  name: string
  /** A percentage, such as "10.0000". */
  rate: string
  account_id: number
  is_active: boolean
}

export interface SalesSettings {
  receivable_account_id: number | null
}

export type InvoiceStatus = 'draft' | 'posted' | 'void'

export interface InvoiceLine {
  id: number
  line_no: number
  description: string
  quantity: string
  unit_price: string
  account_id: number
  tax_rate_id: number | null
  tax_percent: string
  amount: string
  tax_amount: string
}

export interface InvoiceSummary {
  id: number
  number: number | null
  status: InvoiceStatus
  customer_id: number
  customer_name: string
  invoice_date: string
  due_date: string
  reference: string | null
  subtotal: string
  tax_total: string
  total: string
  amount_paid: string
  /** What is still owed; zero for a draft or a void invoice. */
  balance: string
}

export interface InvoicePayment {
  payment_id: number
  number: number
  payment_date: string
  amount: string
}

export interface Invoice extends InvoiceSummary {
  notes: string | null
  journal_entry_id: number | null
  created_at: string
  posted_at: string | null
  voided_at: string | null
  lines: InvoiceLine[]
  payments: InvoicePayment[]
}

export interface InvoicePage {
  items: InvoiceSummary[]
  total: number
}

export type PaymentStatus = 'posted' | 'void'

export interface PaymentSummary {
  id: number
  number: number
  status: PaymentStatus
  customer_id: number
  customer_name: string
  payment_date: string
  amount: string
  reference: string | null
}

export interface Payment extends PaymentSummary {
  deposit_account_id: number
  deposit_account_name: string
  notes: string | null
  journal_entry_id: number | null
  created_at: string
  voided_at: string | null
  allocations: { invoice_id: number; invoice_number: number | null; amount: string }[]
}

export interface PaymentPage {
  items: PaymentSummary[]
  total: number
}

export interface AgedRow {
  customer_id: number
  customer_name: string
  current: string
  days_1_30: string
  days_31_60: string
  days_61_90: string
  over_90: string
  total: string
}

export interface AgedReceivables {
  as_of: string
  rows: AgedRow[]
  totals: AgedRow
}
