import {
  Anchor,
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
  Title,
} from '@mantine/core'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router'

import { apiFetch } from '../../api/client.ts'
import type { LedgerAccount } from '../../api/ledger-types.ts'
import type { Loan, LoanSummary } from '../../api/planning-types.ts'
import { can } from '../../api/types.ts'
import { FormError } from '../../components/FormError.tsx'
import { VoidDialog } from '../../components/VoidDialog.tsx'
import { formatDate, todayIso } from '../../utils/dates.ts'
import { isAmount, toUnits } from '../../utils/decimal.ts'
import { formatMoney } from '../../utils/money.ts'
import { useOrganisation } from '../auth/auth-context.ts'
import { postableAccounts, useAccounts, useLedgerKey } from './ledger-api.ts'

function options(accounts: LedgerAccount[], type: LedgerAccount['type'], none?: string) {
  return [
    { value: '', label: none ?? 'Choose an account' },
    ...accounts
      .filter((account) => account.type === type)
      .map((account) => ({ value: String(account.id), label: `${account.code} ${account.name}` })),
  ]
}

/** Loans taken, with their repayment schedules. */
export function LoansPage() {
  const organisation = useOrganisation()
  const queryClient = useQueryClient()
  const key = useLedgerKey()
  const canPost = can(organisation, 'ledger', 'post')
  const money = (value: string) => formatMoney(value, organisation.base_currency)
  const accounts = postableAccounts(useAccounts().data ?? [])
  const loans = useQuery({ queryKey: key('loans'), queryFn: () => apiFetch<LoanSummary[]>('/loans') })
  const [openId, setOpenId] = useState<number | null>(null)
  const [adding, setAdding] = useState(false)
  const refresh = () => queryClient.invalidateQueries({ queryKey: key() })

  return (
    <Stack gap="xl">
      <Stack>
        <Group justify="space-between" align="flex-start">
          <Text c="dimmed" maw={620}>
            Money borrowed and paid back in equal monthly instalments. Each instalment you
            pay is split into what repays the loan and what is interest.
          </Text>
          {canPost && <Button onClick={() => setAdding(true)}>New loan</Button>}
        </Group>
        <FormError error={loans.error} />
        {loans.isPending && <Loader aria-label="Loading loans" />}
        {loans.data?.length === 0 && <Text c="dimmed">No loans on file.</Text>}
        {loans.data && loans.data.length > 0 && (
          <Table.ScrollContainer minWidth={720}>
            <Table verticalSpacing="sm" highlightOnHover>
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>Loan</Table.Th>
                  <Table.Th>Lender</Table.Th>
                  <Table.Th ta="right">Borrowed</Table.Th>
                  <Table.Th ta="right">Still owed</Table.Th>
                  <Table.Th>Paid</Table.Th>
                  <Table.Th>Next due</Table.Th>
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {loans.data.map((loan) => (
                  <Table.Tr key={loan.id}>
                    <Table.Td>
                      <Anchor component="button" type="button" onClick={() => setOpenId(loan.id)}>
                        {loan.name}
                      </Anchor>
                    </Table.Td>
                    <Table.Td>{loan.lender}</Table.Td>
                    <Table.Td ta="right">{money(loan.principal)}</Table.Td>
                    <Table.Td ta="right">{money(loan.outstanding)}</Table.Td>
                    <Table.Td>
                      {loan.paid_instalments} of {loan.term_months}
                    </Table.Td>
                    <Table.Td>
                      {loan.next_due ? (
                        formatDate(loan.next_due)
                      ) : (
                        <Badge color="teal" variant="light">
                          repaid
                        </Badge>
                      )}
                    </Table.Td>
                  </Table.Tr>
                ))}
              </Table.Tbody>
            </Table>
          </Table.ScrollContainer>
        )}
      </Stack>

      {openId !== null && (
        <LoanSchedule
          key={openId}
          loanId={openId}
          accounts={accounts}
          canPost={canPost}
          onChanged={refresh}
          onDeleted={async () => {
            setOpenId(null)
            await refresh()
          }}
        />
      )}

      <Modal opened={adding} onClose={() => setAdding(false)} title="New loan" size="lg">
        {/* The form starts from the usual accounts, so it waits for the chart. */}
        {accounts.length === 0 && <Loader aria-label="Loading accounts" />}
        {accounts.length > 0 && (
        <LoanForm
          accounts={accounts}
          onDone={async (loan) => {
            setAdding(false)
            await refresh()
            setOpenId(loan.id)
          }}
        />
        )}
      </Modal>
    </Stack>
  )
}

function LoanForm({ accounts, onDone }: { accounts: LedgerAccount[]; onDone: (loan: Loan) => Promise<void> }) {
  const byCode = (code: string) => String(accounts.find((a) => a.code === code)?.id ?? '')
  const [values, setValues] = useState({
    name: '',
    lender: '',
    principal: '',
    annual_rate: '',
    term_months: '12',
    start_date: todayIso(),
    // Loans payable, bank charges and the bank account in the default chart.
    liability_account_id: byCode('2300'),
    interest_account_id: byCode('6600'),
    deposit_account_id: byCode('1010'),
  })
  const set = (field: keyof typeof values) => (event: { currentTarget: { value: string } }) =>
    setValues({ ...values, [field]: event.currentTarget.value })
  const valid =
    values.name.trim() !== '' &&
    isAmount(values.principal) &&
    toUnits(values.principal) > 0n &&
    (values.annual_rate.trim() === '' || isAmount(values.annual_rate)) &&
    /^[1-9]\d{0,2}$/.test(values.term_months) &&
    values.start_date !== '' &&
    values.liability_account_id !== '' &&
    values.interest_account_id !== ''
  const create = useMutation({
    mutationFn: () =>
      apiFetch<Loan>('/loans', {
        method: 'POST',
        body: {
          name: values.name.trim(),
          lender: values.lender.trim() || null,
          principal: values.principal,
          annual_rate: values.annual_rate.trim() || '0',
          term_months: Number(values.term_months),
          start_date: values.start_date,
          liability_account_id: Number(values.liability_account_id),
          interest_account_id: Number(values.interest_account_id),
          deposit_account_id: values.deposit_account_id ? Number(values.deposit_account_id) : null,
        },
      }),
    onSuccess: onDone,
  })
  return (
    <Stack>
      <FormError error={create.error} />
      <SimpleGrid cols={{ base: 1, sm: 2 }}>
        <TextInput label="Name" value={values.name} onChange={set('name')} />
        <TextInput label="Lender" description="Optional" value={values.lender} onChange={set('lender')} />
        <TextInput
          label="Amount borrowed"
          inputMode="decimal"
          value={values.principal}
          onChange={set('principal')}
        />
        <TextInput
          label="Interest, percent a year"
          description="Empty for an interest-free loan."
          inputMode="decimal"
          value={values.annual_rate}
          onChange={set('annual_rate')}
        />
        <TextInput
          label="Months to repay"
          inputMode="numeric"
          value={values.term_months}
          onChange={set('term_months')}
        />
        <TextInput
          label="Received on"
          description="The first instalment falls a month later."
          type="date"
          value={values.start_date}
          onChange={set('start_date')}
        />
        <NativeSelect
          label="Loan account"
          description="The liability that holds what is still owed."
          data={options(accounts, 'liability')}
          value={values.liability_account_id}
          onChange={set('liability_account_id')}
        />
        <NativeSelect
          label="Interest account"
          data={options(accounts, 'expense')}
          value={values.interest_account_id}
          onChange={set('interest_account_id')}
        />
        <NativeSelect
          label="Money received into"
          description="Posts the money to this account. Choose none for a loan already in the books."
          data={options(accounts, 'asset', 'None: already in the books')}
          value={values.deposit_account_id}
          onChange={set('deposit_account_id')}
        />
      </SimpleGrid>
      <Group justify="flex-end">
        <Button disabled={!valid} loading={create.isPending} onClick={() => create.mutate()}>
          Save loan
        </Button>
      </Group>
    </Stack>
  )
}

interface ScheduleProps {
  loanId: number
  accounts: LedgerAccount[]
  canPost: boolean
  onChanged: () => Promise<void>
  onDeleted: () => Promise<void>
}

function LoanSchedule({ loanId, accounts, canPost, onChanged, onDeleted }: ScheduleProps) {
  const organisation = useOrganisation()
  const key = useLedgerKey()
  const money = (value: string) => formatMoney(value, organisation.base_currency)
  const loan = useQuery({
    queryKey: key('loans', loanId),
    queryFn: () => apiFetch<Loan>(`/loans/${loanId}`),
  })
  const [paying, setPaying] = useState(false)
  const [dialog, setDialog] = useState<'void' | 'delete' | null>(null)
  const [paidOn, setPaidOn] = useState(todayIso)
  const [fromId, setFromId] = useState('')
  const from = fromId || String(accounts.find((a) => a.code === '1010')?.id ?? '')
  const done = async () => {
    setPaying(false)
    setDialog(null)
    await onChanged()
  }
  const pay = useMutation({
    mutationFn: () =>
      apiFetch(`/loans/${loanId}/payments`, {
        method: 'POST',
        body: { payment_date: paidOn, paid_from_account_id: Number(from) },
      }),
    onSuccess: done,
  })
  const undo = useMutation({
    mutationFn: (entryDate: string) =>
      apiFetch(
        dialog === 'delete' ? `/loans/${loanId}/delete` : `/loans/${loanId}/payments/void-last`,
        { method: 'POST', body: { entry_date: entryDate } },
      ),
    onSuccess: dialog === 'delete' ? onDeleted : done,
  })

  if (loan.isPending) return <Loader aria-label="Loading loan" />
  if (loan.error) return <FormError error={loan.error} />
  const data = loan.data
  const next = data.schedule.find((row) => row.paid_on === null)

  return (
    <Stack>
      <Group justify="space-between" align="flex-start">
        <div>
          <Title order={3}>{data.name}</Title>
          <Text c="dimmed">
            {money(data.principal)} at {Number(data.annual_rate)}% over {data.term_months} months ·{' '}
            {money(data.total_interest)} of interest in all · {money(data.outstanding)} still owed
          </Text>
        </div>
        {canPost && (
          <Group gap="xs">
            {next && (
              <Button onClick={() => setPaying(true)}>Pay instalment {next.instalment}</Button>
            )}
            {data.paid_instalments > 0 ? (
              <Button variant="subtle" color="red" onClick={() => setDialog('void')}>
                Void last payment
              </Button>
            ) : (
              <Button variant="subtle" color="red" onClick={() => setDialog('delete')}>
                Delete loan
              </Button>
            )}
          </Group>
        )}
      </Group>
      <Table.ScrollContainer minWidth={680}>
        <Table verticalSpacing="xs" aria-label="Repayment schedule">
          <Table.Thead>
            <Table.Tr>
              <Table.Th>No.</Table.Th>
              <Table.Th>Due</Table.Th>
              <Table.Th ta="right">Payment</Table.Th>
              <Table.Th ta="right">Repays</Table.Th>
              <Table.Th ta="right">Interest</Table.Th>
              <Table.Th ta="right">Owed after</Table.Th>
              <Table.Th>Paid</Table.Th>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {data.schedule.map((row) => (
              <Table.Tr key={row.instalment}>
                <Table.Td>{row.instalment}</Table.Td>
                <Table.Td>{formatDate(row.due_date)}</Table.Td>
                <Table.Td ta="right">{money(row.payment)}</Table.Td>
                <Table.Td ta="right">{money(row.principal)}</Table.Td>
                <Table.Td ta="right">{money(row.interest)}</Table.Td>
                <Table.Td ta="right">{money(row.balance)}</Table.Td>
                <Table.Td>
                  {row.paid_on && row.journal_entry_id !== null && (
                    <Anchor component={Link} to={`/ledger/entries/${row.journal_entry_id}`}>
                      {formatDate(row.paid_on)}
                    </Anchor>
                  )}
                </Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      </Table.ScrollContainer>

      <Modal
        opened={paying}
        onClose={() => setPaying(false)}
        title={next ? `Pay instalment ${next.instalment}` : ''}
      >
        {next && (
          <Stack>
            <FormError error={pay.error} />
            <Text>
              {money(next.payment)}: {money(next.principal)} repays the loan and{' '}
              {money(next.interest)} is interest.
            </Text>
            <TextInput
              label="Paid on"
              type="date"
              value={paidOn}
              onChange={(event) => setPaidOn(event.currentTarget.value)}
            />
            <NativeSelect
              label="Paid from"
              data={options(accounts, 'asset')}
              value={from}
              onChange={(event) => setFromId(event.currentTarget.value)}
            />
            <Group justify="flex-end">
              <Button disabled={!from || !paidOn} loading={pay.isPending} onClick={() => pay.mutate()}>
                Record payment
              </Button>
            </Group>
          </Stack>
        )}
      </Modal>
      <VoidDialog
        opened={dialog !== null}
        onClose={() => setDialog(null)}
        title={dialog === 'delete' ? `Delete ${data.name}` : 'Void the last payment'}
        pending={undo.isPending}
        error={undo.error}
        onConfirm={(entryDate) => undo.mutate(entryDate)}
      >
        {dialog === 'delete'
          ? 'The loan is removed, and the entry for the money received is reversed.'
          : 'The journal entry of the newest instalment is reversed, and it is due again.'}
      </VoidDialog>
    </Stack>
  )
}
