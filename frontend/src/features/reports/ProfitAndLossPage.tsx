import { Group, Loader, NativeSelect, Table, Text, TextInput } from '@mantine/core'
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'

import { apiFetch } from '../../api/client.ts'
import type { ProfitAndLoss } from '../../api/ledger-types.ts'
import { FormError } from '../../components/FormError.tsx'
import { ReportActions } from '../../components/ReportActions.tsx'
import { csvAmount, downloadCsv } from '../../utils/csv.ts'
import { addDays, addYears, daysBetween, formatDate, todayIso } from '../../utils/dates.ts'
import { formatMoney } from '../../utils/money.ts'
import { useOrganisation } from '../auth/auth-context.ts'
import { tagOptions, useBranches, useDepartments, useLedgerKey } from '../ledger/ledger-api.ts'
import { mergeLines } from './report-lines.ts'
import { ReportSection } from './ReportSection.tsx'

type Compare = 'none' | 'previous_period' | 'previous_year'

/** The dates of the period a report is compared with, or null for no comparison. */
function comparisonDates(compare: Compare, from: string, to: string): [string, string] | null {
  if (compare === 'previous_year') return [addYears(from, -1), addYears(to, -1)]
  if (compare === 'previous_period') {
    // The same number of days, ending the day before this period starts.
    const end = addDays(from, -1)
    return [addDays(end, -daysBetween(from, to)), end]
  }
  return null
}

export function ProfitAndLossPage() {
  const organisation = useOrganisation()
  const key = useLedgerKey()
  const [from, setFrom] = useState(() => `${todayIso().slice(0, 4)}-01-01`)
  const [to, setTo] = useState(todayIso)
  const [compare, setCompare] = useState<Compare>('none')
  const [branchId, setBranchId] = useState('')
  const [departmentId, setDepartmentId] = useState('')
  const branches = useBranches().data ?? []
  const departments = useDepartments().data ?? []
  const tags = (branchId ? `&branch_id=${branchId}` : '') + (departmentId ? `&department_id=${departmentId}` : '')
  const valid = from !== '' && to !== '' && from <= to
  const earlier = valid ? comparisonDates(compare, from, to) : null

  const fetchReport = (start: string, end: string) =>
    apiFetch<ProfitAndLoss>(`/ledger/profit-and-loss?date_from=${start}&date_to=${end}${tags}`)
  const report = useQuery({
    queryKey: key('profit-and-loss', from, to, tags),
    queryFn: () => fetchReport(from, to),
    enabled: valid,
  })
  const previous = useQuery({
    queryKey: key('profit-and-loss', earlier?.[0], earlier?.[1], tags),
    queryFn: () => fetchReport(earlier?.[0] ?? '', earlier?.[1] ?? ''),
    enabled: earlier !== null,
  })
  const money = (value: string) => formatMoney(value, organisation.base_currency)
  const data = report.data
  const before = earlier === null ? undefined : previous.data
  const loss = data?.net_profit.startsWith('-') ?? false
  const empty =
    data !== undefined &&
    data.income.length + data.expenses.length === 0 &&
    (before === undefined || before.income.length + before.expenses.length === 0)

  const download = () => {
    if (!data) return
    const amounts = (now: string, then: string | undefined) =>
      before ? [csvAmount(now), csvAmount(then ?? '0')] : [csvAmount(now)]
    const section = (title: string, now: typeof data.income, then?: typeof data.income) =>
      mergeLines(now, then).map((line) => [
        title,
        line.code,
        line.name,
        ...amounts(line.amount, line.previous),
      ])
    downloadCsv(`profit-and-loss-${from}-to-${to}.csv`, [
      ['Section', 'Code', 'Account', `${from} to ${to}`, ...(earlier && before ? [earlier.join(' to ')] : [])],
      ...section('Income', data.income, before?.income),
      ['Income', '', 'Total income', ...amounts(data.total_income, before?.total_income)],
      ...section('Expenses', data.expenses, before?.expenses),
      ['Expenses', '', 'Total expenses', ...amounts(data.total_expenses, before?.total_expenses)],
      ['', '', 'Net profit', ...amounts(data.net_profit, before?.net_profit)],
    ])
  }

  return (
    <>
      <Group justify="space-between" align="flex-end">
        <Text c="dimmed" maw={420}>
          Income less expenses between two dates. Year-end closing entries are left out, so a
          closed year still shows its result.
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
          {branches.length > 0 && (
            <NativeSelect
              label="Branch"
              value={branchId}
              onChange={(event) => setBranchId(event.currentTarget.value)}
              data={tagOptions(branches, branchId, 'All branches')}
            />
          )}
          {departments.length > 0 && (
            <NativeSelect
              label="Department"
              value={departmentId}
              onChange={(event) => setDepartmentId(event.currentTarget.value)}
              data={tagOptions(departments, departmentId, 'All departments')}
            />
          )}
          <NativeSelect
            label="Compare with"
            value={compare}
            onChange={(event) => setCompare(event.currentTarget.value as Compare)}
            data={[
              { value: 'none', label: 'Nothing' },
              { value: 'previous_period', label: 'The period before' },
              { value: 'previous_year', label: 'The same period last year' },
            ]}
          />
        </Group>
      </Group>
      <ReportActions onDownload={download} disabled={!data || empty} />

      <FormError error={report.error ?? previous.error} />
      {report.isPending && valid && <Loader aria-label="Loading profit and loss" />}
      {empty && <Text c="dimmed">No income or expenses were posted in this date range.</Text>}
      {data && !empty && (
        <Table.ScrollContainer minWidth={480}>
          <Table verticalSpacing="sm">
            <Table.Thead>
              <Table.Tr>
                <Table.Th colSpan={2} />
                <Table.Th ta="right">
                  {formatDate(from)} – {formatDate(to)}
                </Table.Th>
                {before && earlier && (
                  <Table.Th ta="right" c="dimmed">
                    {formatDate(earlier[0])} – {formatDate(earlier[1])}
                  </Table.Th>
                )}
              </Table.Tr>
            </Table.Thead>
            <ReportSection
              title="Income"
              lines={data.income}
              previous={before?.income}
              totalLabel="Total income"
              total={data.total_income}
              previousTotal={before?.total_income}
              money={money}
            />
            <ReportSection
              title="Expenses"
              lines={data.expenses}
              previous={before?.expenses}
              totalLabel="Total expenses"
              total={data.total_expenses}
              previousTotal={before?.total_expenses}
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
                {before && (
                  <Table.Th ta="right" fz="md" c="dimmed">
                    {money(before.net_profit)}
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
