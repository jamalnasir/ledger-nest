import { useQuery, useQueryClient } from '@tanstack/react-query'

import { apiFetch } from '../../api/client.ts'
import type { Customer, InvoiceKind, InvoiceSummary, TaxRate } from '../../api/sales-types.ts'
import { todayIso } from '../../utils/dates.ts'
import { toUnits } from '../../utils/decimal.ts'
import { useOrganisation } from '../auth/auth-context.ts'
import { useLedgerKey } from '../ledger/ledger-api.ts'

/** Query keys start with the organisation, so one organisation's data is never shown in another. */
export function useSalesKey(): (...parts: unknown[]) => unknown[] {
  const organisation = useOrganisation()
  return (...parts) => ['sales', organisation.id, ...parts]
}

/**
 * Refreshes everything after a change. Posting an invoice or a payment also posts a
 * journal entry, so the ledger and its reports are refreshed too.
 */
export function useRefreshSales(): () => Promise<void> {
  const queryClient = useQueryClient()
  const salesKey = useSalesKey()
  const ledgerKey = useLedgerKey()
  return async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: salesKey() }),
      queryClient.invalidateQueries({ queryKey: ledgerKey() }),
    ])
  }
}

export function useCustomers() {
  const key = useSalesKey()
  return useQuery({
    queryKey: key('customers'),
    queryFn: () => apiFetch<Customer[]>('/sales/customers'),
  })
}

export function useTaxRates() {
  const key = useSalesKey()
  return useQuery({
    queryKey: key('tax-rates'),
    queryFn: () => apiFetch<TaxRate[]>('/sales/tax-rates'),
  })
}

function documentLabel(prefix: string, number: number | null): string {
  return number === null ? 'Draft' : `${prefix}-${String(number).padStart(4, '0')}`
}

export function invoiceLabel(invoice: { number: number | null; kind?: InvoiceKind }): string {
  return documentLabel(invoice.kind === 'credit_note' ? 'CN' : 'INV', invoice.number)
}

/** "invoice" or "credit note", for headings and messages. */
export function kindName(kind: InvoiceKind): string {
  return kind === 'credit_note' ? 'credit note' : 'invoice'
}

export function paymentLabel(payment: { number: number | null }): string {
  return documentLabel('PAY', payment.number)
}

/** "10.0000" becomes "10%", "7.2500" becomes "7.25%". */
export function percentLabel(rate: string): string {
  return `${rate.replace(/\.?0+$/, '')}%`
}

/** How an invoice is shown in lists: its status, or how far along payment is. */
export function invoiceState(invoice: InvoiceSummary): { label: string; color: string } {
  if (invoice.status === 'draft') return { label: 'draft', color: 'gray' }
  if (invoice.status === 'void') return { label: 'void', color: 'red' }
  if (invoice.kind === 'credit_note') {
    return toUnits(invoice.balance) === 0n
      ? { label: 'applied', color: 'green' }
      : { label: 'credit open', color: 'blue' }
  }
  if (toUnits(invoice.balance) === 0n) return { label: 'paid', color: 'green' }
  if (invoice.due_date < todayIso()) return { label: 'overdue', color: 'red' }
  if (toUnits(invoice.amount_paid) > 0n) return { label: 'part paid', color: 'yellow' }
  return { label: 'unpaid', color: 'blue' }
}
