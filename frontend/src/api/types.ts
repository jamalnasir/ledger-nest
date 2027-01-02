export type Role = 'owner' | 'admin' | 'accountant' | 'clerk' | 'viewer'

/** Roles from most to least powerful. */
export const ROLES: Role[] = ['owner', 'admin', 'accountant', 'clerk', 'viewer']

export function roleAtLeast(role: Role, minimum: Role): boolean {
  return ROLES.indexOf(role) <= ROLES.indexOf(minimum)
}

/** The parts of the application a role sets a level for. */
export const MODULES = ['ledger', 'sales', 'purchases', 'inventory', 'banking', 'reports'] as const
export type Module = (typeof MODULES)[number]

/** What a member may do in a module, from nothing to everything. */
export const LEVELS = ['none', 'view', 'draft', 'post', 'admin'] as const
export type Level = (typeof LEVELS)[number]

export const MODULE_LABELS: Record<Module, string> = {
  ledger: 'General ledger',
  sales: 'Sales',
  purchases: 'Purchases',
  inventory: 'Inventory',
  banking: 'Banking',
  reports: 'Reports',
}

export const LEVEL_LABELS: Record<Level, string> = {
  none: 'No access',
  view: 'View',
  draft: 'Prepare drafts',
  post: 'Post',
  admin: 'Post and administer',
}

/** Whether the member may work in `module` at `level` or above. The API checks the same. */
export function can(organisation: Organisation, module: Module, level: Level): boolean {
  const own = organisation.permissions?.[module] ?? 'none'
  return LEVELS.indexOf(own) >= LEVELS.indexOf(level)
}

export interface User {
  id: number
  email: string
  full_name: string
  /** Whether the person has opened a link sent to this address. */
  email_verified: boolean
  two_factor_enabled: boolean
  /** One of the people who run the service. */
  is_platform_admin: boolean
}

/** A company of an organisation: one legal entity with its own set of books. */
export interface Company {
  id: number
  name: string
  legal_name: string | null
  base_currency: string
  tax_number: string | null
  /** What the tax is called where the company is: VAT, GST, sales tax. */
  tax_name: string | null
  /** What its tax registration number is called: TRN, VAT number, ABN. */
  tax_number_label: string | null
  address: string | null
  city: string | null
  country: string | null
  phone: string | null
  email: string | null
  website: string | null
  is_active: boolean
  /** The person who prepared a document cannot be the one who posts it. */
  require_second_person: boolean
  /** An admin has allowed AI features for this company. */
  ai_enabled: boolean
  /** Prefix and digits of the numbers of each kind of document. */
  number_formats: Record<string, { prefix: string; padding: number }>
}

export interface Organisation {
  id: number
  name: string
  slug: string
  /**
   * From the API: the currency a new company starts with. From `useOrganisation`: the
   * currency of the company being worked in, which is what amounts are shown in.
   */
  base_currency: string
  role: Role
  /** The member's custom role, if they have one; `role` is then viewer. */
  custom_role_name: string | null
  permissions: Record<Module, Level>
  /** The largest amount the member may post in one document. */
  post_limit: string | null
  /** The companies the member may work in that are in use. */
  companies: Company[]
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
  custom_role_id: number | null
  custom_role_name: string | null
  /** The companies the member is limited to. Empty: every company. */
  company_ids: number[]
  joined_at: string
}

/** A role made by the organisation. */
export interface CustomRole {
  id: number
  name: string
  permissions: Record<Module, Level>
  post_limit: string | null
  members: number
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

export interface Invitation {
  id: number
  email: string
  role: Role
  expires_at: string
  created_at: string
}

export interface InvitationCreated extends Invitation {
  /** The link that was emailed; shown once so it can also be passed on by hand. */
  accept_url: string
  /** False when the server only writes emails to its log. */
  delivery_configured: boolean
}

export interface InvitationInfo {
  organisation_name: string
  email: string
  role: Role
  account_exists: boolean
}

export interface TwoFactorStatus {
  enabled: boolean
  recovery_codes_left: number
}

/** Shown once while setting up: for the authenticator app. */
export interface TwoFactorSetup {
  secret: string
  otpauth_uri: string
}

/** One browser the account is signed in from. */
export interface SessionInfo {
  id: string
  started_at: string
  last_used_at: string
  ip_address: string | null
  user_agent: string | null
  current: boolean
}

export interface LoginEvent {
  action: string
  at: string
  ip_address: string | null
  user_agent: string | null
}
