import { useQuery } from '@tanstack/react-query'

import { apiFetch } from '../../api/client.ts'
import type { Item } from '../../api/item-types.ts'
import { fromUnits, toUnits } from '../../utils/decimal.ts'
import { useLedgerKey } from '../ledger/ledger-api.ts'

export function useItems() {
  const key = useLedgerKey()
  return useQuery({ queryKey: key('items'), queryFn: () => apiFetch<Item[]>('/items') })
}

/** Options for the item picker on a line: active items, plus the one already chosen. */
export function itemOptions(items: Item[], chosen: string) {
  return [
    { value: '', label: '' },
    ...items
      .filter((item) => item.is_active || String(item.id) === chosen)
      .map((item) => ({ value: String(item.id), label: `${item.code} ${item.name}` })),
  ]
}

/**
 * What choosing an item puts on a line. Only what the item knows is filled in: an item
 * with no price, account or tax for this side leaves what is there. A stock item that
 * is bought goes to the inventory account, whatever the item's own account is.
 */
export function lineFromItem(
  item: Item,
  side: 'sales' | 'purchases',
  inventoryAccountId: number | null = null,
) {
  const price = side === 'sales' ? item.sale_price : item.purchase_price
  const account =
    side === 'sales'
      ? item.income_account_id
      : item.track_stock && inventoryAccountId !== null
        ? inventoryAccountId
        : item.expense_account_id
  const tax = side === 'sales' ? item.sale_tax_rate_id : item.purchase_tax_rate_id
  return {
    item_id: String(item.id),
    description: item.description ?? item.name,
    ...(price === null ? {} : { unit_price: fromUnits(toUnits(price)) }),
    ...(account === null ? {} : { account_id: String(account) }),
    ...(tax === null ? {} : { tax_rate_id: String(tax) }),
  }
}
