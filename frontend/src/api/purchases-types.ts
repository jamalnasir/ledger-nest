/** Amounts are decimal strings such as "1250.0000". */

export interface Vendor {
  id: number
  name: string
  email: string | null
  phone: string | null
  address: string | null
  tax_number: string | null
  /** Two-letter country code. */
  country: string | null
  payment_terms_days: number
  is_active: boolean
  /** What you still owe the vendor on posted bills. */
  balance: string
}

/** How a tax rate is treated. The same five cover VAT, GST and sales tax anywhere. */
export type TaxKind = 'standard' | 'zero' | 'exempt' | 'out_of_scope' | 'reverse_charge'

export interface PurchaseSettings {
  payable_account_id: number | null
}

export type BillStatus = 'draft' | 'posted' | 'void'
/** A vendor credit is a bill the other way round: it reduces what you owe the vendor. */
export type BillKind = 'bill' | 'vendor_credit'

export interface BillLine {
  id: number
  line_no: number
  description: string
  quantity: string
  unit_price: string
  account_id: number
  tax_rate_id: number | null
  /** The product or service the line was filled in from. */
  item_id: number | null
  /** Where a stock item on the line is taken from or put; `null` is the default warehouse. */
  warehouse_id: number | null
  tax_percent: string
  amount: string
  tax_amount: string
  /** Tax you account for yourself on a reverse-charge line; not in the total. */
  reverse_tax_amount: string
}

export interface BillSummary {
  id: number
  kind: BillKind
  number: number | null
  status: BillStatus
  vendor_id: number
  vendor_name: string
  bill_date: string
  due_date: string
  reference: string | null
  branch_id: number | null
  department_id: number | null
  /** The project the document belongs to, if any. */
  project_id: number | null
  /** The unit prices on the lines already contain the tax. */
  prices_include_tax: boolean
  /** Tax owed under the reverse charge. The vendor is not paid it. */
  reverse_tax_total: string
  subtotal: string
  tax_total: string
  total: string
  /** `null`: the company's own currency. Otherwise every amount here is in this one. */
  currency: string | null
  /** What one unit of that currency was worth in the company's. */
  exchange_rate: string | null
  /** The total in the company's currency. */
  base_total: string
  amount_paid: string
  /** On a bill: vendor credits applied to it. On a vendor credit: how much is applied. */
  amount_credited: string
  /** On a bill: what is still owed. On a vendor credit: the credit not yet applied. */
  balance: string
}

export interface BillPayment {
  payment_id: number
  number: number
  payment_date: string
  amount: string
}

/** On a bill: a vendor credit applied to it. On a vendor credit: a bill it settles. */
export interface BillCredit {
  bill_id: number
  number: number | null
  allocated_on: string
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
  credits: BillCredit[]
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
  /** `null`: the company's own currency. Otherwise every amount here is in this one. */
  currency: string | null
  /** What one unit of that currency was worth in the company's. */
  exchange_rate: string | null
  /** The part not put against any bill: credit with the vendor (a prepayment). */
  unallocated: string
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

export interface VendorStatementLine {
  line_date: string
  kind: 'bill' | 'vendor_credit' | 'payment'
  document_id: number
  number: number
  reference: string | null
  /** Positive adds to what the vendor owes; negative takes away. */
  amount: string
  balance: string
}

export interface VendorStatement {
  vendor_id: number
  vendor_name: string
  date_from: string
  date_to: string
  opening_balance: string
  lines: VendorStatementLine[]
  closing_balance: string
}

export interface AgedRow {
  vendor_id: number
  vendor_name: string
  current: string
  days_1_30: string
  days_31_60: string
  days_61_90: string
  over_90: string
  /** Credit not yet applied to a bill. It reduces the total. */
  credit: string
  total: string
}

export interface AgedPayables {
  as_of: string
  rows: AgedRow[]
  totals: AgedRow
}
