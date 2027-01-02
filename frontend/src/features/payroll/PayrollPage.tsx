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
  Textarea,
  TextInput,
  Title,
} from '@mantine/core'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router'

import { apiFetch } from '../../api/client.ts'
import type { LedgerAccount } from '../../api/ledger-types.ts'
import type { PayrollRun, PayrollSummary } from '../../api/planning-types.ts'
import { can } from '../../api/types.ts'
import { ApprovalBar } from '../../components/ApprovalBar.tsx'
import { DeleteButton } from '../../components/DeleteButton.tsx'
import { FormError } from '../../components/FormError.tsx'
import { VoidDialog } from '../../components/VoidDialog.tsx'
import { formatDate, todayIso } from '../../utils/dates.ts'
import { formatMoney } from '../../utils/money.ts'
import { documentLabel } from '../../utils/numbering.ts'
import { useOrganisation } from '../auth/auth-context.ts'
import { postableAccounts, useAccounts, useLedgerKey } from '../ledger/ledger-api.ts'
import { parsePayLines } from './payroll-csv.ts'

const COLORS = { draft: 'yellow', posted: 'teal', void: 'red' } as const

function options(accounts: LedgerAccount[], types: LedgerAccount['type'][]) {
  return [
    { value: '', label: 'Choose an account' },
    ...accounts
      .filter((account) => types.includes(account.type))
      .map((account) => ({ value: String(account.id), label: `${account.code} ${account.name}` })),
  ]
}

/** Payroll runs taken in from an HR system or typed in, checked, then posted. */
export function PayrollPage() {
  const organisation = useOrganisation()
  const queryClient = useQueryClient()
  const key = useLedgerKey()
  const canEdit = can(organisation, 'ledger', 'draft')
  const money = (value: string) => formatMoney(value, organisation.base_currency)
  const runs = useQuery({
    queryKey: key('payroll'),
    queryFn: () => apiFetch<PayrollSummary[]>('/payroll/runs'),
  })
  const [openId, setOpenId] = useState<number | null>(null)
  const [adding, setAdding] = useState(false)
  const refresh = () => queryClient.invalidateQueries({ queryKey: key() })

  return (
    <Stack gap="xl">
      <Stack>
        <Group justify="space-between" align="flex-start">
          <div>
            <Title order={2}>Payroll</Title>
            <Text c="dimmed" maw={660}>
              Pay is worked out in your HR or payroll system. Each run arrives here as a
              draft, sent by that system or pasted in, and is posted to the books once you
              have checked it.
            </Text>
          </div>
          {canEdit && <Button onClick={() => setAdding(true)}>New payroll run</Button>}
        </Group>
        <FormError error={runs.error} />
        {runs.isPending && <Loader aria-label="Loading payroll runs" />}
        {runs.data?.length === 0 && <Text c="dimmed">No payroll runs yet.</Text>}
        {runs.data && runs.data.length > 0 && (
          <Table.ScrollContainer minWidth={760}>
            <Table verticalSpacing="sm" highlightOnHover>
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>Run</Table.Th>
                  <Table.Th>Period</Table.Th>
                  <Table.Th>From</Table.Th>
                  <Table.Th ta="right">People</Table.Th>
                  <Table.Th ta="right">Gross</Table.Th>
                  <Table.Th ta="right">Net pay</Table.Th>
                  <Table.Th />
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {runs.data.map((run) => (
                  <Table.Tr key={run.id}>
                    <Table.Td>
                      <Anchor component="button" type="button" onClick={() => setOpenId(run.id)}>
                        {run.number === null ? 'Draft' : documentLabel('payroll', run.number)}
                      </Anchor>
                    </Table.Td>
                    <Table.Td>
                      {formatDate(run.period_start)} to {formatDate(run.period_end)}
                    </Table.Td>
                    <Table.Td>{run.source}</Table.Td>
                    <Table.Td ta="right">{run.employees}</Table.Td>
                    <Table.Td ta="right">{money(run.gross)}</Table.Td>
                    <Table.Td ta="right">{money(run.net)}</Table.Td>
                    <Table.Td>
                      <Badge color={COLORS[run.status]} variant="light">
                        {run.status}
                      </Badge>
                    </Table.Td>
                  </Table.Tr>
                ))}
              </Table.Tbody>
            </Table>
          </Table.ScrollContainer>
        )}
      </Stack>

      {openId !== null && (
        <RunDetail
          key={openId}
          runId={openId}
          onChanged={refresh}
          onDeleted={async () => {
            setOpenId(null)
            await refresh()
          }}
        />
      )}

      <Modal opened={adding} onClose={() => setAdding(false)} title="New payroll run" size="lg">
        <NewRun
          onDone={async (run) => {
            setAdding(false)
            await refresh()
            setOpenId(run.id)
          }}
        />
      </Modal>
    </Stack>
  )
}

function NewRun({ onDone }: { onDone: (run: PayrollRun) => Promise<void> }) {
  const today = todayIso()
  const [start, setStart] = useState(`${today.slice(0, 8)}01`)
  const [end, setEnd] = useState(today)
  const [payDate, setPayDate] = useState(today)
  const [text, setText] = useState('')
  const parsed = parsePayLines(text)
  const create = useMutation({
    mutationFn: () =>
      apiFetch<PayrollRun>('/payroll/runs', {
        method: 'POST',
        body: { period_start: start, period_end: end, pay_date: payDate, lines: parsed.lines },
      }),
    onSuccess: onDone,
  })
  return (
    <Stack>
      <FormError error={create.error} />
      <SimpleGrid cols={{ base: 1, sm: 3 }}>
        <TextInput
          label="Period from"
          type="date"
          value={start}
          onChange={(event) => setStart(event.currentTarget.value)}
        />
        <TextInput
          label="Period to"
          type="date"
          value={end}
          onChange={(event) => setEnd(event.currentTarget.value)}
        />
        <TextInput
          label="Pay date"
          description="The date of the journal entry."
          type="date"
          value={payDate}
          onChange={(event) => setPayDate(event.currentTarget.value)}
        />
      </SimpleGrid>
      <Textarea
        label="Pay lines"
        description="One person a line: code, name, gross, deductions, employer cost. Paste from a spreadsheet or an export."
        placeholder={'EMP-1, Sam Lee, 3000, 600, 300'}
        autosize
        minRows={5}
        maxRows={14}
        value={text}
        onChange={(event) => setText(event.currentTarget.value)}
        error={parsed.problems[0]}
      />
      <Group justify="space-between">
        <Text size="sm" c="dimmed" role="status">
          {parsed.lines.length === 0
            ? 'No lines yet.'
            : `${parsed.lines.length} ${parsed.lines.length === 1 ? 'person' : 'people'} read.`}
        </Text>
        <Button
          disabled={parsed.lines.length === 0 || parsed.problems.length > 0 || !start || !end || !payDate}
          loading={create.isPending}
          onClick={() => create.mutate()}
        >
          Save as a draft
        </Button>
      </Group>
    </Stack>
  )
}

interface DetailProps {
  runId: number
  onChanged: () => Promise<void>
  onDeleted: () => Promise<void>
}

function RunDetail({ runId, onChanged, onDeleted }: DetailProps) {
  const organisation = useOrganisation()
  const key = useLedgerKey()
  const canEdit = can(organisation, 'ledger', 'draft')
  const canPost = can(organisation, 'ledger', 'post')
  const money = (value: string) => formatMoney(value, organisation.base_currency)
  const accounts = postableAccounts(useAccounts().data ?? [])
  const byCode = (code: string) => String(accounts.find((a) => a.code === code)?.id ?? '')
  const run = useQuery({
    queryKey: key('payroll', runId),
    queryFn: () => apiFetch<PayrollRun>(`/payroll/runs/${runId}`),
  })
  const [posting, setPosting] = useState(false)
  const [voiding, setVoiding] = useState(false)
  // Salaries, accrued expenses and the bank account in the default chart.
  const [chosen, setChosen] = useState<Record<string, string>>({})
  const value = (field: string, code: string) => chosen[field] ?? byCode(code)
  const picked = {
    salary_account_id: value('salary_account_id', '6000'),
    employer_cost_account_id: value('employer_cost_account_id', '6000'),
    liability_account_id: value('liability_account_id', '2200'),
    net_pay_account_id: value('net_pay_account_id', '1010'),
  }
  const done = async () => {
    setPosting(false)
    setVoiding(false)
    await onChanged()
  }
  const post = useMutation({
    mutationFn: () =>
      apiFetch(`/payroll/runs/${runId}/post`, {
        method: 'POST',
        body: Object.fromEntries(Object.entries(picked).map(([field, id]) => [field, Number(id)])),
      }),
    onSuccess: done,
  })
  const voidRun = useMutation({
    mutationFn: (entryDate: string) =>
      apiFetch(`/payroll/runs/${runId}/void`, { method: 'POST', body: { entry_date: entryDate } }),
    onSuccess: done,
  })
  const remove = useMutation({
    mutationFn: () => apiFetch(`/payroll/runs/${runId}`, { method: 'DELETE' }),
    onSuccess: onDeleted,
  })

  if (run.isPending) return <Loader aria-label="Loading payroll run" />
  if (run.error) return <FormError error={run.error} />
  const data = run.data
  const label = data.number === null ? 'Draft payroll run' : `Payroll ${documentLabel('payroll', data.number)}`
  const select = (field: keyof typeof picked, text: string, types: LedgerAccount['type'][], help?: string) => (
    <NativeSelect
      label={text}
      description={help}
      data={options(accounts, types)}
      value={picked[field]}
      onChange={(event) => setChosen({ ...chosen, [field]: event.currentTarget.value })}
    />
  )

  return (
    <Stack>
      <Group justify="space-between" align="flex-start">
        <div>
          <Group gap="sm">
            <Title order={3}>{label}</Title>
            <Badge color={COLORS[data.status]} variant="light">
              {data.status}
            </Badge>
          </Group>
          <Text c="dimmed">
            {formatDate(data.period_start)} to {formatDate(data.period_end)} · paid{' '}
            {formatDate(data.pay_date)} · from {data.source}
            {data.external_id && ` (${data.external_id})`}
          </Text>
          {data.journal_entry_id !== null && (
            <Text c="dimmed">
              Posted as{' '}
              <Anchor component={Link} to={`/ledger/entries/${data.journal_entry_id}`}>
                a journal entry
              </Anchor>
              .
            </Text>
          )}
        </div>
        <Group gap="xs">
          {data.status === 'draft' && canPost && (
            <Button onClick={() => setPosting(true)}>Post to the books</Button>
          )}
          {data.status === 'draft' && canEdit && (
            <DeleteButton pending={remove.isPending} onConfirm={() => remove.mutate()} />
          )}
          {data.status === 'posted' && canPost && (
            <Button
              variant="subtle"
              color="red"
              onClick={() => {
                voidRun.reset()
                setVoiding(true)
              }}
            >
              Void
            </Button>
          )}
        </Group>
      </Group>
      <FormError error={remove.error} />
      {data.status === 'draft' && <ApprovalBar kind="payroll" documentId={data.id} />}
      <Table.ScrollContainer minWidth={680}>
        <Table verticalSpacing="xs" aria-label="Pay lines">
          <Table.Thead>
            <Table.Tr>
              <Table.Th>Code</Table.Th>
              <Table.Th>Name</Table.Th>
              <Table.Th ta="right">Gross</Table.Th>
              <Table.Th ta="right">Deductions</Table.Th>
              <Table.Th ta="right">Net pay</Table.Th>
              <Table.Th ta="right">Employer cost</Table.Th>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {data.lines.map((line) => (
              <Table.Tr key={line.id}>
                <Table.Td>{line.employee_code}</Table.Td>
                <Table.Td>{line.employee_name}</Table.Td>
                <Table.Td ta="right">{money(line.gross)}</Table.Td>
                <Table.Td ta="right">{money(line.deductions)}</Table.Td>
                <Table.Td ta="right">{money(line.net)}</Table.Td>
                <Table.Td ta="right">{money(line.employer_cost)}</Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
          <Table.Tfoot>
            <Table.Tr>
              <Table.Th colSpan={2}>Total</Table.Th>
              <Table.Th ta="right">{money(data.gross)}</Table.Th>
              <Table.Th ta="right">{money(data.deductions)}</Table.Th>
              <Table.Th ta="right">{money(data.net)}</Table.Th>
              <Table.Th ta="right">{money(data.employer_cost)}</Table.Th>
            </Table.Tr>
          </Table.Tfoot>
        </Table>
      </Table.ScrollContainer>

      <Modal opened={posting} onClose={() => setPosting(false)} title="Post payroll to the books" size="lg">
        <Stack>
          <FormError error={post.error} />
          <Text>
            {money(data.gross)} of gross pay and {money(data.employer_cost)} of employer costs
            are expenses. {money(data.net)} is net pay.
          </Text>
          <SimpleGrid cols={{ base: 1, sm: 2 }}>
            {select('salary_account_id', 'Gross pay goes to', ['expense'])}
            {select('employer_cost_account_id', 'Employer costs go to', ['expense'])}
            {select(
              'liability_account_id',
              'Deductions and employer costs are owed in',
              ['liability'],
              'What is due to the tax office and others.',
            )}
            {select(
              'net_pay_account_id',
              'Net pay comes from',
              ['asset', 'liability'],
              'The bank if it is paid now, or a liability if it is paid later.',
            )}
          </SimpleGrid>
          <Group justify="flex-end">
            <Button
              disabled={Object.values(picked).some((id) => id === '')}
              loading={post.isPending}
              onClick={() => post.mutate()}
            >
              Post payroll
            </Button>
          </Group>
        </Stack>
      </Modal>
      <VoidDialog
        opened={voiding}
        onClose={() => setVoiding(false)}
        title={`Void ${label.toLowerCase()}`}
        pending={voidRun.isPending}
        error={voidRun.error}
        onConfirm={(entryDate) => voidRun.mutate(entryDate)}
      >
        Voiding reverses the journal entry. The run stays on record as void.
      </VoidDialog>
    </Stack>
  )
}
