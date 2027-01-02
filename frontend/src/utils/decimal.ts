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

/**
 * Multiplies two amounts and rounds half up to `places` decimal places: 3 × 19.99 for a
 * line total, or a line total × a tax percentage with `divideBy` 100.
 */
export function multiplyUnits(first: bigint, second: bigint, places: number, divideBy = 1n): bigint {
  // The product carries eight decimal places; `step` is one unit of the rounded result.
  const step = 10n ** BigInt(2 * SCALE - places) * divideBy
  const rounded = (first * second + step / 2n) / step
  return rounded * 10n ** BigInt(SCALE - places)
}

/**
 * The tax inside a price that already includes it, rounded half up to `places`:
 * 120 at 20% holds 20. `rate` is a percentage in units, as `toUnits('20')` gives.
 */
export function includedTax(gross: bigint, rate: bigint, places: number): bigint {
  const whole = 100n * 10n ** BigInt(SCALE) + rate
  const step = 10n ** BigInt(SCALE - places)
  return ((gross * rate * 2n + whole * step) / (2n * whole * step)) * step
}

/** How many decimal places a currency uses: 2 for USD, 0 for JPY, 3 for KWD. */
export function currencyPlaces(currency: string): number {
  const options = new Intl.NumberFormat('en', { style: 'currency', currency }).resolvedOptions()
  return Math.min(options.maximumFractionDigits ?? 2, SCALE)
}
