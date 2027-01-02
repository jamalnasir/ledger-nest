import { createContext, useContext } from 'react'

import type { Company, Organisation, User } from '../../api/types.ts'

export interface RegisterInput {
  email: string
  password: string
  full_name: string
  /** Left out when the account is created from an invitation. */
  organisation_name?: string
  base_currency?: string
  /** The token of an invitation link: the account joins that organisation. */
  invitation_token?: string
}

export interface AuthState {
  status: 'loading' | 'signedOut' | 'signedIn'
  user: User | null
  organisations: Organisation[]
  /** The organisation the user is working in, or null if they belong to none. */
  organisation: Organisation | null
  /** The company of that organisation the user is working in. */
  company: Company | null
  /** `code` is for an account with two-factor sign-in: from the app, or a recovery code. */
  login: (email: string, password: string, code?: string) => Promise<void>
  register: (input: RegisterInput) => Promise<void>
  logout: () => Promise<void>
  switchOrganisation: (id: number) => void
  switchCompany: (id: number) => void
  /** Reloads the user's organisations, optionally switching to one of them. */
  reloadOrganisations: (switchTo?: number) => Promise<void>
}

export const AuthContext = createContext<AuthState | null>(null)

export function useAuth(): AuthState {
  const value = useContext(AuthContext)
  if (!value) throw new Error('useAuth must be used inside AuthProvider')
  return value
}

/**
 * The active organisation; for pages that are only shown when one exists. Its
 * `base_currency` is the currency of the company being worked in.
 */
export function useOrganisation(): Organisation {
  const { organisation, company } = useAuth()
  if (!organisation) throw new Error('No active organisation')
  return company ? { ...organisation, base_currency: company.base_currency } : organisation
}

/** The company being worked in; for pages that are only shown when one exists. */
export function useCompany(): Company {
  const { company } = useAuth()
  if (!company) throw new Error('No active company')
  return company
}
