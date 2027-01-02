export type CostingMethod = 'average' | 'fifo'

export interface InventorySettings {
  costing_method: CostingMethod
  /** The asset account that holds the value of stock; `null` until one is chosen. */
  inventory_account_id: number | null
  cogs_account_id: number | null
  /** Stock has moved, so the method and the inventory account can no longer change. */
  method_locked: boolean
}

export interface Warehouse {
  id: number
  code: string
  name: string
  address: string | null
  is_default: boolean
  is_active: boolean
}

export interface StockRow {
  item_id: number
  code: string
  name: string
  unit: string | null
  quantity: string
  value: string
  average_cost: string
  reorder_level: string | null
  is_low: boolean
  warehouses: { warehouse_id: number; quantity: string; value: string }[]
}

export interface StockReport {
  as_of: string
  rows: StockRow[]
  total_value: string
  /** The balance of the inventory account on that day; `null` for one warehouse. */
  ledger_value: string | null
}

export interface Movement {
  id: number
  movement_date: string
  warehouse_id: number
  /** Positive came in, negative went out. */
  quantity: string
  value: string
  balance_quantity: string
  balance_value: string
  source_type: string
  source_id: number
  description: string | null
  is_undo: boolean
}

export interface MovementPage {
  items: Movement[]
  total: number
}

export type StockDocumentStatus = 'posted' | 'void'

export interface StockLine {
  id: number
  line_no: number
  item_id: number
  item_code: string
  item_name: string
  quantity: string
  value: string
}

export interface AdjustmentSummary {
  id: number
  number: number
  status: StockDocumentStatus
  adjustment_date: string
  warehouse_id: number
  warehouse_name: string
  account_id: number
  reason: string | null
  /** What was added less what was taken away. */
  value: string
}

export interface Adjustment extends AdjustmentSummary {
  journal_entry_id: number | null
  created_at: string
  voided_at: string | null
  lines: StockLine[]
}

export interface TransferSummary {
  id: number
  number: number
  status: StockDocumentStatus
  transfer_date: string
  from_warehouse_id: number
  from_warehouse_name: string
  to_warehouse_id: number
  to_warehouse_name: string
  notes: string | null
  value: string
}

export interface Transfer extends TransferSummary {
  created_at: string
  voided_at: string | null
  lines: StockLine[]
}

export interface Page<T> {
  items: T[]
  total: number
}
