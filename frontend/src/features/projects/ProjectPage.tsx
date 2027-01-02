import {
  Anchor,
  Button,
  Checkbox,
  CloseButton,
  Group,
  Loader,
  Modal,
  NativeSelect,
  SimpleGrid,
  Stack,
  Table,
  Text,
  TextInput,
  Title,
} from '@mantine/core'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router'

import { apiFetch } from '../../api/client.ts'
import type { Project, TimeEntry } from '../../api/planning-types.ts'
import type { Invoice } from '../../api/sales-types.ts'
import { can } from '../../api/types.ts'
import { FormError } from '../../components/FormError.tsx'
import { formatDate, todayIso } from '../../utils/dates.ts'
import { isAmount, toUnits } from '../../utils/decimal.ts'
import { formatMoney } from '../../utils/money.ts'
import { useOrganisation } from '../auth/auth-context.ts'
import { formatQuantity } from '../inventory/inventory-api.ts'
import { postableAccounts, useAccounts, useLedgerKey } from '../ledger/ledger-api.ts'

/** One project: its figures, the time recorded on it, and invoicing that time. */
export function ProjectPage() {
  const { projectId } = useParams()
  const organisation = useOrganisation()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const key = useLedgerKey()
  const canEdit = can(organisation, 'sales', 'draft')
  const money = (value: string) => formatMoney(value, organisation.base_currency)
  const path = `/projects/${projectId}`
  const project = useQuery({
    queryKey: key('projects', projectId),
    queryFn: () => apiFetch<Project>(path),
  })
  const time = useQuery({
    queryKey: key('projects', projectId, 'time'),
    queryFn: () => apiFetch<TimeEntry[]>(`${path}/time`),
  })
  const incomeAccounts = postableAccounts(useAccounts().data ?? []).filter(
    (account) => account.type === 'income',
  )
  const refresh = () => queryClient.invalidateQueries({ queryKey: key('projects') })

  const [entry, setEntry] = useState({
    entry_date: todayIso(),
    person: '',
    hours: '',
    description: '',
    billable: true,
  })
  const hoursOk = isAmount(entry.hours) && toUnits(entry.hours) > 0n
  const add = useMutation({
    mutationFn: () =>
      apiFetch(`${path}/time`, {
        method: 'POST',
        body: { ...entry, person: entry.person.trim(), description: entry.description.trim() || null },
      }),
    onSuccess: async () => {
      setEntry({ ...entry, hours: '', description: '' })
      await refresh()
    },
  })
  const remove = useMutation({
    mutationFn: (entryId: number) => apiFetch(`${path}/time/${entryId}`, { method: 'DELETE' }),
    onSuccess: refresh,
  })
  const [invoicing, setInvoicing] = useState(false)
  const [invoiceDate, setInvoiceDate] = useState(todayIso)
  const [accountId, setAccountId] = useState('')
  const account =
    accountId || String((incomeAccounts.find((a) => a.code === '4000') ?? incomeAccounts[0])?.id ?? '')
  const invoice = useMutation({
    mutationFn: () =>
      apiFetch<Invoice>(`${path}/invoice-time`, {
        method: 'POST',
        body: { invoice_date: invoiceDate, account_id: Number(account) },
      }),
    onSuccess: async (draft) => {
      await refresh()
      await navigate(`/sales/invoices/${draft.id}`)
    },
  })

  if (project.isPending) return <Loader aria-label="Loading project" />
  if (project.error) return <FormError error={project.error} />
  const data = project.data
  const unbilled = Number(data.unbilled_amount) > 0

  return (
    <Stack>
      <Group justify="space-between" align="flex-start">
        <div>
          <Title order={2}>
            {data.code} {data.name}
          </Title>
          <Text c="dimmed">
            {data.customer_name ?? 'Internal project'}
            {data.status === 'closed' && ' · closed'}
            {data.hourly_rate && ` · ${money(data.hourly_rate)} an hour`}
          </Text>
        </div>
        {canEdit && unbilled && (
          <Button onClick={() => setInvoicing(true)}>Invoice unbilled time</Button>
        )}
      </Group>
      <SimpleGrid cols={{ base: 2, sm: 4 }} maw={760}>
        {[
          ['Income', money(data.income)],
          ['Costs', data.budget ? `${money(data.costs)} of ${money(data.budget)}` : money(data.costs)],
          ['Profit', money(data.profit)],
          ['Unbilled time', `${formatQuantity(data.unbilled_hours)} h · ${money(data.unbilled_amount)}`],
        ].map(([label, value]) => (
          <div key={label}>
            <Text size="sm" c="dimmed">
              {label}
            </Text>
            <Text fw={600}>{value}</Text>
          </div>
        ))}
      </SimpleGrid>

      <Title order={3}>Time</Title>
      <FormError error={time.error ?? add.error ?? remove.error} />
      {canEdit && data.status === 'active' && (
        <Group align="flex-end">
          <TextInput
            label="Date"
            type="date"
            value={entry.entry_date}
            onChange={(event) => setEntry({ ...entry, entry_date: event.currentTarget.value })}
          />
          <TextInput
            label="Who"
            value={entry.person}
            onChange={(event) => setEntry({ ...entry, person: event.currentTarget.value })}
          />
          <TextInput
            label="Hours"
            inputMode="decimal"
            w={90}
            value={entry.hours}
            onChange={(event) => setEntry({ ...entry, hours: event.currentTarget.value })}
          />
          <TextInput
            label="What was done"
            miw={240}
            value={entry.description}
            onChange={(event) => setEntry({ ...entry, description: event.currentTarget.value })}
          />
          <Checkbox
            label="Billable"
            mb={8}
            checked={entry.billable}
            onChange={(event) => setEntry({ ...entry, billable: event.currentTarget.checked })}
          />
          <Button
            disabled={!hoursOk || !entry.person.trim() || !entry.entry_date}
            loading={add.isPending}
            onClick={() => add.mutate()}
          >
            Add time
          </Button>
        </Group>
      )}
      {time.data?.length === 0 && <Text c="dimmed">No time recorded yet.</Text>}
      {time.data && time.data.length > 0 && (
        <Table.ScrollContainer minWidth={720}>
          <Table verticalSpacing="xs" aria-label="Time entries">
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Date</Table.Th>
                <Table.Th>Who</Table.Th>
                <Table.Th>What was done</Table.Th>
                <Table.Th ta="right">Hours</Table.Th>
                <Table.Th ta="right">Amount</Table.Th>
                <Table.Th>Invoice</Table.Th>
                <Table.Th w={36} />
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {time.data.map((row) => (
                <Table.Tr key={row.id}>
                  <Table.Td>{formatDate(row.entry_date)}</Table.Td>
                  <Table.Td>{row.person}</Table.Td>
                  <Table.Td>{row.description}</Table.Td>
                  <Table.Td ta="right">{formatQuantity(row.hours)}</Table.Td>
                  <Table.Td ta="right">{row.billable ? money(row.amount) : 'not billable'}</Table.Td>
                  <Table.Td>
                    {row.invoice_id !== null && (
                      <Anchor component={Link} to={`/sales/invoices/${row.invoice_id}`}>
                        Open
                      </Anchor>
                    )}
                  </Table.Td>
                  <Table.Td>
                    {canEdit && row.invoice_id === null && (
                      <CloseButton
                        aria-label={`Remove the time of ${formatDate(row.entry_date)}`}
                        onClick={() => remove.mutate(row.id)}
                      />
                    )}
                  </Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </Table.ScrollContainer>
      )}

      <Modal opened={invoicing} onClose={() => setInvoicing(false)} title="Invoice unbilled time">
        <Stack>
          <FormError error={invoice.error} />
          <Text>
            {formatQuantity(data.unbilled_hours)} hours, {money(data.unbilled_amount)}, go on a
            draft invoice to {data.customer_name ?? 'the customer'}, one line for each entry. You
            can change it before posting.
          </Text>
          <TextInput
            label="Invoice date"
            type="date"
            value={invoiceDate}
            onChange={(event) => setInvoiceDate(event.currentTarget.value)}
          />
          <NativeSelect
            label="Income account"
            data={incomeAccounts.map((a) => ({ value: String(a.id), label: `${a.code} ${a.name}` }))}
            value={account}
            onChange={(event) => setAccountId(event.currentTarget.value)}
          />
          <Group justify="flex-end">
            <Button
              disabled={!account || !invoiceDate}
              loading={invoice.isPending}
              onClick={() => invoice.mutate()}
            >
              Make the invoice
            </Button>
          </Group>
        </Stack>
      </Modal>
    </Stack>
  )
}
