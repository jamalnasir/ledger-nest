import { useQuery } from '@tanstack/react-query'

import { apiFetch } from '../../api/client.ts'
import type { Subscription } from '../../api/platform-types.ts'
import { useOrganisation } from '../auth/auth-context.ts'

/** The organisation's plan, what it allows and how much of it is used. */
export function usePlan() {
  const organisation = useOrganisation()
  return useQuery({
    queryKey: ['plan', organisation.id],
    queryFn: () => apiFetch<Subscription>('/organisations/current/plan'),
    staleTime: 60_000,
  })
}
