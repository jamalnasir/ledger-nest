import { Card, Grid, Group, Loader, SimpleGrid, Stack, Text, Title, UnstyledButton } from '@mantine/core'
import {
  IconArrowsExchange,
  IconBuildingBank,
  IconCash,
  IconChartLine,
  IconChecklist,
  IconFileInvoice,
  IconNotebook,
  IconReceipt2,
  IconReportMoney,
  IconShoppingCart,
  IconTruckDelivery,
  type Icon,
} from '@tabler/icons-react'
import { useQuery } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'

import { apiFetch } from '../../api/client.ts'
import { can } from '../../api/types.ts'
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
  icon: Icon
}

function Figure({ label, value, note, warning = false, to, icon: IconFor }: FigureProps) {
  return (
    <Card withBorder component={Link} to={to} style={{ textDecoration: 'none' }}>
      <Group justify="space-between" align="flex-start" wrap="nowrap">
        <Text size="sm" c="dimmed">
          {label}
        </Text>
        <span className="ln-icon-ring">
          <IconFor size={18} stroke={1.6} />
        </span>
      </Group>
      <Text fz={24} fw={700} mt={6} style={{ fontVariantNumeric: 'tabular-nums' }}>
        {value}
      </Text>
      {note && (
        <Text size="xs" c={warning ? 'red' : 'dimmed'} mt={2}>
          {note}
        </Text>
      )}
    </Card>
  )
}

/**
 * The profit of each of the last months as a filled pill: the track is the largest
 * income of the period, the fill is that month's income, and the label inside is what
 * was left after expenses. The current month is in the accent colour.
 */
function MonthBars({ months, money }: { months: Month[]; money: (value: string) => string }) {
  const largest = Math.max(...months.map((m) => Number(m.income)), 1)
  const name = (iso: string) => {
    const [year, month] = iso.split('-').map(Number)
    return new Date(year, month - 1, 1).toLocaleDateString(undefined, { month: 'short' })
  }
  const short = (value: number) =>
    new Intl.NumberFormat(undefined, { notation: 'compact', maximumFractionDigits: 1 }).format(value)
  return (
    <Group align="flex-end" gap="md" wrap="nowrap" grow>
      {months.map((month, index) => {
        const income = Number(month.income)
        const profit = income - Number(month.expenses)
        const current = index === months.length - 1
        return (
          <Stack key={month.month} gap={8} align="center">
            <div
              role="img"
              aria-label={`${name(month.month)}: income ${money(month.income)}, expenses ${money(month.expenses)}`}
              title={`Income ${money(month.income)} · expenses ${money(month.expenses)}`}
              style={{
                alignItems: 'flex-end',
                background: 'var(--ln-track)',
                borderRadius: 14,
                display: 'flex',
                height: 170,
                maxWidth: 76,
                overflow: 'hidden',
                width: '100%',
              }}
            >
              <div
                style={{
                  alignItems: 'flex-end',
                  background: current ? 'var(--mantine-color-orange-6)' : 'var(--ln-teal)',
                  borderRadius: 14,
                  color: '#fff',
                  fontSize: 11,
                  fontWeight: 600,
                  // A month with no income shows the empty track only.
                  display: income > 0 ? 'flex' : 'none',
                  height: `${Math.max((income / largest) * 100, 18)}%`,
                  justifyContent: 'center',
                  paddingBottom: 8,
                  width: '100%',
                }}
              >
                {income > 0 ? short(profit) : ''}
              </div>
            </div>
            <Text size="xs" c="dimmed">
              {name(month.month)}
            </Text>
          </Stack>
        )
      })}
    </Group>
  )
}

function QuickAction({ to, label, icon: IconFor }: { to: string; label: string; icon: Icon }) {
  return (
    <UnstyledButton component={Link} to={to}>
      <Stack gap={6} align="center">
        <span className="ln-icon-solid">
          <IconFor size={19} stroke={1.6} />
        </span>
        <Text size="xs" ta="center" c="dimmed">
          {label}
        </Text>
      </Stack>
    </UnstyledButton>
  )
}

/** The dashboard draws on every module's figures, so it needs the reports permission. */
export function DashboardPage() {
  const organisation = useOrganisation()
  const { t } = useTranslation()
  if (!can(organisation, 'reports', 'view')) {
    return (
      <Stack gap="xs">
        <Title order={2}>{t('Welcome to {{name}}', { name: organisation.name })}</Title>
        <Text c="dimmed">{t('Pick a section from the menu to start working.')}</Text>
      </Stack>
    )
  }
  return <DashboardContent />
}

function DashboardContent() {
  const organisation = useOrganisation()
  const { t } = useTranslation()
  const key = useLedgerKey()
  const dashboard = useQuery({
    // Today where the user is, which near midnight is not the server's day.
    queryKey: key('dashboard', todayIso()),
    queryFn: () => apiFetch<Dashboard>(`/reports/dashboard?as_of=${todayIso()}`),
  })
  const money = (value: string) => formatMoney(value, organisation.base_currency)
  const data = dashboard.data
  const canWrite = can(organisation, 'sales', 'draft')
  const canPost = can(organisation, 'ledger', 'post')

  const todo = data
    ? [
        {
          count: data.unmatched_statement_lines,
          label: t('Bank statement lines to match'),
          to: '/banking',
        },
        { count: data.draft_invoices, label: t('Draft invoices and credit notes'), to: '/sales' },
        { count: data.draft_bills, label: t('Draft bills and vendor credits'), to: '/purchases' },
        { count: data.draft_entries, label: t('Draft journal entries'), to: '/ledger' },
      ].filter((item) => item.count > 0)
    : []

  return (
    <Stack>
      <div>
        <Title order={2}>{organisation.name}</Title>
        <Text c="dimmed">
          {data
            ? t('Where things stand on {{date}}', { date: formatDate(data.as_of) })
            : t('Overview')}
          {', '}
          {t('amounts in {{currency}}', { currency: organisation.base_currency })}
        </Text>
      </div>
      <FormError error={dashboard.error} />
      {dashboard.isPending && <Loader aria-label={t('Loading overview')} />}
      {data && (
        <>
          <SimpleGrid cols={{ base: 1, xs: 2, lg: 4 }}>
            <Figure
              label={t('Cash')}
              icon={IconCash}
              value={money(data.cash)}
              note={
                data.bank_accounts === 0
                  ? t('Add your bank accounts under Banking')
                  : t('In {{count}} bank account', { count: data.bank_accounts })
              }
              to="/banking"
            />
            <Figure
              label={t('Customers owe you')}
              icon={IconFileInvoice}
              value={money(data.receivables)}
              note={
                Number(data.receivables_overdue) > 0
                  ? t('{{amount}} is overdue', { amount: money(data.receivables_overdue) })
                  : t('Nothing is overdue')
              }
              warning={Number(data.receivables_overdue) > 0}
              to="/reports/aged-receivables"
            />
            <Figure
              label={t('You owe vendors')}
              icon={IconTruckDelivery}
              value={money(data.payables)}
              note={
                Number(data.payables_overdue) > 0
                  ? t('{{amount}} is overdue', { amount: money(data.payables_overdue) })
                  : t('Nothing is overdue')
              }
              warning={Number(data.payables_overdue) > 0}
              to="/reports/aged-payables"
            />
            <Figure
              label={data.net_profit.startsWith('-') ? t('Loss this year') : t('Profit this year')}
              icon={IconChartLine}
              value={money(data.net_profit.replace('-', ''))}
              note={t('Since {{date}}', { date: formatDate(data.year_start) })}
              warning={data.net_profit.startsWith('-')}
              to="/reports/profit-and-loss"
            />
          </SimpleGrid>

          <Grid>
            <Grid.Col span={{ base: 12, md: 8 }}>
              <Card withBorder h="100%">
                <Stack gap="lg">
                  <Group justify="space-between">
                    <Group gap="xs">
                      <IconReportMoney size={18} stroke={1.7} color="var(--mantine-color-orange-6)" />
                      <Text fw={600}>{t('Income by month')}</Text>
                    </Group>
                    <Text size="xs" c="dimmed">
                      {t('The figure in each bar is what was left after expenses')}
                    </Text>
                  </Group>
                  <MonthBars months={data.months} money={money} />
                  <SimpleGrid cols={{ base: 1, xs: 3 }}>
                    {[
                      { label: t('Income this year'), value: data.income },
                      { label: t('Expenses this year'), value: data.expenses },
                      { label: t('Left over'), value: data.net_profit },
                    ].map((item) => (
                      <Card key={item.label} withBorder padding="sm">
                        <Text size="xs" c="dimmed">
                          {item.label}
                        </Text>
                        <Text fw={600}>{money(item.value)}</Text>
                      </Card>
                    ))}
                  </SimpleGrid>
                </Stack>
              </Card>
            </Grid.Col>
            <Grid.Col span={{ base: 12, md: 4 }}>
              <Stack h="100%">
                <Card withBorder>
                  <Stack gap="sm">
                    <Group gap="xs">
                      <IconChecklist size={18} stroke={1.7} color="var(--mantine-color-orange-6)" />
                      <Text fw={600}>{t('Waiting for you')}</Text>
                    </Group>
                    {todo.length === 0 && (
                      <Text c="dimmed" size="sm">
                        {t('Nothing. Everything is up to date.')}
                      </Text>
                    )}
                    {todo.map((item) => (
                      <UnstyledButton key={item.to} component={Link} to={item.to}>
                        <Group justify="space-between" wrap="nowrap">
                          <Text size="sm">{item.label}</Text>
                          <Text fw={700} c="orange.6">
                            {item.count}
                          </Text>
                        </Group>
                      </UnstyledButton>
                    ))}
                  </Stack>
                </Card>
                {canWrite && (
                  <Card withBorder style={{ flex: 1 }}>
                    <Stack gap="md">
                      <Text fw={600}>{t('Quick actions')}</Text>
                      <SimpleGrid cols={2} verticalSpacing="lg">
                        <QuickAction to="/sales/invoices/new" label={t('New invoice')} icon={IconReceipt2} />
                        <QuickAction to="/purchases/bills/new" label={t('New bill')} icon={IconShoppingCart} />
                        <QuickAction to="/ledger/entries/new" label={t('New journal entry')} icon={IconNotebook} />
                        <QuickAction to="/banking" label={t('Match bank lines')} icon={IconBuildingBank} />
                        {canPost && (
                          <>
                            <QuickAction to="/sales/payments/new" label={t('Payment received')} icon={IconCash} />
                            <QuickAction to="/purchases/payments/new" label={t('Pay a vendor')} icon={IconArrowsExchange} />
                          </>
                        )}
                      </SimpleGrid>
                    </Stack>
                  </Card>
                )}
              </Stack>
            </Grid.Col>
          </Grid>
        </>
      )}
    </Stack>
  )
}
