import { Group, Loader, Table, Text, TextInput } from '@mantine/core'
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'

import { apiFetch } from '../../api/client.ts'
import type { ProfitAndLoss } from '../../api/ledger-types.ts'
import { FormError } from '../../components/FormError.tsx'
import { todayIso } from '../../utils/dates.ts'
import { formatMoney } from '../../utils/money.ts'
import { useOrganisation } from '../auth/auth-context.ts'
import { useLedgerKey } from '../ledger/ledger-api.ts'
import { ReportSection } from './ReportSection.tsx'

export function ProfitAndLossPage() {
  const organisation = useOrganisation()
  const key = useLedgerKey()
  const [from, setFrom] = useState(() => `${todayIso().slice(0, 4)}-01-01`)
  const [to, setTo] = useState(todayIso)
  const valid = from !== '' && to !== '' && from <= to

  const report = useQuery({
    queryKey: key('profit-and-loss', from, to),
    queryFn: () =>
      apiFetch<ProfitAndLoss>(`/ledger/profit-and-loss?date_from=${from}&date_to=${to}`),
    enabled: valid,
  })
  const money = (value: string) => formatMoney(value, organisation.base_currency)
  const data = report.data
  const loss = data?.net_profit.startsWith('-') ?? false

  return (
    <>
      <Group justify="space-between" align="flex-end">
        <Text c="dimmed" maw={520}>
          Income less expenses between two dates. Year-end closing entries are left out, so a
          closed year still shows its result.
        </Text>
        <Group>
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
            error={from !== '' && to !== '' && from > to ? 'Before the start date' : undefined}
            onChange={(event) => setTo(event.currentTarget.value)}
          />
        </Group>
      </Group>

      <FormError error={report.error} />
      {report.isPending && valid && <Loader aria-label="Loading profit and loss" />}
      {data && data.income.length === 0 && data.expenses.length === 0 && (
        <Text c="dimmed">No income or expenses were posted in this date range.</Text>
      )}
      {data && (data.income.length > 0 || data.expenses.length > 0) && (
        <Table.ScrollContainer minWidth={480}>
          <Table verticalSpacing="sm">
            <ReportSection
              title="Income"
              lines={data.income}
              totalLabel="Total income"
              total={data.total_income}
              money={money}
            />
            <ReportSection
              title="Expenses"
              lines={data.expenses}
              totalLabel="Total expenses"
              total={data.total_expenses}
              money={money}
            />
            <Table.Tfoot>
              <Table.Tr>
                <Table.Th colSpan={2} fz="md">
                  {loss ? 'Net loss' : 'Net profit'}
                </Table.Th>
                <Table.Th ta="right" fz="md" c={loss ? 'red' : undefined}>
                  {money(data.net_profit)}
                </Table.Th>
              </Table.Tr>
            </Table.Tfoot>
          </Table>
        </Table.ScrollContainer>
      )}
    </>
  )
}
