import { Group, Loader, Table, Text, TextInput } from '@mantine/core'
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'

import { apiFetch } from '../../api/client.ts'
import type { TaxReport, TaxReportRow } from '../../api/tax-types.ts'
import { FormError } from '../../components/FormError.tsx'
import { ReportActions } from '../../components/ReportActions.tsx'
import { csvAmount, downloadCsv } from '../../utils/csv.ts'
import { todayIso } from '../../utils/dates.ts'
import { formatMoney } from '../../utils/money.ts'
import { useOrganisation } from '../auth/auth-context.ts'
import { useLedgerKey } from '../ledger/ledger-api.ts'
import { percentLabel } from '../sales/sales-api.ts'

const COLUMNS: { key: keyof TaxReportRow & `${string}_${string}`; label: string }[] = [
  { key: 'sales_net', label: 'Sales' },
  { key: 'sales_tax', label: 'Tax on sales' },
  { key: 'purchases_net', label: 'Purchases' },
  { key: 'purchases_tax', label: 'Tax claimed' },
  { key: 'purchases_tax_not_recoverable', label: 'Tax not claimed' },
  { key: 'reverse_charge_tax', label: 'Reverse charge owed' },
]

/** Tax collected and paid in a period, for each rate: what a tax return is filled in from. */
export function TaxReportPage() {
  const organisation = useOrganisation()
  const key = useLedgerKey()
  const [from, setFrom] = useState(() => `${todayIso().slice(0, 4)}-01-01`)
  const [to, setTo] = useState(todayIso)
  const ready = from !== '' && to !== '' && from <= to

  const report = useQuery({
    queryKey: key('tax-report', from, to),
    queryFn: () => apiFetch<TaxReport>(`/tax/report?date_from=${from}&date_to=${to}`),
    enabled: ready,
  })
  const money = (value: string) =>
    Number(value) === 0 ? '' : formatMoney(value, organisation.base_currency)
  const data = report.data
  const owed = data ? Number(data.totals.net_payable) : 0
  const download = () => {
    if (!data) return
    downloadCsv(`tax-report-${from}-to-${to}.csv`, [
      ['Tax rate', 'Rate %', ...COLUMNS.map((column) => column.label)],
      ...data.rows.map((row) => [
        row.name,
        row.tax_rate_id === null ? '' : csvAmount(row.rate),
        ...COLUMNS.map((column) => csvAmount(row[column.key] as string)),
      ]),
      [],
      ['Tax collected', csvAmount(data.totals.tax_collected)],
      ['Tax claimed', csvAmount(data.totals.tax_paid)],
      ['Net to pay', csvAmount(data.totals.net_payable)],
    ])
  }

  return (
    <>
      <Group justify="space-between" align="flex-end">
        <Text c="dimmed" maw={560}>
          {data?.tax_name ?? 'Tax'} charged on posted invoices and paid on posted bills between
          two dates, for each rate. Credit notes and vendor credits count as negative.
        </Text>
        <Group className="no-print" align="flex-end">
          <TextInput
            label="From"
            type="date"
            value={from}
            onChange={(event) => setFrom(event.currentTarget.value)}
          />
          <TextInput
            label="To"
            type="date"
            value={to}
            onChange={(event) => setTo(event.currentTarget.value)}
          />
        </Group>
      </Group>

      <ReportActions onDownload={download} disabled={!data || data.rows.length === 0} />

      <FormError error={report.error} />
      {report.isPending && ready && <Loader aria-label="Loading the tax report" />}
      {data?.rows.length === 0 && (
        <Text c="dimmed">No invoices or bills were posted in these dates.</Text>
      )}
      {data && data.rows.length > 0 && (
        <>
          <Table.ScrollContainer minWidth={920}>
            <Table verticalSpacing="sm">
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>Tax rate</Table.Th>
                  <Table.Th ta="right">Rate</Table.Th>
                  {COLUMNS.map((column) => (
                    <Table.Th key={column.key} ta="right">
                      {column.label}
                    </Table.Th>
                  ))}
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {data.rows.map((row) => (
                  <Table.Tr key={row.tax_rate_id ?? 'none'}>
                    <Table.Td c={row.tax_rate_id === null ? 'dimmed' : undefined}>{row.name}</Table.Td>
                    <Table.Td ta="right">
                      {row.tax_rate_id === null ? '' : percentLabel(row.rate)}
                    </Table.Td>
                    {COLUMNS.map((column) => (
                      <Table.Td key={column.key} ta="right">
                        {money(row[column.key] as string)}
                      </Table.Td>
                    ))}
                  </Table.Tr>
                ))}
              </Table.Tbody>
            </Table>
          </Table.ScrollContainer>

          <Table w={360} withRowBorders={false} verticalSpacing={4} aria-label="Tax totals">
            <Table.Tbody>
              <Table.Tr>
                <Table.Td>Tax collected</Table.Td>
                <Table.Td ta="right">{formatMoney(data.totals.tax_collected, organisation.base_currency)}</Table.Td>
              </Table.Tr>
              <Table.Tr>
                <Table.Td>Tax claimed</Table.Td>
                <Table.Td ta="right">{formatMoney(data.totals.tax_paid, organisation.base_currency)}</Table.Td>
              </Table.Tr>
              <Table.Tr>
                <Table.Th>{owed < 0 ? 'Due back to you' : 'Net to pay'}</Table.Th>
                <Table.Th ta="right">
                  {formatMoney(String(Math.abs(owed)), organisation.base_currency)}
                </Table.Th>
              </Table.Tr>
            </Table.Tbody>
          </Table>
          <Text size="sm" c="dimmed" maw={640}>
            Entries posted straight to a tax account in the general ledger are not in this
            report, and a document voided later leaves the period it was dated in.
          </Text>
        </>
      )}
    </>
  )
}
