import { describe, expect, it } from 'vitest'

import { csvAmount, toCsv } from './csv.ts'

describe('csv', () => {
  it('quotes cells that need it', () => {
    expect(toCsv([['Code', 'Name'], ['1010', 'Bank, main'], ['x', 'say "hi"'], [1, null]])).toBe(
      'Code,Name\r\n1010,"Bank, main"\r\nx,"say ""hi"""\r\n1,\r\n',
    )
  })

  it('trims amounts to two decimals when that loses nothing', () => {
    expect(csvAmount('1250.0000')).toBe('1250.00')
    expect(csvAmount('-0.1250')).toBe('-0.125')
  })
})
