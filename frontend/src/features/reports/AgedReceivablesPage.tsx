import { Anchor, Group, Loader, Table, Text, TextInput } from '@mantine/core'
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router'

import { apiFetch } from '../../api/client.ts'
import type { AgedReceivables, AgedRow } from '../../api/sales-types.ts'
import { FormError } from '../../components/FormError.tsx'
import { todayIso } from '../../utils/dates.ts'
import { toUnits } from '../../utils/decimal.ts'
import { formatMoney } from '../../utils/money.ts'
import { useOrganisation } from '../auth/auth-context.ts'
import { useSalesKey } from '../sales/sales-api.ts'

const COLUMNS: { key: Exclude<keyof AgedRow, 'customer_id' | 'customer_name'>; label: string }[] = [
  { key: 'current', label: 'Not due' },
  { key: 'days_1_30', label: '1–30 days' },
  { key: 'days_31_60', label: '31–60 days' },
  { key: 'days_61_90', label: '61–90 days' },
  { key: 'over_90', label: 'Over 90 days' },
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
  const money = (value: string) =>
    toUnits(value) === 0n ? '' : formatMoney(value, organisation.base_currency)
  const data = report.data

  return (
    <>
      <Group justify="space-between" align="flex-end">
        <Text c="dimmed" maw={520}>
          What each customer owes on a date, by how long past its due date each invoice is.
        </Text>
        <TextInput
          label="As of"
          type="date"
          value={asOf}
          onChange={(event) => setAsOf(event.currentTarget.value)}
        />
      </Group>

      <FormError error={report.error} />
      {report.isPending && asOf !== '' && <Loader aria-label="Loading aged receivables" />}
      {data?.rows.length === 0 && <Text c="dimmed">No customer owed anything on this date.</Text>}
      {data && data.rows.length > 0 && (
        <Table.ScrollContainer minWidth={820}>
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
