import { Group, Loader, NativeSelect, Table, Text, TextInput } from '@mantine/core'
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'

import { apiFetch } from '../../api/client.ts'
import type { BalanceSheet, ReportLine } from '../../api/ledger-types.ts'
import { FormError } from '../../components/FormError.tsx'
import { ReportActions } from '../../components/ReportActions.tsx'
import { csvAmount, downloadCsv } from '../../utils/csv.ts'
import { addDays, addYears, formatDate, todayIso } from '../../utils/dates.ts'
import { fromUnits, toUnits } from '../../utils/decimal.ts'
import { formatMoney } from '../../utils/money.ts'
import { useOrganisation } from '../auth/auth-context.ts'
import { useLedgerKey } from '../ledger/ledger-api.ts'
import { mergeLines } from './report-lines.ts'
import { ReportSection } from './ReportSection.tsx'

type Compare = 'none' | 'month' | 'year'

/** Adds two amounts that may be negative, such as a loss. */
function add(first: string, second: string): string {
  const units = (value: string) =>
    value.startsWith('-') ? -toUnits(value.slice(1)) : toUnits(value)
  return fromUnits(units(first) + units(second))
}

const isZero = (amount: string) => toUnits(amount.replace('-', '')) === 0n
const isEmpty = (sheet: BalanceSheet) =>
  sheet.assets.length + sheet.liabilities.length + sheet.equity.length === 0 &&
  isZero(sheet.unclosed_earnings)

export function BalanceSheetPage() {
  const organisation = useOrganisation()
  const key = useLedgerKey()
  const [asOf, setAsOf] = useState(todayIso)
  const [compare, setCompare] = useState<Compare>('none')
  // A month earlier: the last day of the month before, when `asOf` is a month end.
  const earlier =
    asOf === '' || compare === 'none'
      ? null
      : compare === 'year'
        ? addYears(asOf, -1)
        : addDays(`${asOf.slice(0, 8)}01`, -1)

  const fetchSheet = (on: string) => apiFetch<BalanceSheet>(`/ledger/balance-sheet?as_of=${on}`)
  const report = useQuery({
    queryKey: key('balance-sheet', asOf),
    queryFn: () => fetchSheet(asOf),
    enabled: asOf !== '',
  })
  const previous = useQuery({
    queryKey: key('balance-sheet', earlier),
    queryFn: () => fetchSheet(earlier ?? ''),
    enabled: earlier !== null,
  })
  const money = (value: string) => formatMoney(value, organisation.base_currency)
  const data = report.data
  const before = earlier === null ? undefined : previous.data
  const empty = data !== undefined && isEmpty(data) && (before === undefined || isEmpty(before))
  const showUnclosed =
    data !== undefined &&
    (!isZero(data.unclosed_earnings) || (before !== undefined && !isZero(before.unclosed_earnings)))

  const download = () => {
    if (!data) return
    const amounts = (now: string, then: string | undefined) =>
      before ? [csvAmount(now), csvAmount(then ?? '0')] : [csvAmount(now)]
    const section = (title: string, now: ReportLine[], then?: ReportLine[]) =>
      mergeLines(now, then).map((line) => [
        title,
        line.code,
        line.name,
        ...amounts(line.amount, line.previous),
      ])
    downloadCsv(`balance-sheet-${asOf}.csv`, [
      ['Section', 'Code', 'Account', asOf, ...(before && earlier ? [earlier] : [])],
      ...section('Assets', data.assets, before?.assets),
      ['Assets', '', 'Total assets', ...amounts(data.total_assets, before?.total_assets)],
      ...section('Liabilities', data.liabilities, before?.liabilities),
      [
        'Liabilities',
        '',
        'Total liabilities',
        ...amounts(data.total_liabilities, before?.total_liabilities),
      ],
      ...section('Equity', data.equity, before?.equity),
      [
        'Equity',
        '',
        'Profit not yet closed to equity',
        ...amounts(data.unclosed_earnings, before?.unclosed_earnings),
      ],
      ['Equity', '', 'Total equity', ...amounts(data.total_equity, before?.total_equity)],
    ])
  }

  return (
    <>
      <Group justify="space-between" align="flex-end">
        <Text c="dimmed" maw={420}>
          What the organisation owns and owes on a date. Assets always equal liabilities plus
          equity.
        </Text>
        <Group align="flex-end" className="no-print">
          <TextInput
            label="As of"
            type="date"
            value={asOf}
            onChange={(event) => setAsOf(event.currentTarget.value)}
          />
          <NativeSelect
            label="Compare with"
            value={compare}
            onChange={(event) => setCompare(event.currentTarget.value as Compare)}
            data={[
              { value: 'none', label: 'Nothing' },
              { value: 'month', label: 'The end of the month before' },
              { value: 'year', label: 'A year earlier' },
            ]}
          />
        </Group>
      </Group>
      <ReportActions onDownload={download} disabled={!data || empty} />

      <FormError error={report.error ?? previous.error} />
      {report.isPending && asOf !== '' && <Loader aria-label="Loading balance sheet" />}
      {empty && <Text c="dimmed">No entries were posted on or before this date.</Text>}
      {data && !empty && (
        <Table.ScrollContainer minWidth={480}>
          <Table verticalSpacing="sm">
            <Table.Thead>
              <Table.Tr>
                <Table.Th colSpan={2} />
                <Table.Th ta="right">{formatDate(asOf)}</Table.Th>
                {before && earlier && (
                  <Table.Th ta="right" c="dimmed">
                    {formatDate(earlier)}
                  </Table.Th>
                )}
              </Table.Tr>
            </Table.Thead>
            <ReportSection
              title="Assets"
              lines={data.assets}
              previous={before?.assets}
              totalLabel="Total assets"
              total={data.total_assets}
              previousTotal={before?.total_assets}
              money={money}
            />
            <ReportSection
              title="Liabilities"
              lines={data.liabilities}
              previous={before?.liabilities}
              totalLabel="Total liabilities"
              total={data.total_liabilities}
              previousTotal={before?.total_liabilities}
              money={money}
            />
            <ReportSection
              title="Equity"
              lines={data.equity}
              previous={before?.equity}
              extra={
                showUnclosed
                  ? [
                      {
                        label: 'Profit not yet closed to equity',
                        amount: data.unclosed_earnings,
                        previous: before?.unclosed_earnings,
                      },
                    ]
                  : []
              }
              totalLabel="Total equity"
              total={data.total_equity}
              previousTotal={before?.total_equity}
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
                {before && (
                  <Table.Th ta="right" fz="md" c="dimmed">
                    {money(add(before.total_liabilities, before.total_equity))}
                  </Table.Th>
                )}
              </Table.Tr>
            </Table.Tfoot>
          </Table>
        </Table.ScrollContainer>
      )}
    </>
  )
}
