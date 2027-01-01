import { useQuery } from '@tanstack/react-query'

import { apiFetch } from './client.ts'

export interface Readiness {
  status: string
  database: string
}

export function useReadiness() {
  return useQuery({
    queryKey: ['health', 'ready'],
    queryFn: () => apiFetch<Readiness>('/health/ready', { auth: false }),
  })
}
