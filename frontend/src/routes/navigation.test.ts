import { describe, expect, it } from 'vitest'

import { activeChild, isUnder, navigation } from './navigation.ts'

const sales = navigation.find((item) => item.path === '/sales')!

describe('navigation', () => {
  it('knows which section a page is in', () => {
    expect(isUnder('/sales/invoices/3', '/sales')).toBe(true)
    expect(isUnder('/salesforce', '/sales')).toBe(false)
    expect(isUnder('/ledger', '/')).toBe(false)
  })

  it('marks the most specific page in the menu', () => {
    expect(activeChild(sales, '/sales')).toBe('/sales')
    expect(activeChild(sales, '/sales/invoices/3')).toBe('/sales')
    expect(activeChild(sales, '/sales/customers/1/statement')).toBe('/sales/customers')
    expect(activeChild(sales, '/banking')).toBeNull()
  })
})
