import { useQuery } from '@tanstack/react-query'

import { apiFetch } from '../../api/client.ts'
import { CURRENCIES } from '../../utils/currencies.ts'
import { useLedgerKey } from './ledger-api.ts'

/** Options for a currency picker: the company's own first, as the empty value. */
export function currencyOptions(base: string, also: (string | null)[] = []) {
  const others = new Set([...CURRENCIES, ...also.filter((code) => code !== null)])
  others.delete(base)
  return [
    { value: '', label: `${base} (your currency)` },
    ...[...others].sort().map((code) => ({ value: code, label: code })),
  ]
}

/** The rate last used for a foreign currency, to start a new document from. */
export function useLastRate(currency: string) {
  const key = useLedgerKey()
  return useQuery({
    queryKey: key('last-rate', currency),
    queryFn: () =>
      apiFetch<{ rate: string | null }>(`/currency/rate?currency=${currency}`).then(
        (found) => found.rate,
      ),
    enabled: currency !== '',
  })
}

const RATE = /^\d+(\.\d{1,8})?$/

/** Whether `value` is a usable exchange rate: a positive number. */
export function isRate(value: string): boolean {
  return RATE.test(value.trim()) && Number(value) > 0
}
