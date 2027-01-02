import { expect, test } from 'vitest'

import type { Item } from '../../api/item-types.ts'
import { itemOptions, lineFromItem } from './items-api.ts'

const chair: Item = {
  id: 7,
  code: 'CHAIR',
  name: 'Office chair',
  description: null,
  kind: 'product',
  unit: 'piece',
  sale_price: '80.0000',
  purchase_price: null,
  income_account_id: 14,
  expense_account_id: null,
  sale_tax_rate_id: 3,
  purchase_tax_rate_id: null,
  is_active: true,
  track_stock: false,
  reorder_level: null,
  quantity_on_hand: null,
}

test('an item fills a sales line with what it knows', () => {
  expect(lineFromItem(chair, 'sales')).toEqual({
    item_id: '7',
    description: 'Office chair',
    unit_price: '80.00',
    account_id: '14',
    tax_rate_id: '3',
  })
})

test('on the side it knows nothing about, only the name is filled in', () => {
  expect(lineFromItem(chair, 'purchases')).toEqual({ item_id: '7', description: 'Office chair' })
})

test('a stock item that is bought goes to the inventory account', () => {
  const stocked = { ...chair, track_stock: true, expense_account_id: 21 }
  expect(lineFromItem(stocked, 'purchases', 12).account_id).toBe('12')
  expect(lineFromItem(stocked, 'sales', 12).account_id).toBe('14')
  expect(lineFromItem({ ...stocked, track_stock: false }, 'purchases', 12).account_id).toBe('21')
})

test('an inactive item is offered only where it is already chosen', () => {
  const retired = { ...chair, id: 8, code: 'OLD', is_active: false }
  expect(itemOptions([chair, retired], '').map((o) => o.value)).toEqual(['', '7'])
  expect(itemOptions([chair, retired], '8').map((o) => o.value)).toEqual(['', '7', '8'])
})
