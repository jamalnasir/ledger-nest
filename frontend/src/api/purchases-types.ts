/** Amounts are decimal strings such as "1250.0000". */

export interface Vendor {
  id: number
  name: string
  email: string | null
  phone: string | null
  address: string | null
  tax_number: string | null
  payment_terms_days: number
  is_active: boolean
  /** What the vendor still owes on posted bills. */
  balance: string
}

export interface PurchaseSettings {
  payable_account_id: number | null
}

export type BillStatus = 'draft' | 'posted' | 'void'

export interface BillLine {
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

export interface BillSummary {
  id: number
  number: number | null
  status: BillStatus
  vendor_id: number
  vendor_name: string
  bill_date: string
  due_date: string
  reference: string | null
  subtotal: string
  tax_total: string
  total: string
  amount_paid: string
  /** What is still owed; zero for a draft or a void bill. */
  balance: string
}

export interface BillPayment {
  payment_id: number
  number: number
  payment_date: string
  amount: string
}

export interface Bill extends BillSummary {
  notes: string | null
  journal_entry_id: number | null
  created_at: string
  posted_at: string | null
  voided_at: string | null
  lines: BillLine[]
  payments: BillPayment[]
}

export interface BillPage {
  items: BillSummary[]
  total: number
}

export type PaymentStatus = 'posted' | 'void'

export interface PaymentSummary {
  id: number
  number: number
  status: PaymentStatus
  vendor_id: number
  vendor_name: string
  payment_date: string
  amount: string
  reference: string | null
}

export interface Payment extends PaymentSummary {
  payment_account_id: number
  payment_account_name: string
  notes: string | null
  journal_entry_id: number | null
  created_at: string
  voided_at: string | null
  allocations: { bill_id: number; bill_number: number | null; amount: string }[]
}

export interface PaymentPage {
  items: PaymentSummary[]
  total: number
}

export interface AgedRow {
  vendor_id: number
  vendor_name: string
  current: string
  days_1_30: string
  days_31_60: string
  days_61_90: string
  over_90: string
  total: string
}

export interface AgedPayables {
  as_of: string
  rows: AgedRow[]
  totals: AgedRow
}
