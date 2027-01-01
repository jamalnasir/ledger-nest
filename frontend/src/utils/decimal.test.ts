import { describe, expect, it } from 'vitest'

import { fromUnits, isAmount, toUnits } from './decimal.ts'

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
})
