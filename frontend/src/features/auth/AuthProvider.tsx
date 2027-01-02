import { useQueryClient } from '@tanstack/react-query'
import { type ReactNode, useCallback, useEffect, useMemo, useState } from 'react'

import {
  apiFetch,
  onSignedOut,
  refreshSession,
  setAccessToken,
  setActiveCompanyId,
  setActiveOrganisationId,
} from '../../api/client.ts'
import type { Me, Organisation, TokenResponse, User } from '../../api/types.ts'
import { setNumberFormats } from '../../utils/numbering.ts'
import { AuthContext, type AuthState, type RegisterInput } from './auth-context.ts'

const ORGANISATION_KEY = 'ledgernest.organisation'

function rememberedOrganisationId(): number | null {
  const stored = Number(localStorage.getItem(ORGANISATION_KEY))
  return Number.isInteger(stored) && stored > 0 ? stored : null
}

/** The company last used in an organisation is remembered for that organisation. */
const companyKey = (organisationId: number) => `ledgernest.company.${organisationId}`

function chooseCompany(organisation: Organisation | undefined): number | null {
  if (!organisation) return null
  const remembered = Number(localStorage.getItem(companyKey(organisation.id)))
  if (organisation.companies.some((c) => c.id === remembered)) return remembered
  return organisation.companies[0]?.id ?? null
}

function choose(organisations: Organisation[], preferred: number | null): number | null {
  if (organisations.some((o) => o.id === preferred)) return preferred
  return organisations[0]?.id ?? null
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient()
  const [status, setStatus] = useState<AuthState['status']>('loading')
  const [user, setUser] = useState<User | null>(null)
  const [organisations, setOrganisations] = useState<Organisation[]>([])
  const [organisationId, setOrganisationId] = useState<number | null>(null)
  const [companyId, setCompanyId] = useState<number | null>(null)

  const activate = useCallback(
    (id: number | null, from: Organisation[]) => {
      const company = chooseCompany(from.find((o) => o.id === id))
      setActiveOrganisationId(id)
      setActiveCompanyId(company)
      setOrganisationId(id)
      setCompanyId(company)
      if (id === null) localStorage.removeItem(ORGANISATION_KEY)
      else localStorage.setItem(ORGANISATION_KEY, String(id))
      // Cached data belongs to the previous organisation and company.
      queryClient.clear()
    },
    [queryClient],
  )

  const clear = useCallback(() => {
    setAccessToken(null)
    setActiveOrganisationId(null)
    setActiveCompanyId(null)
    setUser(null)
    setOrganisations([])
    setOrganisationId(null)
    setCompanyId(null)
    queryClient.clear()
    setStatus('signedOut')
  }, [queryClient])

  const loadMe = useCallback(
    async (switchTo?: number) => {
      const me = await apiFetch<Me>('/auth/me')
      setUser(me.user)
      setOrganisations(me.organisations)
      activate(choose(me.organisations, switchTo ?? rememberedOrganisationId()), me.organisations)
      setStatus('signedIn')
    },
    [activate],
  )

  // On load, restore the session from the refresh cookie.
  useEffect(() => {
    let cancelled = false
    void (async () => {
      const tokens = await refreshSession()
      if (cancelled) return
      if (!tokens) return setStatus('signedOut')
      await loadMe().catch(() => setStatus('signedOut'))
    })()
    return () => {
      cancelled = true
    }
  }, [loadMe])

  useEffect(() => onSignedOut(clear), [clear])

  const value = useMemo<AuthState>(() => {
    const start = async (tokens: TokenResponse) => {
      setAccessToken(tokens.access_token)
      await loadMe()
    }
    const organisation = organisations.find((o) => o.id === organisationId) ?? null
    const company = organisation?.companies.find((c) => c.id === companyId) ?? null
    // Document numbers are shown the way the company being worked in has set them up.
    setNumberFormats(company?.number_formats)
    return {
      status,
      user,
      organisations,
      organisation,
      company,
      login: async (email, password, code) =>
        start(
          await apiFetch<TokenResponse>('/auth/login', {
            method: 'POST',
            body: { email, password, code: code || undefined },
            auth: false,
          }),
        ),
      register: async (input: RegisterInput) =>
        start(
          await apiFetch<TokenResponse>('/auth/register', {
            method: 'POST',
            body: input,
            auth: false,
          }),
        ),
      logout: async () => {
        await apiFetch('/auth/logout', { method: 'POST', auth: false }).catch(() => undefined)
        clear()
      },
      switchOrganisation: (id) => activate(id, organisations),
      switchCompany: (id) => {
        if (organisationId !== null) localStorage.setItem(companyKey(organisationId), String(id))
        setActiveCompanyId(id)
        setCompanyId(id)
        // Cached data belongs to the previous company.
        queryClient.clear()
      },
      reloadOrganisations: loadMe,
    }
  }, [status, user, organisations, organisationId, companyId, loadMe, clear, activate, queryClient])

  return <AuthContext value={value}>{children}</AuthContext>
}
