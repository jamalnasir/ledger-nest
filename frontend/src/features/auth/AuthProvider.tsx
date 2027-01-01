import { useQueryClient } from '@tanstack/react-query'
import { type ReactNode, useCallback, useEffect, useMemo, useState } from 'react'

import {
  apiFetch,
  onSignedOut,
  refreshSession,
  setAccessToken,
  setActiveOrganisationId,
} from '../../api/client.ts'
import type { Me, Organisation, TokenResponse, User } from '../../api/types.ts'
import { AuthContext, type AuthState, type RegisterInput } from './auth-context.ts'

const ORGANISATION_KEY = 'ledgernest.organisation'

function rememberedOrganisationId(): number | null {
  const stored = Number(localStorage.getItem(ORGANISATION_KEY))
  return Number.isInteger(stored) && stored > 0 ? stored : null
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

  const activate = useCallback(
    (id: number | null) => {
      setActiveOrganisationId(id)
      setOrganisationId(id)
      if (id === null) localStorage.removeItem(ORGANISATION_KEY)
      else localStorage.setItem(ORGANISATION_KEY, String(id))
      // Cached data belongs to the previous organisation.
      queryClient.clear()
    },
    [queryClient],
  )

  const clear = useCallback(() => {
    setAccessToken(null)
    setActiveOrganisationId(null)
    setUser(null)
    setOrganisations([])
    setOrganisationId(null)
    queryClient.clear()
    setStatus('signedOut')
  }, [queryClient])

  const loadMe = useCallback(
    async (switchTo?: number) => {
      const me = await apiFetch<Me>('/auth/me')
      setUser(me.user)
      setOrganisations(me.organisations)
      activate(choose(me.organisations, switchTo ?? rememberedOrganisationId()))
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
    return {
      status,
      user,
      organisations,
      organisation: organisations.find((o) => o.id === organisationId) ?? null,
      login: async (email, password) =>
        start(
          await apiFetch<TokenResponse>('/auth/login', {
            method: 'POST',
            body: { email, password },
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
      switchOrganisation: activate,
      reloadOrganisations: loadMe,
    }
  }, [status, user, organisations, organisationId, loadMe, clear, activate])

  return <AuthContext value={value}>{children}</AuthContext>
}
