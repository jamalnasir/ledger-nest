import { Anchor, Group, Loader, Table, Text, TextInput } from '@mantine/core'
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router'

import { apiFetch } from '../../api/client.ts'
import type { AgedReceivables, AgedRow } from '../../api/sales-types.ts'
import { FormError } from '../../components/FormError.tsx'
import { ReportActions } from '../../components/ReportActions.tsx'
import { csvAmount, downloadCsv } from '../../utils/csv.ts'
import { todayIso } from '../../utils/dates.ts'
import { formatMoney } from '../../utils/money.ts'
import { useOrganisation } from '../auth/auth-context.ts'
import { useSalesKey } from '../sales/sales-api.ts'

const COLUMNS: { key: Exclude<keyof AgedRow, 'customer_id' | 'customer_name'>; label: string }[] = [
  { key: 'current', label: 'Not due' },
  { key: 'days_1_30', label: '1–30 days' },
  { key: 'days_31_60', label: '31–60 days' },
  { key: 'days_61_90', label: '61–90 days' },
  { key: 'over_90', label: 'Over 90 days' },
  { key: 'credit', label: 'Credit not applied' },
  { key: 'total', label: 'Total' },
]

export function AgedReceivablesPage() {
  const organisation = useOrganisation()
  const key = useSalesKey()
  const [asOf, setAsOf] = useState(todayIso)

  const report = useQuery({
    queryKey: key('aged-receivables', asOf),
    queryFn: () => apiFetch<AgedReceivables>(`/sales/aged-receivables?as_of=${asOf}`),
    enabled: asOf !== '',
  })
  // Amounts can be negative: a customer with more credit than open invoices.
  const money = (value: string) =>
    Number(value) === 0 ? '' : formatMoney(value, organisation.base_currency)
  const data = report.data
  const download = () => {
    if (!data) return
    downloadCsv(`aged-receivables-${asOf}.csv`, [
      ['Customer', ...COLUMNS.map((column) => column.label)],
      ...[...data.rows, data.totals].map((row) => [
        row.customer_name,
        ...COLUMNS.map((column) => csvAmount(row[column.key])),
      ]),
    ])
  }

  return (
    <>
      <Group justify="space-between" align="flex-end">
        <Text c="dimmed" maw={520}>
          What each customer owes on a date, by how long past its due date each invoice is.
        </Text>
        <TextInput
          className="no-print"
          label="As of"
          type="date"
          value={asOf}
          onChange={(event) => setAsOf(event.currentTarget.value)}
        />
      </Group>

      <ReportActions onDownload={download} disabled={!data || data.rows.length === 0} />

      <FormError error={report.error} />
      {report.isPending && asOf !== '' && <Loader aria-label="Loading aged receivables" />}
      {data?.rows.length === 0 && <Text c="dimmed">No customer owed anything on this date.</Text>}
      {data && data.rows.length > 0 && (
        <Table.ScrollContainer minWidth={920}>
          <Table verticalSpacing="sm">
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Customer</Table.Th>
                {COLUMNS.map((column) => (
                  <Table.Th key={column.key} ta="right">
                    {column.label}
                  </Table.Th>
                ))}
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {data.rows.map((row) => (
                <Table.Tr key={row.customer_id}>
                  <Table.Td>
                    <Anchor component={Link} to={`/sales?customer=${row.customer_id}`}>
                      {row.customer_name}
                    </Anchor>
                  </Table.Td>
                  {COLUMNS.map((column) => (
                    <Table.Td key={column.key} ta="right" fw={column.key === 'total' ? 600 : undefined}>
                      {money(row[column.key])}
                    </Table.Td>
                  ))}
                </Table.Tr>
              ))}
            </Table.Tbody>
            <Table.Tfoot>
              <Table.Tr>
                <Table.Th>Total</Table.Th>
                {COLUMNS.map((column) => (
                  <Table.Th key={column.key} ta="right">
                    {money(data.totals[column.key])}
                  </Table.Th>
                ))}
              </Table.Tr>
            </Table.Tfoot>
          </Table>
        </Table.ScrollContainer>
      )}
    </>
  )
}
