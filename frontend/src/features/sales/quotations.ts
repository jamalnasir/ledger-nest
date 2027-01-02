import type { QuotationStatus } from '../../api/quotation-types.ts'
import { documentLabel } from '../../utils/numbering.ts'

export function quotationLabel(quotation: { number: number | null }): string {
  return documentLabel('quotation', quotation.number)
}

export const QUOTATION_COLORS: Record<QuotationStatus, string> = {
  draft: 'gray',
  sent: 'blue',
  accepted: 'teal',
  declined: 'red',
  invoiced: 'green',
  expired: 'yellow',
}
