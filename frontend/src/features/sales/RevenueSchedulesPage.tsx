import {
  Badge,
  Button,
  Group,
  Loader,
  Modal,
  NativeSelect,
  SimpleGrid,
  Stack,
  Table,
  Text,
  TextInput,
} from '@mantine/core'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'

import { apiFetch } from '../../api/client.ts'
import type { RevenueSchedule } from '../../api/insight-types.ts'
import type { InvoiceSummary } from '../../api/sales-types.ts'
import { can } from '../../api/types.ts'
import { FormError } from '../../components/FormError.tsx'
import { VoidDialog } from '../../components/VoidDialog.tsx'
import { formatDate, todayIso } from '../../utils/dates.ts'
import { fromUnits, isAmount, toUnits } from '../../utils/decimal.ts'
import { formatMoney } from '../../utils/money.ts'
import { documentLabel } from '../../utils/numbering.ts'
import { useOrganisation } from '../auth/auth-context.ts'
import { postableAccounts, useAccounts, useLedgerKey } from '../ledger/ledger-api.ts'

const COLORS = { active: 'blue', done: 'teal', cancelled: 'gray' } as const

/** The last day of a month given as "2027-03". */
function monthEnd(month: string): string {
  const [year, number] = month.split('-').map(Number)
  const day = new Date(Date.UTC(year, number, 0)).getUTCDate()
  return `${month}-${String(day).padStart(2, '0')}`
}

/** Income invoiced up front and earned over the months that follow. */
export function RevenueSchedulesPage() {
  const organisation = useOrganisation()
  const queryClient = useQueryClient()
  const key = useLedgerKey()
  const canPost = can(organisation, 'sales', 'post')
  const money = (value: string) => formatMoney(value, organisation.base_currency)
  const schedules = useQuery({
    queryKey: key('revenue-schedules'),
    queryFn: () => apiFetch<RevenueSchedule[]>('/revenue-schedules'),
  })
  const [adding, setAdding] = useState(false)
  const [ending, setEnding] = useState<RevenueSchedule | null>(null)
  const [month, setMonth] = useState(() => todayIso().slice(0, 7))
  const [told, setTold] = useState('')
  const refresh = () => queryClient.invalidateQueries({ queryKey: key() })
  const recognise = useMutation({
    mutationFn: () =>
      apiFetch<{ schedules: number; amount: string }>('/revenue-schedules/recognise', {
        method: 'POST',
        body: { period_end: monthEnd(month) },
      }),
    onSuccess: async (done) => {
      setTold(`Recognised ${money(done.amount)} on ${done.schedules} schedule${done.schedules === 1 ? '' : 's'}.`)
      await refresh()
    },
  })
  const end = useMutation({
    mutationFn: (entryDate: string) =>
      apiFetch(`/revenue-schedules/${ending?.id}/cancel`, {
        method: 'POST',
        body: { entry_date: entryDate },
      }),
    onSuccess: async () => {
      setEnding(null)
      await refresh()
    },
  })

  return (
    <>
      <Group justify="space-between" align="flex-start">
        <Text c="dimmed" maw={620}>
          When an invoice covers months to come, such as a yearly subscription, hold its income
          back and recognise a share each month. Until then it sits as a liability.
        </Text>
        {canPost && <Button onClick={() => setAdding(true)}>New schedule</Button>}
      </Group>
      <FormError error={schedules.error ?? recognise.error} />
      {canPost && (
        <Group align="flex-end">
          <TextInput
            label="Recognise up to the end of"
            type="month"
            value={month}
            onChange={(event) => setMonth(event.currentTarget.value)}
          />
          <Button
            variant="default"
            disabled={!/^\d{4}-\d{2}$/.test(month)}
            loading={recognise.isPending}
            onClick={() => recognise.mutate()}
          >
            Recognise income
          </Button>
          {recognise.isSuccess && (
            <Text size="sm" c="dimmed" role="status" pb={6}>
              {told}
            </Text>
          )}
        </Group>
      )}
      {schedules.isPending && <Loader aria-label="Loading schedules" />}
      {schedules.data?.length === 0 && <Text c="dimmed">No schedules yet.</Text>}
      {schedules.data && schedules.data.length > 0 && (
        <Table.ScrollContainer minWidth={820}>
          <Table verticalSpacing="sm" aria-label="Revenue schedules">
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Invoice</Table.Th>
                <Table.Th>Customer</Table.Th>
                <Table.Th>Over</Table.Th>
                <Table.Th ta="right">Amount</Table.Th>
                <Table.Th ta="right">Recognised</Table.Th>
                <Table.Th ta="right">Still held back</Table.Th>
                <Table.Th w={150} />
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {schedules.data.map((schedule) => (
                <Table.Tr key={schedule.id}>
                  <Table.Td>{schedule.invoice_number}</Table.Td>
                  <Table.Td>{schedule.customer_name}</Table.Td>
                  <Table.Td>
                    {schedule.months} months from {formatDate(schedule.start_date)}
                  </Table.Td>
                  <Table.Td ta="right">{money(schedule.amount)}</Table.Td>
                  <Table.Td ta="right">{money(schedule.recognised)}</Table.Td>
                  <Table.Td ta="right">{money(schedule.deferred)}</Table.Td>
                  <Table.Td ta="right">
                    {schedule.status === 'active' && canPost ? (
                      <Button
                        variant="subtle"
                        color="red"
                        size="compact-sm"
                        aria-label={`End the schedule for ${schedule.invoice_number}`}
                        onClick={() => {
                          end.reset()
                          setEnding(schedule)
                        }}
                      >
                        End
                      </Button>
                    ) : (
                      <Badge color={COLORS[schedule.status]} variant="light">
                        {schedule.status}
                      </Badge>
                    )}
                  </Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </Table.ScrollContainer>
      )}
      <Modal opened={adding} onClose={() => setAdding(false)} title="New revenue schedule" size="lg">
        <ScheduleForm
          onDone={async () => {
            setAdding(false)
            await refresh()
          }}
        />
      </Modal>
      <VoidDialog
        opened={ending !== null}
        onClose={() => setEnding(null)}
        title={ending ? `End the schedule for ${ending.invoice_number}` : ''}
        pending={end.isPending}
        error={end.error}
        confirmLabel="End schedule"
        onConfirm={(entryDate) => end.mutate(entryDate)}
      >
        What is still held back is recognised as income on the date you give, and the
        schedule stops.
      </VoidDialog>
    </>
  )
}

function ScheduleForm({ onDone }: { onDone: () => Promise<void> }) {
  const accounts = postableAccounts(useAccounts().data ?? [])
  const invoices = useQuery({
    queryKey: ['schedule-invoices'],
    queryFn: () =>
      apiFetch<{ items: InvoiceSummary[] }>('/sales/invoices?kind=invoice&status=posted&limit=100').then(
        (page) => page.items,
      ),
  })
  const [invoiceId, setInvoiceId] = useState('')
  const [incomeId, setIncomeId] = useState('')
  const [deferredId, setDeferredId] = useState('')
  const [typedAmount, setTypedAmount] = useState<string | null>(null)
  const [start, setStart] = useState(todayIso)
  const [months, setMonths] = useState('12')
  const invoice = invoices.data?.find((item) => String(item.id) === invoiceId)
  // The whole invoice without tax, unless another amount is typed.
  const amount = typedAmount ?? (invoice ? fromUnits(toUnits(invoice.base_total) - toUnits(invoice.tax_total)) : '')
  const income = incomeId || String(accounts.find((a) => a.code === '4000')?.id ?? '')
  const valid =
    invoiceId !== '' &&
    income !== '' &&
    deferredId !== '' &&
    isAmount(amount) &&
    toUnits(amount) > 0n &&
    /^[1-9]\d{0,2}$/.test(months) &&
    start !== ''
  const create = useMutation({
    mutationFn: () =>
      apiFetch('/revenue-schedules', {
        method: 'POST',
        body: {
          invoice_id: Number(invoiceId),
          income_account_id: Number(income),
          deferred_account_id: Number(deferredId),
          amount,
          start_date: start,
          months: Number(months),
        },
      }),
    onSuccess: onDone,
  })
  const options = (type: 'income' | 'liability') => [
    { value: '', label: 'Choose an account' },
    ...accounts
      .filter((account) => account.type === type)
      .map((account) => ({ value: String(account.id), label: `${account.code} ${account.name}` })),
  ]

  return (
    <Stack>
      <FormError error={create.error ?? invoices.error} />
      <NativeSelect
        label="Invoice"
        description="A posted invoice whose income is earned over time."
        data={[
          { value: '', label: 'Choose an invoice' },
          ...(invoices.data ?? []).map((item) => ({
            value: String(item.id),
            label: `${documentLabel('invoice', item.number)} · ${item.customer_name} · ${item.total}`,
          })),
        ]}
        value={invoiceId}
        onChange={(event) => {
          setInvoiceId(event.currentTarget.value)
          setTypedAmount(null)
        }}
      />
      <SimpleGrid cols={{ base: 1, sm: 2 }}>
        <NativeSelect
          label="Income account"
          description="The account the invoice's line went to."
          data={options('income')}
          value={income}
          onChange={(event) => setIncomeId(event.currentTarget.value)}
        />
        <NativeSelect
          label="Held back in"
          description="A liability account, such as deferred revenue."
          data={options('liability')}
          value={deferredId}
          onChange={(event) => setDeferredId(event.currentTarget.value)}
        />
        <TextInput
          label="Amount to hold back"
          description="Without tax, in your own currency."
          inputMode="decimal"
          value={amount}
          onChange={(event) => setTypedAmount(event.currentTarget.value)}
        />
        <TextInput
          label="Months to earn it over"
          inputMode="numeric"
          value={months}
          onChange={(event) => setMonths(event.currentTarget.value)}
        />
        <TextInput
          label="Earned from"
          description="The first month's share belongs to the month of this day."
          type="date"
          value={start}
          onChange={(event) => setStart(event.currentTarget.value)}
        />
      </SimpleGrid>
      <Group justify="flex-end">
        <Button disabled={!valid} loading={create.isPending} onClick={() => create.mutate()}>
          Hold back and schedule
        </Button>
      </Group>
    </Stack>
  )
}
