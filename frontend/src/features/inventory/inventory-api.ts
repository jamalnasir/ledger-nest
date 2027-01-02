import { useQuery, useQueryClient } from '@tanstack/react-query'

import { apiFetch } from '../../api/client.ts'
import type { InventorySettings, Warehouse } from '../../api/inventory-types.ts'
import { useLedgerKey } from '../ledger/ledger-api.ts'

/**
 * Query keys for inventory. They sit under the ledger's key: stock is posted to the
 * ledger as it moves, and sales and purchases move it, so refreshing any of those
 * refreshes this too.
 */
export function useInventoryKey(): (...parts: unknown[]) => unknown[] {
  const key = useLedgerKey()
  return (...parts) => key('inventory', ...parts)
}

/** Refreshes stock, the items (which show what is on hand) and the ledger. */
export function useRefreshInventory(): () => Promise<void> {
  const queryClient = useQueryClient()
  const key = useLedgerKey()
  return async () => {
    await queryClient.invalidateQueries({ queryKey: key() })
  }
}

export function useWarehouses() {
  const key = useInventoryKey()
  return useQuery({
    queryKey: key('warehouses'),
    queryFn: () => apiFetch<Warehouse[]>('/inventory/warehouses'),
  })
}

export function useInventorySettings() {
  const key = useInventoryKey()
  return useQuery({
    queryKey: key('settings'),
    queryFn: () => apiFetch<InventorySettings>('/inventory/settings'),
  })
}

/** Options for a warehouse picker: active ones, plus the one already chosen. */
export function warehouseOptions(warehouses: Warehouse[], chosen: string, none?: string) {
  return [
    ...(none === undefined ? [] : [{ value: '', label: none }]),
    ...warehouses
      .filter((warehouse) => warehouse.is_active || String(warehouse.id) === chosen)
      .map((warehouse) => ({ value: String(warehouse.id), label: warehouse.name })),
  ]
}

/** "12" or "0.5": a quantity without the zeros the server pads it with. */
export function formatQuantity(value: string): string {
  const [whole, fraction = ''] = value.split('.')
  const trimmed = fraction.replace(/0+$/, '')
  return trimmed ? `${whole}.${trimmed}` : whole
}
