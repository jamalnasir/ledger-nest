import { useQuery, useQueryClient } from '@tanstack/react-query'

import { apiFetch } from '../../api/client.ts'
import type { BankAccount } from '../../api/banking-types.ts'
import { useOrganisation } from '../auth/auth-context.ts'
import { useLedgerKey } from '../ledger/ledger-api.ts'

/** Query keys start with the organisation, so one organisation's data is never shown in another. */
export function useBankingKey(): (...parts: unknown[]) => unknown[] {
  const organisation = useOrganisation()
  return (...parts) => ['banking', organisation.id, ...parts]
}

/** Creating an entry from a statement line posts to the ledger, so both are refreshed. */
export function useRefreshBanking(): () => Promise<void> {
  const queryClient = useQueryClient()
  const bankingKey = useBankingKey()
  const ledgerKey = useLedgerKey()
  return async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: bankingKey() }),
      queryClient.invalidateQueries({ queryKey: ledgerKey() }),
    ])
  }
}

export function useBankAccounts() {
  const key = useBankingKey()
  return useQuery({
    queryKey: key('accounts'),
    queryFn: () => apiFetch<BankAccount[]>('/banking/accounts'),
  })
}
