import type { Role } from './types.ts'

export interface ApprovalRule {
  kind: string
  label: string
  min_amount: string
  approver_role: Role
  is_active: boolean
}

export interface ApprovalRequest {
  id: number
  kind: string
  label: string
  document_id: number
  amount: string
  summary: string
  status: 'pending' | 'approved' | 'rejected'
  note: string | null
  requested_by: string | null
  requested_at: string
  decided_by: string | null
  decision_note: string | null
  /** Whether the person signed in may approve or reject it. */
  can_decide: boolean
}

export interface ApprovalStatus {
  required: boolean
  approver_role: Role | null
  request: ApprovalRequest | null
  approved: boolean
}

export interface AutomationRule {
  id: number
  name: string
  kind: 'invoice_reminder' | 'recurring_invoice'
  is_active: boolean
  config: Record<string, string | number | boolean | null>
  last_run_at: string | null
  last_result: string | null
}

export interface PortalLink {
  id: number
  party_kind: 'customer' | 'vendor'
  party_id: number
  party_name: string
  created_at: string
  expires_at: string | null
  last_used_at: string | null
  /** Only on the link just made: its address, which is not kept. */
  url?: string
}

export interface PortalDocument {
  id: number
  kind: string
  number: string
  document_date: string
  due_date: string
  currency: string
  total: string
  balance: string
  reference: string | null
}

export interface Portal {
  party_kind: 'customer' | 'vendor'
  party_name: string
  company_name: string
  documents: PortalDocument[]
  can_pay: boolean
}

export interface GatewaySettings {
  provider: string | null
  is_enabled: boolean
  deposit_account_id: number | null
  has_secret_key: boolean
  has_webhook_secret: boolean
  webhook_url: string
  providers: Record<string, string>
}
