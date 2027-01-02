export type DepreciationMethod = 'straight_line' | 'declining_balance'

/** Something the company keeps and uses for years, and how its cost is written off. */
export interface FixedAsset {
  id: number
  code: string
  name: string
  description: string | null
  acquired_on: string
  cost: string
  salvage_value: string
  method: DepreciationMethod
  useful_life_months: number | null
  annual_rate: string | null
  depreciation_start: string
  asset_account_id: number
  accumulated_account_id: number
  expense_account_id: number
  accumulated_depreciation: string
  /** The cost less what has been written off. */
  book_value: string
  depreciated_through: string | null
  status: 'active' | 'disposed'
  disposed_on: string | null
  disposal_proceeds: string | null
  disposal_entry_id: number | null
  /** Depreciation has been posted, so only the name and description can change. */
  is_locked: boolean
}

export interface AssetRegister {
  assets: FixedAsset[]
  total_cost: string
  total_accumulated: string
  total_book_value: string
}

export interface RunLine {
  asset_id: number
  code: string
  name: string
  amount: string
}

export interface RunPreview {
  period_end: string
  lines: RunLine[]
  total: string
}

export interface DepreciationRun {
  id: number
  number: number
  status: 'posted' | 'void'
  period_end: string
  total: string
  journal_entry_id: number | null
}

export interface Exposure {
  currency: string
  receivable: string
  payable: string
  /** The two together as they stand in the books, in the company's currency. */
  booked: string
  last_rate: string | null
}

export interface Revaluation {
  id: number
  number: number
  status: 'posted' | 'void'
  as_of: string
  rates: Record<string, string>
  /** The gain (positive) or loss (negative). */
  result: string
  journal_entry_id: number | null
  reversal_entry_id: number | null
}
