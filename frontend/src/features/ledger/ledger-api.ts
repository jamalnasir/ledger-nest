import { useQuery } from '@tanstack/react-query'

import { apiFetch } from '../../api/client.ts'
import type { FiscalYear, LedgerAccount, Tag } from '../../api/ledger-types.ts'
import { useOrganisation } from '../auth/auth-context.ts'

/** Query keys start with the organisation, so one organisation's data is never shown in another. */
export function useLedgerKey(): (...parts: unknown[]) => unknown[] {
  const organisation = useOrganisation()
  return (...parts) => ['ledger', organisation.id, ...parts]
}

export function useAccounts() {
  const key = useLedgerKey()
  return useQuery({
    queryKey: key('accounts'),
    queryFn: () => apiFetch<LedgerAccount[]>('/ledger/accounts'),
  })
}

export function useFiscalYears() {
  const key = useLedgerKey()
  return useQuery({
    queryKey: key('fiscal-years'),
    queryFn: () => apiFetch<FiscalYear[]>('/ledger/fiscal-years'),
  })
}

export function useBranches() {
  const key = useLedgerKey()
  return useQuery({
    queryKey: key('branches'),
    queryFn: () => apiFetch<Tag[]>('/ledger/branches'),
  })
}

export function useDepartments() {
  const key = useLedgerKey()
  return useQuery({
    queryKey: key('departments'),
    queryFn: () => apiFetch<Tag[]>('/ledger/departments'),
  })
}

/** Options for a branch or department picker: active ones, plus the one already chosen. */
export function tagOptions(tags: Tag[] | undefined, chosen: string, none: string) {
  return [
    { value: '', label: none },
    ...(tags ?? [])
      .filter((tag) => tag.is_active || String(tag.id) === chosen)
      .map((tag) => ({ value: String(tag.id), label: tag.name })),
  ]
}

/** Accounts that entries can be posted to: active, with no accounts under them. */
export function postableAccounts(accounts: LedgerAccount[]): LedgerAccount[] {
  const parents = new Set(accounts.map((account) => account.parent_id))
  return accounts.filter((account) => account.is_active && !parents.has(account.id))
}

export function entryLabel(entry: { number: number | null }): string {
  return entry.number === null ? 'Draft' : `#${entry.number}`
}
