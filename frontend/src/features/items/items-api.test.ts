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

test('an inactive item is offered only where it is already chosen', () => {
  const retired = { ...chair, id: 8, code: 'OLD', is_active: false }
  expect(itemOptions([chair, retired], '').map((o) => o.value)).toEqual(['', '7'])
  expect(itemOptions([chair, retired], '8').map((o) => o.value)).toEqual(['', '7', '8'])
})
