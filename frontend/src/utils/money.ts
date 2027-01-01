/**
 * Formats a decimal amount for display.
 *
 * Amounts travel as strings ("1234.5000") so they are never rounded through a
 * binary float; `Intl.NumberFormat` formats decimal strings exactly.
 */
export function formatMoney(amount: string, currency: string, locale = 'en-US'): string {
  if (!/^-?\d+(\.\d+)?$/.test(amount)) {
    throw new Error(`Not a decimal amount: ${amount}`)
  }
  const formatter = new Intl.NumberFormat(locale, { style: 'currency', currency })
  return formatter.format(amount as `${number}`)
}
