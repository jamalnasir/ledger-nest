import type { InvoiceLine } from './sales-types.ts'

/** "invoiced" once an invoice was made from it; "expired" when its last day passed unanswered. */
export type QuotationStatus = 'draft' | 'sent' | 'accepted' | 'declined' | 'invoiced' | 'expired'

export interface QuotationSummary {
  id: number
  number: number | null
  status: QuotationStatus
  customer_id: number
  customer_name: string
  quotation_date: string
  /** The last day the prices hold. */
  valid_until: string | null
  reference: string | null
  prices_include_tax: boolean
  subtotal: string
  tax_total: string
  total: string
  invoice_id: number | null
}

export interface Quotation extends QuotationSummary {
  notes: string | null
  created_at: string
  sent_at: string | null
  lines: InvoiceLine[]
}

export interface QuotationPage {
  items: QuotationSummary[]
  total: number
}
