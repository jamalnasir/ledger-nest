import {
  Alert,
  Anchor,
  Badge,
  Button,
  Group,
  Loader,
  SimpleGrid,
  Stack,
  Table,
  Text,
  TextInput,
} from '@mantine/core'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router'

import { apiFetch } from '../../api/client.ts'
import type { Anomaly, Client, Consolidation, Forecast, LatePayer } from '../../api/insight-types.ts'
import { FormError } from '../../components/FormError.tsx'
import { formatDate, todayIso } from '../../utils/dates.ts'
import { formatMoney } from '../../utils/money.ts'
import { useAuth, useOrganisation } from '../auth/auth-context.ts'
import { isRate } from '../ledger/currency.ts'
import { useLedgerKey } from '../ledger/ledger-api.ts'

const TYPE_LABELS = {
  asset: 'Assets',
  liability: 'Liabilities',
  equity: 'Equity',
  income: 'Income',
  expense: 'Expenses',
} as const

/** The companies of the organisation added together. */
export function ConsolidationPage() {
  const organisation = useOrganisation()
  const key = useLedgerKey()
  const base = organisation.base_currency
  const [dateTo, setDateTo] = useState(todayIso)
  const [typed, setTyped] = useState<Record<string, string>>({})
  const foreign = [
    ...new Set(organisation.companies.map((c) => c.base_currency).filter((c) => c !== base)),
  ]
  const ready = foreign.every((currency) => isRate(typed[currency] ?? ''))
  const rates = foreign.map((currency) => `${currency}:${(typed[currency] ?? '').trim()}`).join(',')
  const report = useQuery({
    queryKey: key('consolidation', dateTo, rates),
    queryFn: () =>
      apiFetch<Consolidation>(
        `/insights/consolidation?date_to=${dateTo}${rates ? `&rates=${rates}` : ''}`,
      ),
    enabled: ready && dateTo !== '',
    placeholderData: keepPreviousData,
  })
  const money = (value: string) => formatMoney(value, base)
  const data = report.data

  return (
    <>
      <Text c="dimmed" maw={680}>
        Every company of the organisation added together in {base}, account by account.
        Accounts are matched by their code. Accounts marked as between companies of the
        group are shown in grey and left out of the totals. Another currency is converted
        at one rate.
      </Text>
      <Group align="flex-end">
        <TextInput
          label="As of"
          type="date"
          value={dateTo}
          onChange={(event) => setDateTo(event.currentTarget.value)}
        />
        {foreign.map((currency) => (
          <TextInput
            key={currency}
            label={`1 ${currency} in ${base}`}
            inputMode="decimal"
            w={150}
            value={typed[currency] ?? ''}
            onChange={(event) => setTyped({ ...typed, [currency]: event.currentTarget.value })}
          />
        ))}
      </Group>
      {!ready && <Text c="dimmed">Enter a rate for each other currency to see the report.</Text>}
      <FormError error={report.error} />
      {report.isLoading && <Loader aria-label="Loading report" />}
      {data && Number(data.elimination_difference) !== 0 && (
        <Alert color="yellow" variant="light" title="The companies do not agree">
          The accounts between companies differ by {money(data.elimination_difference)}: one
          company records more owed or sold than the other records owing or buying. Until
          they agree, the totals below do not balance.
        </Alert>
      )}
      {data && (
        <Table.ScrollContainer minWidth={720}>
          <Table verticalSpacing="xs" aria-label="Consolidated balances">
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Account</Table.Th>
                {data.companies.map((company) => (
                  <Table.Th key={company.id} ta="right">
                    {company.name}
                  </Table.Th>
                ))}
                <Table.Th ta="right">Together</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {(Object.keys(TYPE_LABELS) as (keyof typeof TYPE_LABELS)[]).map((type) => [
                <Table.Tr key={type}>
                  <Table.Th colSpan={data.companies.length + 1}>{TYPE_LABELS[type]}</Table.Th>
                  <Table.Th ta="right">{money(data.totals[type] ?? '0')}</Table.Th>
                </Table.Tr>,
                ...data.rows
                  .filter((row) => row.type === type)
                  .map((row) => (
                    <Table.Tr key={`${type}-${row.code}`} c={row.eliminated ? 'dimmed' : undefined}>
                      <Table.Td>
                        {row.code} {row.name}
                        {row.eliminated && ' (between companies, left out)'}
                      </Table.Td>
                      {row.amounts.map((amount, index) => (
                        <Table.Td key={data.companies[index].id} ta="right">
                          {Number(amount) === 0 ? '' : money(amount)}
                        </Table.Td>
                      ))}
                      <Table.Td ta="right">{money(row.total)}</Table.Td>
                    </Table.Tr>
                  )),
              ])}
            </Table.Tbody>
            <Table.Tfoot>
              <Table.Tr>
                <Table.Th>Profit since {formatDate(data.date_from)}</Table.Th>
                {data.companies.map((company) => (
                  <Table.Th key={company.id} ta="right">
                    {money(company.profit)}
                  </Table.Th>
                ))}
                <Table.Th ta="right">{money(data.profit)}</Table.Th>
              </Table.Tr>
            </Table.Tfoot>
          </Table>
        </Table.ScrollContainer>
      )}
    </>
  )
}

const RATINGS = {
  on_time: ['teal', 'pays on time'],
  late: ['yellow', 'pays late'],
  very_late: ['red', 'pays very late'],
} as const

/** Cash expected over the coming weeks, and the customers who pay late. */
export function ForecastPage() {
  const organisation = useOrganisation()
  const key = useLedgerKey()
  const money = (value: string) => formatMoney(value, organisation.base_currency)
  const forecast = useQuery({
    queryKey: key('forecast'),
    queryFn: () => apiFetch<Forecast>('/insights/forecast'),
  })
  const payers = useQuery({
    queryKey: key('late-payers'),
    queryFn: () => apiFetch<LatePayer[]>('/insights/late-payers'),
  })
  const data = forecast.data

  return (
    <>
      <Text c="dimmed" maw={680}>
        What is in the bank, plus open invoices when each customer usually pays, less open
        bills on their due dates and loan instalments. It knows only what is in the books:
        not sales still to come, payroll or tax payments.
      </Text>
      <FormError error={forecast.error ?? payers.error} />
      {forecast.isPending && <Loader aria-label="Loading forecast" />}
      {data && (
        <>
          <SimpleGrid cols={{ base: 2, sm: 4 }} maw={820}>
            {[
              ['In the bank now', money(data.opening_cash)],
              ['Expected in', money(data.receivables)],
              ['Expected out', money(String(Number(data.payables) + Number(data.loan_payments)))],
              ['Lowest point', `${money(data.lowest_balance)} · ${formatDate(data.lowest_week)}`],
            ].map(([label, value]) => (
              <div key={label}>
                <Text size="sm" c="dimmed">
                  {label}
                </Text>
                <Text fw={600}>{value}</Text>
              </div>
            ))}
          </SimpleGrid>
          {Number(data.lowest_balance) < 0 && (
            <Alert color="red" variant="light" title="Cash runs out">
              On these figures the bank balance goes below zero in the week of{' '}
              {formatDate(data.lowest_week)}.
            </Alert>
          )}
          <Table.ScrollContainer minWidth={560}>
            <Table verticalSpacing="xs" maw={720} aria-label="Cash forecast">
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>Week of</Table.Th>
                  <Table.Th ta="right">In</Table.Th>
                  <Table.Th ta="right">Out</Table.Th>
                  <Table.Th ta="right">Balance after</Table.Th>
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {data.weeks.map((week) => (
                  <Table.Tr key={week.week_start}>
                    <Table.Td>{formatDate(week.week_start)}</Table.Td>
                    <Table.Td ta="right">{Number(week.inflow) ? money(week.inflow) : ''}</Table.Td>
                    <Table.Td ta="right">{Number(week.outflow) ? money(week.outflow) : ''}</Table.Td>
                    <Table.Td ta="right" c={Number(week.balance) < 0 ? 'red' : undefined}>
                      {money(week.balance)}
                    </Table.Td>
                  </Table.Tr>
                ))}
              </Table.Tbody>
            </Table>
          </Table.ScrollContainer>
        </>
      )}
      {payers.data && payers.data.length > 0 && (
        <Table.ScrollContainer minWidth={560}>
          <Table verticalSpacing="xs" maw={820} aria-label="How customers pay">
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Customer</Table.Th>
                <Table.Th ta="right">Days late, on average</Table.Th>
                <Table.Th ta="right">Owes now</Table.Th>
                <Table.Th ta="right">Overdue</Table.Th>
                <Table.Th />
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {payers.data.map((row) => (
                <Table.Tr key={row.customer_id}>
                  <Table.Td>{row.customer_name}</Table.Td>
                  <Table.Td ta="right">
                    {row.payments_counted === 0 ? 'no payments yet' : row.average_days_late}
                  </Table.Td>
                  <Table.Td ta="right">{money(row.open)}</Table.Td>
                  <Table.Td ta="right">{Number(row.overdue) ? money(row.overdue) : ''}</Table.Td>
                  <Table.Td>
                    {row.payments_counted > 0 && (
                      <Badge color={RATINGS[row.rating][0]} variant="light">
                        {RATINGS[row.rating][1]}
                      </Badge>
                    )}
                  </Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </Table.ScrollContainer>
      )}
    </>
  )
}

const KINDS: Record<string, string> = {
  weekend: 'Weekend',
  round_amount: 'Round amount',
  backdated: 'Backdated',
  large: 'Unusually large',
  duplicate_bill: 'Possible duplicate',
  control_account: 'Control account',
}
const SOURCES: Record<string, string> = {
  invoice: '/sales/invoices',
  bill: '/purchases/bills',
  expense: '/purchases/expenses',
}

/** Entries of the last three months that a rule found worth a second look. */
export function AnomaliesPage() {
  const organisation = useOrganisation()
  const key = useLedgerKey()
  const found = useQuery({
    queryKey: key('anomalies'),
    queryFn: () => apiFetch<Anomaly[]>('/insights/anomalies'),
  })
  return (
    <>
      <Text c="dimmed" maw={680}>
        Entries of the last 90 days that stand out: manual entries on a weekend, for a round
        amount or straight to a control account, entries posted long after their date,
        amounts far above what an account usually sees, and a vendor billing the same amount
        twice in a week. Nothing here is wrong by itself; each is worth a look.
      </Text>
      <FormError error={found.error} />
      {found.isPending && <Loader aria-label="Loading" />}
      {found.data?.length === 0 && <Text c="dimmed">Nothing stands out.</Text>}
      {found.data && found.data.length > 0 && (
        <Table.ScrollContainer minWidth={720}>
          <Table verticalSpacing="sm" aria-label="Entries to check">
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Date</Table.Th>
                <Table.Th>Why</Table.Th>
                <Table.Th>What was noticed</Table.Th>
                <Table.Th ta="right">Amount</Table.Th>
                <Table.Th />
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {found.data.map((row, index) => {
                const source = row.source_type ? SOURCES[row.source_type] : undefined
                const path =
                  source && row.source_id !== null
                    ? `${source}/${row.source_id}`
                    : row.entry_id !== null
                      ? `/ledger/entries/${row.entry_id}`
                      : null
                return (
                  <Table.Tr key={`${row.kind}-${row.entry_id}-${index}`}>
                    <Table.Td>{formatDate(row.entry_date)}</Table.Td>
                    <Table.Td>
                      <Badge variant="light" color="orange">
                        {KINDS[row.kind] ?? row.kind}
                      </Badge>
                    </Table.Td>
                    <Table.Td>{row.detail}</Table.Td>
                    <Table.Td ta="right">{formatMoney(row.amount, organisation.base_currency)}</Table.Td>
                    <Table.Td>
                      {path && (
                        <Anchor component={Link} to={path}>
                          Open
                        </Anchor>
                      )}
                    </Table.Td>
                  </Table.Tr>
                )
              })}
            </Table.Tbody>
          </Table>
        </Table.ScrollContainer>
      )}
    </>
  )
}

/** Every organisation the person belongs to, with what needs attention in each. */
export function ClientsPage() {
  const { organisation, switchOrganisation } = useAuth()
  const clients = useQuery({
    queryKey: ['accountant-clients'],
    queryFn: () => apiFetch<Client[]>('/accountant/clients'),
  })
  return (
    <Stack>
      <div>
        <Text fz="h2" fw={700} component="h2" m={0}>
          My organisations
        </Text>
        <Text c="dimmed" maw={680}>
          Every organisation you are a member of, with what is waiting in each. For an
          accountant who looks after several clients, this is the place to start the day.
        </Text>
      </div>
      <FormError error={clients.error} />
      {clients.isPending && <Loader aria-label="Loading organisations" />}
      {clients.data && (
        <Table.ScrollContainer minWidth={860}>
          <Table verticalSpacing="sm" aria-label="Organisations">
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Organisation</Table.Th>
                <Table.Th>Your role</Table.Th>
                <Table.Th ta="right">Cash</Table.Th>
                <Table.Th ta="right">Overdue to them</Table.Th>
                <Table.Th ta="right">Overdue by them</Table.Th>
                <Table.Th>Waiting</Table.Th>
                <Table.Th>Last entry</Table.Th>
                <Table.Th />
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {clients.data.map((client) => {
                const money = (value: string) => formatMoney(value, client.currency)
                const waiting = [
                  client.drafts && `${client.drafts} drafts`,
                  client.unmatched_bank_lines && `${client.unmatched_bank_lines} bank lines`,
                  client.pending_approvals && `${client.pending_approvals} approvals`,
                ].filter(Boolean)
                return (
                  <Table.Tr key={client.organisation_id}>
                    <Table.Td>{client.organisation_name}</Table.Td>
                    <Table.Td>{client.role}</Table.Td>
                    <Table.Td ta="right">{money(client.cash)}</Table.Td>
                    <Table.Td ta="right">
                      {Number(client.receivables_overdue) ? money(client.receivables_overdue) : ''}
                    </Table.Td>
                    <Table.Td ta="right">
                      {Number(client.payables_overdue) ? money(client.payables_overdue) : ''}
                    </Table.Td>
                    <Table.Td>{waiting.length ? waiting.join(', ') : 'Nothing'}</Table.Td>
                    <Table.Td>
                      {client.last_entry_date ? formatDate(client.last_entry_date) : 'None yet'}
                    </Table.Td>
                    <Table.Td ta="right">
                      {client.organisation_id === organisation?.id ? (
                        <Badge variant="light">open now</Badge>
                      ) : (
                        <Button
                          size="compact-sm"
                          variant="default"
                          aria-label={`Open ${client.organisation_name}`}
                          onClick={() => switchOrganisation(client.organisation_id)}
                        >
                          Open
                        </Button>
                      )}
                    </Table.Td>
                  </Table.Tr>
                )
              })}
            </Table.Tbody>
          </Table>
        </Table.ScrollContainer>
      )}
    </Stack>
  )
}
