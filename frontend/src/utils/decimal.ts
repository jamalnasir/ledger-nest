/**
 * Exact arithmetic on decimal amounts.
 *
 * Amounts are held as whole numbers of ten-thousandths (four decimal places, the same as
 * the database), so adding them up never goes through a binary float.
 */
const SCALE = 4
const AMOUNT = /^\d{1,15}(\.\d{1,4})?$/

/** Whether `value` is an amount the API accepts: up to four decimal places, not negative. */
export function isAmount(value: string): boolean {
  return AMOUNT.test(value.trim())
}

/** "12.5" becomes 125000n. Anything that is not an amount, including "", counts as zero. */
export function toUnits(value: string): bigint {
  const text = value.trim()
  if (!AMOUNT.test(text)) return 0n
  const [whole, fraction = ''] = text.split('.')
  return BigInt(whole + fraction.padEnd(SCALE, '0'))
}

/** 125000n becomes "12.50": at least two decimal places, more only when needed. */
export function fromUnits(units: bigint): string {
  const sign = units < 0n ? '-' : ''
  const digits = (units < 0n ? -units : units).toString().padStart(SCALE + 1, '0')
  const whole = digits.slice(0, -SCALE)
  const fraction = digits.slice(-SCALE).replace(/0{1,2}$/, '')
  return `${sign}${whole}.${fraction}`
}
