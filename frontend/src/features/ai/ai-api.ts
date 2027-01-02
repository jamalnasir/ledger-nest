import { useQuery } from '@tanstack/react-query'

import type { AiStatus } from '../../api/ai-types.ts'
import { apiFetch } from '../../api/client.ts'
import { useLedgerKey } from '../ledger/ledger-api.ts'

/** Whether AI features can be used in the company being worked in. */
export function useAiStatus() {
  const key = useLedgerKey()
  return useQuery({
    queryKey: key('ai-status'),
    queryFn: () => apiFetch<AiStatus>('/ai/status'),
    staleTime: 60_000,
  })
}

/** A file as base64, without the "data:...;base64," prefix. */
export function fileToBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(String(reader.result).split(',', 2)[1] ?? '')
    reader.onerror = () => reject(new Error('The file could not be read'))
    reader.readAsDataURL(file)
  })
}
