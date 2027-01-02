import type { TaxKind } from './sales-types.ts'

/** A country's usual taxes: somewhere to start from, to be checked before use. */
export interface TaxPreset {
  country: string
  country_name: string
  /** What the tax is called there: VAT, GST, sales tax. */
  tax_name: string
  /** What a tax registration number is called there. */
  number_label: string
  note: string
  rates: { name: string; rate: string; kind: TaxKind; recoverable_percent: string; components: string[] }[]
}

export interface TaxReportRow {
  /** `null`: lines with no tax rate. */
  tax_rate_id: number | null
  name: string
  kind: TaxKind | null
  rate: string
  sales_net: string
  sales_tax: string
  purchases_net: string
  /** Tax on purchases that can be claimed back. */
  purchases_tax: string
  purchases_tax_not_recoverable: string
  /** Tax owed on purchases under the reverse charge. */
  reverse_charge_tax: string
}

export interface TaxReport {
  date_from: string
  date_to: string
  tax_name: string
  rows: TaxReportRow[]
  totals: {
    sales_net: string
    purchases_net: string
    tax_collected: string
    tax_paid: string
    tax_not_recoverable: string
    net_payable: string
  }
}
