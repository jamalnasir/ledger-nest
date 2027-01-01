import { describe, expect, it } from 'vitest'

import { formatMoney } from './money.ts'

describe('formatMoney', () => {
  it('formats a decimal string as currency', () => {
    expect(formatMoney('1234.5000', 'USD')).toBe('$1,234.50')
  })

  it('keeps large amounts exact instead of rounding through a float', () => {
    expect(formatMoney('9007199254740993.25', 'USD')).toBe('$9,007,199,254,740,993.25')
  })

  it('formats negative amounts', () => {
    expect(formatMoney('-0.10', 'EUR', 'en-IE')).toBe('-€0.10')
  })

  it('rejects values that are not decimal amounts', () => {
    expect(() => formatMoney('12abc', 'USD')).toThrow('Not a decimal amount')
  })
})
