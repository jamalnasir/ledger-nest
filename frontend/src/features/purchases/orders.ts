import type { OrderStatus } from '../../api/purchase-order-types.ts'

export function orderLabel(order: { number: number | null }): string {
  return order.number === null ? 'Draft' : `PO-${String(order.number).padStart(4, '0')}`
}

export const ORDER_COLORS: Record<OrderStatus, string> = {
  draft: 'gray',
  approved: 'blue',
  billed: 'green',
  cancelled: 'red',
}
