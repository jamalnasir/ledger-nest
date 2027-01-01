import { Anchor, Card, Group, Loader, SimpleGrid, Stack, Text, Title } from '@mantine/core'
import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router'

import { apiFetch } from '../../api/client.ts'
import { FormError } from '../../components/FormError.tsx'
import { formatDate, todayIso } from '../../utils/dates.ts'
import { formatMoney } from '../../utils/money.ts'
import { useOrganisation } from '../auth/auth-context.ts'
import { useLedgerKey } from '../ledger/ledger-api.ts'

interface Month {
  month: string
  income: string
  expenses: string
}

interface Dashboard {
  as_of: string
  cash: string
  bank_accounts: number
  unmatched_statement_lines: number
  receivables: string
  receivables_overdue: string
  payables: string
  payables_overdue: string
  draft_invoices: number
  draft_bills: number
  draft_entries: number
  year_start: string
  income: string
  expenses: string
  net_profit: string
  months: Month[]
}

interface FigureProps {
  label: string
  value: string
  note?: string
  /** Shown in red, for something that needs attention. */
  warning?: boolean
  to: string
}

function Figure({ label, value, note, warning = false, to }: FigureProps) {
  return (
    <Card withBorder component={Link} to={to} style={{ textDecoration: 'none' }}>
      <Text size="sm" c="dimmed">
        {label}
      </Text>
      <Text fz={26} fw={600}>
        {value}
      </Text>
      {note && (
        <Text size="sm" c={warning ? 'red' : 'dimmed'}>
          {note}
        </Text>
      )}
    </Card>
  )
}

/** Income and expenses of the last months as two bars each, scaled to the largest. */
function MonthBars({ months, money }: { months: Month[]; money: (value: string) => string }) {
  const largest = Math.max(...months.flatMap((m) => [Number(m.income), Number(m.expenses)]), 1)
  const height = (value: string) => `${Math.max((Number(value) / largest) * 120, 2)}px`
  const name = (iso: string) => {
    const [year, month] = iso.split('-').map(Number)
    return new Date(year, month - 1, 1).toLocaleDateString(undefined, { month: 'short' })
  }
  return (
    <Group align="flex-end" gap="sm" wrap="nowrap" style={{ overflowX: 'auto' }}>
      {months.map((month) => (
        <Stack key={month.month} gap={4} align="center">
          <Group
            align="flex-end"
            gap={4}
            h={124}
            wrap="nowrap"
            role="img"
            aria-label={`${name(month.month)}: income ${money(month.income)}, expenses ${money(month.expenses)}`}
          >
            <div
              title={`Income ${money(month.income)}`}
              style={{
                width: 14,
                height: height(month.income),
                background: 'var(--mantine-color-green-6)',
                borderRadius: 3,
              }}
            />
            <div
              title={`Expenses ${money(month.expenses)}`}
              style={{
                width: 14,
                height: height(month.expenses),
                background: 'var(--mantine-color-orange-6)',
                borderRadius: 3,
              }}
            />
          </Group>
          <Text size="xs" c="dimmed">
            {name(month.month)}
          </Text>
        </Stack>
      ))}
    </Group>
  )
}

export function DashboardPage() {
  const organisation = useOrganisation()
  const key = useLedgerKey()
  const dashboard = useQuery({
    // Today where the user is, which near midnight is not the server's day.
    queryKey: key('dashboard', todayIso()),
    queryFn: () => apiFetch<Dashboard>(`/reports/dashboard?as_of=${todayIso()}`),
  })
  const money = (value: string) => formatMoney(value, organisation.base_currency)
  const data = dashboard.data

  const todo = data
    ? [
        {
          count: data.unmatched_statement_lines,
          label: 'bank statement lines to match',
          to: '/banking',
        },
        { count: data.draft_invoices, label: 'draft invoices and credit notes', to: '/sales' },
        { count: data.draft_bills, label: 'draft bills and vendor credits', to: '/purchases' },
        { count: data.draft_entries, label: 'draft journal entries', to: '/ledger' },
      ].filter((item) => item.count > 0)
    : []

  return (
    <Stack>
      <div>
        <Title order={2}>{organisation.name}</Title>
        <Text c="dimmed">
          {data ? `Where things stand on ${formatDate(data.as_of)}` : 'Overview'} · amounts in{' '}
          {organisation.base_currency}
        </Text>
      </div>
      <FormError error={dashboard.error} />
      {dashboard.isPending && <Loader aria-label="Loading overview" />}
      {data && (
        <>
          <SimpleGrid cols={{ base: 1, xs: 2, lg: 4 }}>
            <Figure
              label="Cash"
              value={money(data.cash)}
              note={
                data.bank_accounts === 0
                  ? 'Add your bank accounts under Banking'
                  : `In ${data.bank_accounts} bank ${data.bank_accounts === 1 ? 'account' : 'accounts'}`
              }
              to="/banking"
            />
            <Figure
              label="Customers owe you"
              value={money(data.receivables)}
              note={
                Number(data.receivables_overdue) > 0
                  ? `${money(data.receivables_overdue)} is overdue`
                  : 'Nothing is overdue'
              }
              warning={Number(data.receivables_overdue) > 0}
              to="/reports/aged-receivables"
            />
            <Figure
              label="You owe vendors"
              value={money(data.payables)}
              note={
                Number(data.payables_overdue) > 0
                  ? `${money(data.payables_overdue)} is overdue`
                  : 'Nothing is overdue'
              }
              warning={Number(data.payables_overdue) > 0}
              to="/reports/aged-payables"
            />
            <Figure
              label={data.net_profit.startsWith('-') ? 'Loss this year' : 'Profit this year'}
              value={money(data.net_profit.replace('-', ''))}
              note={`Since ${formatDate(data.year_start)}`}
              warning={data.net_profit.startsWith('-')}
              to="/reports/profit-and-loss"
            />
          </SimpleGrid>

          <SimpleGrid cols={{ base: 1, md: 2 }}>
            <Card withBorder>
              <Stack gap="sm">
                <Group justify="space-between">
                  <Text fw={600}>Income and expenses</Text>
                  <Text size="sm" c="dimmed">
                    <span style={{ color: 'var(--mantine-color-green-6)' }}>■</span> income{' '}
                    <span style={{ color: 'var(--mantine-color-orange-6)' }}>■</span> expenses
                  </Text>
                </Group>
                <MonthBars months={data.months} money={money} />
                <Text size="sm" c="dimmed">
                  This year so far: income {money(data.income)}, expenses {money(data.expenses)}.
                </Text>
              </Stack>
            </Card>
            <Card withBorder>
              <Stack gap="sm">
                <Text fw={600}>Waiting for you</Text>
                {todo.length === 0 && <Text c="dimmed">Nothing. Everything is up to date.</Text>}
                {todo.map((item) => (
                  <Anchor key={item.to} component={Link} to={item.to}>
                    {item.count} {item.label}
                  </Anchor>
                ))}
              </Stack>
            </Card>
          </SimpleGrid>
        </>
      )}
    </Stack>
  )
}
