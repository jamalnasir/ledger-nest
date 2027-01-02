import { Group, Loader, Table, Text, TextInput } from '@mantine/core'
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'

import { apiFetch } from '../../api/client.ts'
import type { ItemReport } from '../../api/item-types.ts'
import { FormError } from '../../components/FormError.tsx'
import { ReportActions } from '../../components/ReportActions.tsx'
import { csvAmount, downloadCsv } from '../../utils/csv.ts'
import { todayIso } from '../../utils/dates.ts'
import { fromUnits, toUnits } from '../../utils/decimal.ts'
import { formatMoney } from '../../utils/money.ts'
import { useOrganisation } from '../auth/auth-context.ts'
import { useLedgerKey } from '../ledger/ledger-api.ts'

/** What was sold and bought of each product and service between two dates. */
export function ItemReportPage() {
  const organisation = useOrganisation()
  const key = useLedgerKey()
  const [from, setFrom] = useState(() => `${todayIso().slice(0, 4)}-01-01`)
  const [to, setTo] = useState(todayIso)
  const ready = from !== '' && to !== '' && from <= to

  const report = useQuery({
    queryKey: key('item-report', from, to),
    queryFn: () => apiFetch<ItemReport>(`/items/report?date_from=${from}&date_to=${to}`),
    enabled: ready,
  })
  const money = (value: string) =>
    Number(value) === 0 ? '' : formatMoney(value, organisation.base_currency)
  const quantity = (value: string) =>
    Number(value) === 0 ? '' : fromUnits(toUnits(value)).replace(/\.00$/, '')
  const data = report.data
  const download = () => {
    if (!data) return
    downloadCsv(`sales-by-item-${from}-to-${to}.csv`, [
      ['Code', 'Item', 'Quantity sold', 'Sales', 'Quantity bought', 'Purchases'],
      ...data.rows.map((row) => [
        row.code,
        row.name,
        csvAmount(row.quantity_sold),
        csvAmount(row.sales),
        csvAmount(row.quantity_bought),
        csvAmount(row.purchases),
      ]),
      ['', 'Total', '', csvAmount(data.total_sales), '', csvAmount(data.total_purchases)],
    ])
  }

  return (
    <>
      <Group justify="space-between" align="flex-end">
        <Text c="dimmed" maw={560}>
          Quantities and amounts without tax, from posted invoices and bills. Credit notes and
          vendor credits count as negative.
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
      {report.isPending && ready && <Loader aria-label="Loading sales by item" />}
      {data?.rows.length === 0 && (
        <Text c="dimmed">No invoices or bills were posted in these dates.</Text>
      )}
      {data && data.rows.length > 0 && (
        <Table.ScrollContainer minWidth={720}>
          <Table verticalSpacing="sm">
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Code</Table.Th>
                <Table.Th>Item</Table.Th>
                <Table.Th ta="right">Quantity sold</Table.Th>
                <Table.Th ta="right">Sales</Table.Th>
                <Table.Th ta="right">Quantity bought</Table.Th>
                <Table.Th ta="right">Purchases</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {data.rows.map((row) => (
                <Table.Tr key={row.item_id ?? 'none'}>
                  <Table.Td>{row.code}</Table.Td>
                  <Table.Td c={row.item_id === null ? 'dimmed' : undefined}>{row.name}</Table.Td>
                  <Table.Td ta="right">{row.item_id === null ? '' : quantity(row.quantity_sold)}</Table.Td>
                  <Table.Td ta="right">{money(row.sales)}</Table.Td>
                  <Table.Td ta="right">
                    {row.item_id === null ? '' : quantity(row.quantity_bought)}
                  </Table.Td>
                  <Table.Td ta="right">{money(row.purchases)}</Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
            <Table.Tfoot>
              <Table.Tr>
                <Table.Th colSpan={3}>Total</Table.Th>
                <Table.Th ta="right">{money(data.total_sales)}</Table.Th>
                <Table.Th />
                <Table.Th ta="right">{money(data.total_purchases)}</Table.Th>
              </Table.Tr>
            </Table.Tfoot>
          </Table>
        </Table.ScrollContainer>
      )}
    </>
  )
}
