import { afterEach, expect, test } from 'vitest'

import { documentLabel, setNumberFormats } from './numbering.ts'

afterEach(() => setNumberFormats(null))

test('labels use the defaults until a company sets its own', () => {
  expect(documentLabel('invoice', null)).toBe('Draft')
  expect(documentLabel('invoice', 7)).toBe('INV-0007')
  expect(documentLabel('vendor_payment', 12345)).toBe('VPAY-12345')
})

test('a company can change the prefix and the digits', () => {
  setNumberFormats({ invoice: { prefix: 'SI', padding: 6 }, bill: { prefix: '', padding: 3 } })
  expect(documentLabel('invoice', 1000)).toBe('SI-001000')
  expect(documentLabel('bill', 4)).toBe('004')
  expect(documentLabel('credit_note', 4)).toBe('CN-0004')
})
