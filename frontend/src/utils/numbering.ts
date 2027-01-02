/** Prefix and digits of the numbers of each kind of document in the active company. */
export type NumberFormats = Record<string, { prefix: string; padding: number }>

const DEFAULTS: NumberFormats = {
  invoice: { prefix: 'INV', padding: 4 },
  credit_note: { prefix: 'CN', padding: 4 },
  quotation: { prefix: 'QUO', padding: 4 },
  customer_payment: { prefix: 'PAY', padding: 4 },
  bill: { prefix: 'BILL', padding: 4 },
  vendor_credit: { prefix: 'VC', padding: 4 },
  vendor_payment: { prefix: 'VPAY', padding: 4 },
  purchase_order: { prefix: 'PO', padding: 4 },
  expense: { prefix: 'EXP', padding: 4 },
  stock_adjustment: { prefix: 'ADJ', padding: 4 },
  stock_transfer: { prefix: 'TRF', padding: 4 },
  depreciation: { prefix: 'DEP', padding: 4 },
  revaluation: { prefix: 'REV', padding: 4 },
  payroll: { prefix: 'PR', padding: 4 },
}

let formats: NumberFormats = DEFAULTS

/** Called when the company being worked in changes, or its numbering is saved. */
export function setNumberFormats(next: NumberFormats | null | undefined): void {
  formats = { ...DEFAULTS, ...next }
}

export function formatNumber(prefix: string, padding: number, number: number): string {
  const digits = String(number).padStart(padding, '0')
  return prefix ? `${prefix}-${digits}` : digits
}

/** "INV-0007" for a numbered document, or "Draft" before it has a number. */
export function documentLabel(kind: string, number: number | null): string {
  if (number === null) return 'Draft'
  const { prefix, padding } = formats[kind] ?? { prefix: '', padding: 1 }
  return formatNumber(prefix, padding, number)
}
