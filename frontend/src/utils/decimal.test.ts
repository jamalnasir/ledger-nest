import { describe, expect, it } from 'vitest'

import {
  currencyPlaces,
  fromUnits,
  includedTax,
  isAmount,
  multiplyUnits,
  toUnits,
} from './decimal.ts'

describe('decimal amounts', () => {
  it('reads amounts exactly', () => {
    expect(toUnits('12.5')).toBe(125000n)
    expect(toUnits(' 0.0001 ')).toBe(1n)
    expect(toUnits('1000')).toBe(10000000n)
  })

  it('treats anything else as zero', () => {
    expect(toUnits('')).toBe(0n)
    expect(toUnits('abc')).toBe(0n)
    expect(toUnits('-5')).toBe(0n)
    expect(toUnits('1.00001')).toBe(0n)
  })

  it('adds without float error', () => {
    expect(fromUnits(toUnits('0.1') + toUnits('0.2'))).toBe('0.30')
  })

  it('writes at least two decimal places', () => {
    expect(fromUnits(125000n)).toBe('12.50')
    expect(fromUnits(0n)).toBe('0.00')
    expect(fromUnits(1n)).toBe('0.0001')
    expect(fromUnits(-12345n)).toBe('-1.2345')
    expect(fromUnits(toUnits('100.0000'))).toBe('100.00')
  })

  it('checks what the API accepts', () => {
    expect(isAmount('1250.00')).toBe(true)
    expect(isAmount('1250.12345')).toBe(false)
    expect(isAmount('-1')).toBe(false)
    expect(isAmount('')).toBe(false)
  })

  it('multiplies and rounds half up', () => {
    expect(fromUnits(multiplyUnits(toUnits('3'), toUnits('19.99'), 2))).toBe('59.97')
    expect(fromUnits(multiplyUnits(toUnits('0.5'), toUnits('0.01'), 2))).toBe('0.01')
    expect(fromUnits(multiplyUnits(toUnits('1.5'), toUnits('3'), 0))).toBe('5.00')
    // 10% of 59.97 is 5.997.
    expect(fromUnits(multiplyUnits(toUnits('59.97'), toUnits('10'), 2, 100n))).toBe('6.00')
    expect(fromUnits(multiplyUnits(toUnits('59.97'), toUnits('10'), 3, 100n))).toBe('5.997')
  })

  it('knows how many decimal places a currency uses', () => {
    expect([currencyPlaces('USD'), currencyPlaces('JPY'), currencyPlaces('KWD')]).toEqual([2, 0, 3])
  })
})

it('finds the tax inside a price that includes it', () => {
  // 120.00 at 20% holds 20.00; 119.97 at 20% holds 19.995, rounded half up to 20.00.
  expect(fromUnits(includedTax(toUnits('120'), toUnits('20'), 2))).toBe('20.00')
  expect(fromUnits(includedTax(toUnits('119.97'), toUnits('20'), 2))).toBe('20.00')
  expect(fromUnits(includedTax(toUnits('210'), toUnits('5'), 2))).toBe('10.00')
  expect(fromUnits(includedTax(toUnits('1149.75'), toUnits('14.975'), 2))).toBe('149.75')
  expect(fromUnits(includedTax(toUnits('1000'), toUnits('10'), 0))).toBe('91.00')
})
