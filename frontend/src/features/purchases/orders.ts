import type { OrderStatus } from '../../api/purchase-order-types.ts'
import { documentLabel } from '../../utils/numbering.ts'

export function orderLabel(order: { number: number | null }): string {
  return documentLabel('purchase_order', order.number)
}

export const ORDER_COLORS: Record<OrderStatus, string> = {
  draft: 'gray',
  approved: 'blue',
  billed: 'green',
  cancelled: 'red',
}
