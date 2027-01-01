import { useQuery, useQueryClient } from '@tanstack/react-query'

import { apiFetch } from '../../api/client.ts'
import type { BillKind, BillSummary, Vendor } from '../../api/purchases-types.ts'
import { todayIso } from '../../utils/dates.ts'
import { toUnits } from '../../utils/decimal.ts'
import { useOrganisation } from '../auth/auth-context.ts'
import { useLedgerKey } from '../ledger/ledger-api.ts'

/** Query keys start with the organisation, so one organisation's data is never shown in another. */
export function usePurchasesKey(): (...parts: unknown[]) => unknown[] {
  const organisation = useOrganisation()
  return (...parts) => ['purchases', organisation.id, ...parts]
}

/**
 * Refreshes everything after a change. Posting a bill or a payment also posts a
 * journal entry, so the ledger and its reports are refreshed too.
 */
export function useRefreshPurchases(): () => Promise<void> {
  const queryClient = useQueryClient()
  const purchasesKey = usePurchasesKey()
  const ledgerKey = useLedgerKey()
  return async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: purchasesKey() }),
      queryClient.invalidateQueries({ queryKey: ledgerKey() }),
    ])
  }
}

export function useVendors() {
  const key = usePurchasesKey()
  return useQuery({
    queryKey: key('vendors'),
    queryFn: () => apiFetch<Vendor[]>('/purchases/vendors'),
  })
}

function documentLabel(prefix: string, number: number | null): string {
  return number === null ? 'Draft' : `${prefix}-${String(number).padStart(4, '0')}`
}

export function billLabel(bill: { number: number | null; kind?: BillKind }): string {
  return documentLabel(bill.kind === 'vendor_credit' ? 'VC' : 'BILL', bill.number)
}

/** "bill" or "vendor credit", for headings and messages. */
export function kindName(kind: BillKind): string {
  return kind === 'vendor_credit' ? 'vendor credit' : 'bill'
}

export function paymentLabel(payment: { number: number | null }): string {
  return documentLabel('VPAY', payment.number)
}

/** How a bill is shown in lists: its status, or how far along payment is. */
export function billState(bill: BillSummary): { label: string; color: string } {
  if (bill.status === 'draft') return { label: 'draft', color: 'gray' }
  if (bill.status === 'void') return { label: 'void', color: 'red' }
  if (bill.kind === 'vendor_credit') {
    return toUnits(bill.balance) === 0n
      ? { label: 'applied', color: 'green' }
      : { label: 'credit open', color: 'blue' }
  }
  if (toUnits(bill.balance) === 0n) return { label: 'paid', color: 'green' }
  if (bill.due_date < todayIso()) return { label: 'overdue', color: 'red' }
  if (toUnits(bill.amount_paid) > 0n) return { label: 'part paid', color: 'yellow' }
  return { label: 'unpaid', color: 'blue' }
}
