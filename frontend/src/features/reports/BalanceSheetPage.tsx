import { Group, Loader, Table, Text, TextInput } from '@mantine/core'
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'

import { apiFetch } from '../../api/client.ts'
import type { BalanceSheet } from '../../api/ledger-types.ts'
import { FormError } from '../../components/FormError.tsx'
import { todayIso } from '../../utils/dates.ts'
import { fromUnits, toUnits } from '../../utils/decimal.ts'
import { formatMoney } from '../../utils/money.ts'
import { useOrganisation } from '../auth/auth-context.ts'
import { useLedgerKey } from '../ledger/ledger-api.ts'
import { ReportSection } from './ReportSection.tsx'

/** Adds two amounts that may be negative, such as a loss. */
function add(first: string, second: string): string {
  const units = (value: string) =>
    value.startsWith('-') ? -toUnits(value.slice(1)) : toUnits(value)
  return fromUnits(units(first) + units(second))
}

export function BalanceSheetPage() {
  const organisation = useOrganisation()
  const key = useLedgerKey()
  const [asOf, setAsOf] = useState(todayIso)

  const report = useQuery({
    queryKey: key('balance-sheet', asOf),
    queryFn: () => apiFetch<BalanceSheet>(`/ledger/balance-sheet?as_of=${asOf}`),
    enabled: asOf !== '',
  })
  const money = (value: string) => formatMoney(value, organisation.base_currency)
  const data = report.data
  const empty =
    data !== undefined &&
    data.assets.length + data.liabilities.length + data.equity.length === 0 &&
    toUnits(data.unclosed_earnings.replace('-', '')) === 0n

  return (
    <>
      <Group justify="space-between" align="flex-end">
        <Text c="dimmed" maw={520}>
          What the organisation owns and owes on a date. Assets always equal liabilities plus
          equity.
        </Text>
        <TextInput
          label="As of"
          type="date"
          value={asOf}
          onChange={(event) => setAsOf(event.currentTarget.value)}
        />
      </Group>

      <FormError error={report.error} />
      {report.isPending && asOf !== '' && <Loader aria-label="Loading balance sheet" />}
      {empty && <Text c="dimmed">No entries were posted on or before this date.</Text>}
      {data && !empty && (
        <Table.ScrollContainer minWidth={480}>
          <Table verticalSpacing="sm">
            <ReportSection
              title="Assets"
              lines={data.assets}
              totalLabel="Total assets"
              total={data.total_assets}
              money={money}
            />
            <ReportSection
              title="Liabilities"
              lines={data.liabilities}
              totalLabel="Total liabilities"
              total={data.total_liabilities}
              money={money}
            />
            <ReportSection
              title="Equity"
              lines={data.equity}
              extra={
                toUnits(data.unclosed_earnings.replace('-', '')) === 0n
                  ? []
                  : [{ label: 'Profit not yet closed to equity', amount: data.unclosed_earnings }]
              }
              totalLabel="Total equity"
              total={data.total_equity}
              money={money}
            />
            <Table.Tfoot>
              <Table.Tr>
                <Table.Th colSpan={2} fz="md">
                  Liabilities and equity
                </Table.Th>
                <Table.Th ta="right" fz="md">
                  {money(add(data.total_liabilities, data.total_equity))}
                </Table.Th>
              </Table.Tr>
            </Table.Tfoot>
          </Table>
        </Table.ScrollContainer>
      )}
    </>
  )
}
