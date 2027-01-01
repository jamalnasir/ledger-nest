import { Anchor, Group, Loader, Stack, Table, Text, TextInput } from '@mantine/core'
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router'

import { apiFetch } from '../../api/client.ts'
import type { TrialBalance } from '../../api/ledger-types.ts'
import { FormError } from '../../components/FormError.tsx'
import { ReportActions } from '../../components/ReportActions.tsx'
import { csvAmount, downloadCsv } from '../../utils/csv.ts'
import { todayIso } from '../../utils/dates.ts'
import { toUnits } from '../../utils/decimal.ts'
import { formatMoney } from '../../utils/money.ts'
import { useOrganisation } from '../auth/auth-context.ts'
import { useLedgerKey } from '../ledger/ledger-api.ts'

export function TrialBalancePage() {
  const organisation = useOrganisation()
  const key = useLedgerKey()
  const [asOf, setAsOf] = useState(todayIso)

  const report = useQuery({
    queryKey: key('trial-balance', asOf),
    queryFn: () => apiFetch<TrialBalance>(`/ledger/trial-balance?as_of=${asOf}`),
    enabled: asOf !== '',
  })
  const money = (value: string) => formatMoney(value, organisation.base_currency)
  const side = (value: string) => (toUnits(value) === 0n ? '' : money(value))
  const download = () => {
    const data = report.data
    if (!data) return
    downloadCsv(`trial-balance-${asOf}.csv`, [
      ['Code', 'Account', 'Debit', 'Credit'],
      ...data.rows.map((row) => [row.code, row.name, csvAmount(row.debit), csvAmount(row.credit)]),
      ['', 'Total', csvAmount(data.total_debit), csvAmount(data.total_credit)],
    ])
  }

  return (
    <Stack>
      <Group justify="space-between" align="flex-end">
        <Text c="dimmed" maw={520}>
          The balance of every account from posted entries. The two columns always add up to the
          same amount.
        </Text>
        <TextInput
          className="no-print"
          label="As of"
          type="date"
          value={asOf}
          onChange={(event) => setAsOf(event.currentTarget.value)}
        />
      </Group>

      <ReportActions onDownload={download} disabled={!report.data?.rows.length} />
      <FormError error={report.error} />
      {report.isPending && asOf !== '' && <Loader aria-label="Loading trial balance" />}
      {report.data?.rows.length === 0 && (
        <Text c="dimmed">No entries were posted on or before this date.</Text>
      )}
      {report.data && report.data.rows.length > 0 && (
        <Table.ScrollContainer minWidth={520}>
          <Table verticalSpacing="sm">
            <Table.Thead>
              <Table.Tr>
                <Table.Th w={120}>Code</Table.Th>
                <Table.Th>Account</Table.Th>
                <Table.Th ta="right">Debit</Table.Th>
                <Table.Th ta="right">Credit</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {report.data.rows.map((row) => (
                <Table.Tr key={row.account_id}>
                  <Table.Td>{row.code}</Table.Td>
                  <Table.Td>
                    <Anchor component={Link} to={`/ledger/accounts/${row.account_id}`}>
                      {row.name}
                    </Anchor>
                  </Table.Td>
                  <Table.Td ta="right">{side(row.debit)}</Table.Td>
                  <Table.Td ta="right">{side(row.credit)}</Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
            <Table.Tfoot>
              <Table.Tr>
                <Table.Th colSpan={2}>Total</Table.Th>
                <Table.Th ta="right">{money(report.data.total_debit)}</Table.Th>
                <Table.Th ta="right">{money(report.data.total_credit)}</Table.Th>
              </Table.Tr>
            </Table.Tfoot>
          </Table>
        </Table.ScrollContainer>
      )}
    </Stack>
  )
}
