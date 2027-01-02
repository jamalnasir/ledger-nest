export type ItemKind = 'service' | 'product'

/** A product or service, with what a line for it is usually filled in with. */
export interface Item {
  id: number
  code: string
  name: string
  /** What is printed on the line; `null` means the name. */
  description: string | null
  kind: ItemKind
  /** What one is: hour, piece, kg. */
  unit: string | null
  sale_price: string | null
  purchase_price: string | null
  income_account_id: number | null
  expense_account_id: number | null
  sale_tax_rate_id: number | null
  purchase_tax_rate_id: number | null
  is_active: boolean
  /** Products only: stock is counted, and its cost is posted when it is sold. */
  track_stock: boolean
  /** Stock at or below this is reported as low. */
  reorder_level: string | null
  /** In all warehouses together; `null` for an item whose stock is not tracked. */
  quantity_on_hand: string | null
}

export interface ItemReportRow {
  /** `null`: lines with no item. */
  item_id: number | null
  code: string
  name: string
  quantity_sold: string
  sales: string
  quantity_bought: string
  purchases: string
}

export interface ItemReport {
  date_from: string
  date_to: string
  rows: ItemReportRow[]
  total_sales: string
  total_purchases: string
}
