/** Amounts are decimal strings such as "1250.0000". */

export interface Customer {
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
  /** What the customer still owes on posted invoices. */
  balance: string
}

/** How a tax rate is treated. The same five cover VAT, GST and sales tax anywhere. */
export type TaxKind = 'standard' | 'zero' | 'exempt' | 'out_of_scope' | 'reverse_charge'

export interface TaxRate {
  id: number
  name: string
  /** A percentage, such as "10.0000". For a group: the sum of its components. */
  rate: string
  kind: TaxKind
  /** Where tax collected goes. */
  account_id: number
  /** Where tax paid on purchases goes; `null` is the same account. */
  purchase_account_id: number | null
  /** The share of tax on purchases that can be claimed back. */
  recoverable_percent: string
  /** Other rates this one is made of; empty for a single tax. */
  component_ids: number[]
  /** Used on a document: its percentage, kind and components are then fixed. */
  in_use: boolean
  is_active: boolean
}

export interface SalesSettings {
  receivable_account_id: number | null
}

export type InvoiceStatus = 'draft' | 'posted' | 'void'
/** A credit note is an invoice the other way round: it reduces what the customer owes. */
export type InvoiceKind = 'invoice' | 'credit_note'

export interface InvoiceLine {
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
}

export interface InvoiceSummary {
  id: number
  kind: InvoiceKind
  number: number | null
  status: InvoiceStatus
  customer_id: number
  customer_name: string
  invoice_date: string
  due_date: string
  reference: string | null
  branch_id: number | null
  department_id: number | null
  /** The project the document belongs to, if any. */
  project_id: number | null
  /** The unit prices on the lines already contain the tax. */
  prices_include_tax: boolean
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
  /** On an invoice: credit notes applied to it. On a credit note: how much is applied. */
  amount_credited: string
  /** On an invoice: what is still owed. On a credit note: the credit not yet applied. */
  balance: string
}

export interface InvoicePayment {
  payment_id: number
  number: number
  payment_date: string
  amount: string
}

/** On an invoice: a credit note applied to it. On a credit note: an invoice it settles. */
export interface InvoiceCredit {
  invoice_id: number
  number: number | null
  allocated_on: string
  amount: string
}

export interface Invoice extends InvoiceSummary {
  notes: string | null
  journal_entry_id: number | null
  created_at: string
  posted_at: string | null
  voided_at: string | null
  /** When it was last emailed to the customer. */
  sent_at: string | null
  lines: InvoiceLine[]
  payments: InvoicePayment[]
  credits: InvoiceCredit[]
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
  /** `null`: the company's own currency. Otherwise every amount here is in this one. */
  currency: string | null
  /** What one unit of that currency was worth in the company's. */
  exchange_rate: string | null
  /** The part not put against any invoice: credit on the customer's account. */
  unallocated: string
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

export interface CustomerStatementLine {
  line_date: string
  kind: 'invoice' | 'credit_note' | 'payment'
  document_id: number
  number: number
  reference: string | null
  /** Positive adds to what the customer owes; negative takes away. */
  amount: string
  balance: string
}

export interface CustomerStatement {
  customer_id: number
  customer_name: string
  /** The currency of every amount, and the currencies the customer has documents in. */
  currency: string
  currencies: string[]
  date_from: string
  date_to: string
  opening_balance: string
  lines: CustomerStatementLine[]
  closing_balance: string
}

export interface AgedRow {
  customer_id: number
  customer_name: string
  current: string
  days_1_30: string
  days_31_60: string
  days_61_90: string
  over_90: string
  /** Credit not yet applied to an invoice. It reduces the total. */
  credit: string
  total: string
}

export interface AgedReceivables {
  as_of: string
  rows: AgedRow[]
  totals: AgedRow
}
