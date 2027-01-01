import type { BillLine } from './purchases-types.ts'

export type OrderStatus = 'draft' | 'approved' | 'billed' | 'cancelled'

export interface PurchaseOrderSummary {
  id: number
  number: number | null
  /** "billed" once a bill has been made from the order. */
  status: OrderStatus
  vendor_id: number
  vendor_name: string
  order_date: string
  expected_date: string | null
  reference: string | null
  subtotal: string
  tax_total: string
  total: string
  bill_id: number | null
}

export interface PurchaseOrder extends PurchaseOrderSummary {
  notes: string | null
  created_at: string
  approved_at: string | null
  lines: BillLine[]
}

export interface PurchaseOrderPage {
  items: PurchaseOrderSummary[]
  total: number
}
