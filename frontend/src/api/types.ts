export type Role = 'owner' | 'admin' | 'accountant' | 'clerk' | 'viewer'

/** Roles from most to least powerful. */
export const ROLES: Role[] = ['owner', 'admin', 'accountant', 'clerk', 'viewer']

export function roleAtLeast(role: Role, minimum: Role): boolean {
  return ROLES.indexOf(role) <= ROLES.indexOf(minimum)
}

export interface User {
  id: number
  email: string
  full_name: string
}

export interface Organisation {
  id: number
  name: string
  slug: string
  base_currency: string
  role: Role
}

export interface TokenResponse {
  access_token: string
  expires_in: number
  user: User
}

export interface DemoAccount {
  role: Role
  full_name: string
  email: string
  password: string
}

export interface Me {
  user: User
  organisations: Organisation[]
}

export interface Member {
  id: number
  user_id: number
  email: string
  full_name: string
  role: Role
  joined_at: string
}

export interface AuditEntry {
  id: number
  action: string
  actor_email: string | null
  entity_type: string | null
  entity_id: string | null
  changes: Record<string, unknown> | null
  ip_address: string | null
  created_at: string
}

export interface AuditPage {
  items: AuditEntry[]
  next_before_id: number | null
}
