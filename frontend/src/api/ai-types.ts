export interface AiStatus {
  /** A provider is connected: the company's own, or the server's. */
  configured: boolean
  /** An admin has allowed AI features for the company being worked in. */
  enabled: boolean
  provider: string | null
  model: string | null
}

export interface AiProviderInfo {
  name: string
  label: string
  /** The model used when none is named; `null` means one has to be named. */
  default_model: string | null
  /** Whether it can read PDFs and pictures. */
  reads_files: boolean
}

export interface AiConnection {
  source: 'company' | 'server' | 'none'
  provider: string | null
  model: string | null
  /** The last characters of the company's key. The key itself is never sent back. */
  api_key_hint: string | null
  providers: AiProviderInfo[]
}

export interface ProposedLine {
  description: string
  quantity: string
  unit_price: string
  account_id: number | null
  tax_rate_id: number | null
}

export interface PossibleDuplicate {
  kind: 'bill' | 'expense'
  id: number
  label: string
  reason: string
}

/** What was read from a document. Nothing is saved until a person saves the draft. */
export interface DocumentProposal {
  run_id: number
  suggested_kind: 'bill' | 'expense'
  vendor_id: number | null
  vendor_name: string | null
  document_number: string | null
  document_date: string | null
  due_date: string | null
  prices_include_tax: boolean
  lines: ProposedLine[]
  total: string | null
  warnings: string[]
  possible_duplicates: PossibleDuplicate[]
}

export interface AccountSuggestion {
  index: number
  account_id: number | null
  reason: string
}

export interface BankSuggestion {
  run_id: number
  action: 'match' | 'new_entry' | 'none'
  journal_line_id: number | null
  account_id: number | null
  reason: string
}

export interface AiRun {
  id: number
  task: string
  status: 'ok' | 'refused' | 'failed'
  provider: string
  model: string
  user_email: string | null
  subject: string | null
  error: string | null
  input_tokens: number
  output_tokens: number
  created_at: string
}
