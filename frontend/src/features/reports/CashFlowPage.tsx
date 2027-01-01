import { Alert, Anchor, Group, Loader, Table, Text, TextInput } from '@mantine/core'
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router'

import { apiFetch } from '../../api/client.ts'
import type { CashFlow, ReportLine } from '../../api/ledger-types.ts'
import { FormError } from '../../components/FormError.tsx'
import { ReportActions } from '../../components/ReportActions.tsx'
import { csvAmount, downloadCsv } from '../../utils/csv.ts'
import { todayIso } from '../../utils/dates.ts'
import { formatMoney } from '../../utils/money.ts'
import { useOrganisation } from '../auth/auth-context.ts'
import { useLedgerKey } from '../ledger/ledger-api.ts'
import { ReportSection } from './ReportSection.tsx'

export function CashFlowPage() {
  const organisation = useOrganisation()
  const key = useLedgerKey()
  const [from, setFrom] = useState(() => `${todayIso().slice(0, 4)}-01-01`)
  const [to, setTo] = useState(todayIso)
  const valid = from !== '' && to !== '' && from <= to

  const report = useQuery({
    queryKey: key('cash-flow', from, to),
    queryFn: () => apiFetch<CashFlow>(`/reports/cash-flow?date_from=${from}&date_to=${to}`),
    enabled: valid,
  })
  const money = (value: string) => formatMoney(value, organisation.base_currency)
  const data = report.data

  const download = () => {
    if (!data) return
    const section = (title: string, lines: ReportLine[]) =>
      lines.map((line) => [title, line.code, line.name, csvAmount(line.amount)])
    downloadCsv(`cash-flow-${from}-to-${to}.csv`, [
      ['Section', 'Code', 'Line', `${from} to ${to}`],
      ['Operating', '', 'Net profit', csvAmount(data.net_profit)],
      ...section('Operating', data.operating),
      ['Operating', '', 'Cash from operating activities', csvAmount(data.total_operating)],
      ...section('Investing', data.investing),
      ['Investing', '', 'Cash from investing activities', csvAmount(data.total_investing)],
      ...section('Financing', data.financing),
      ['Financing', '', 'Cash from financing activities', csvAmount(data.total_financing)],
      ['', '', 'Change in cash', csvAmount(data.net_change)],
      ['', '', 'Cash at the start', csvAmount(data.opening_cash)],
      ['', '', 'Cash at the end', csvAmount(data.closing_cash)],
    ])
  }

  return (
    <>
      <Group justify="space-between" align="flex-end">
        <Text c="dimmed" maw={460}>
          How cash changed between two dates, starting from profit. A positive line brought
          cash in; a negative line used it. Cash is the total of your bank accounts.
        </Text>
        <Group align="flex-end" className="no-print">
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
      <ReportActions onDownload={download} disabled={!data} />

      <FormError error={report.error} />
      {report.isPending && valid && <Loader aria-label="Loading cash flow" />}
      {data?.cash_accounts === 0 && (
        <Alert color="yellow" variant="light">
          No bank accounts are set up, so the statement has no cash to follow. Add your bank and
          cash accounts under{' '}
          <Anchor component={Link} to="/banking">
            Banking
          </Anchor>
          .
        </Alert>
      )}
      {data && data.cash_accounts > 0 && (
        <Table.ScrollContainer minWidth={480}>
          <Table verticalSpacing="sm">
            <ReportSection
              title="Operating activities"
              lines={data.operating}
              extra={[{ label: 'Net profit', amount: data.net_profit }]}
              totalLabel="Cash from operating activities"
              total={data.total_operating}
              money={money}
            />
            <ReportSection
              title="Investing activities"
              lines={data.investing}
              totalLabel="Cash from investing activities"
              total={data.total_investing}
              money={money}
            />
            <ReportSection
              title="Financing activities"
              lines={data.financing}
              totalLabel="Cash from financing activities"
              total={data.total_financing}
              money={money}
            />
            <Table.Tfoot>
              <Table.Tr>
                <Table.Th colSpan={2}>Change in cash</Table.Th>
                <Table.Th ta="right">{money(data.net_change)}</Table.Th>
              </Table.Tr>
              <Table.Tr>
                <Table.Td colSpan={2}>Cash at the start</Table.Td>
                <Table.Td ta="right">{money(data.opening_cash)}</Table.Td>
              </Table.Tr>
              <Table.Tr>
                <Table.Th colSpan={2} fz="md">
                  Cash at the end
                </Table.Th>
                <Table.Th ta="right" fz="md">
                  {money(data.closing_cash)}
                </Table.Th>
              </Table.Tr>
            </Table.Tfoot>
          </Table>
        </Table.ScrollContainer>
      )}
    </>
  )
}
