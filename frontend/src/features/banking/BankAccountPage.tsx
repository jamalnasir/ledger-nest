import {
  Alert,
  Anchor,
  Badge,
  Button,
  Group,
  Loader,
  Modal,
  NativeSelect,
  Pagination,
  SegmentedControl,
  Stack,
  Table,
  Tabs,
  Text,
  TextInput,
  Title,
} from '@mantine/core'
import { keepPreviousData, useMutation, useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useParams } from 'react-router'

import { apiFetch } from '../../api/client.ts'
import type {
  BankAccount,
  LedgerItem,
  StatementImport,
  StatementLine,
  StatementPage,
} from '../../api/banking-types.ts'
import { can } from '../../api/types.ts'
import { FormError } from '../../components/FormError.tsx'
import { formatDate, todayIso } from '../../utils/dates.ts'
import { formatMoney } from '../../utils/money.ts'
import type { BankSuggestion } from '../../api/ai-types.ts'
import { useAiStatus } from '../ai/ai-api.ts'
import { useOrganisation } from '../auth/auth-context.ts'
import { entryLabel, postableAccounts, useAccounts } from '../ledger/ledger-api.ts'
import { useBankingKey, useRefreshBanking } from './banking-api.ts'
import { ReconcilePanel } from './ReconcilePanel.tsx'

const PAGE_SIZE = 50
const SIGNED = /^-?\d{1,15}(\.\d{1,4})?$/

export function BankAccountPage() {
  const { bankAccountId } = useParams()
  const organisation = useOrganisation()
  const key = useBankingKey()
  const money = (value: string) => formatMoney(value, organisation.base_currency)

  const bank = useQuery({
    queryKey: key('account', bankAccountId),
    queryFn: () => apiFetch<BankAccount>(`/banking/accounts/${bankAccountId}`),
  })
  if (bank.isPending) return <Loader aria-label="Loading bank account" />
  if (bank.error) return <FormError error={bank.error} />
  const data = bank.data

  return (
    <Stack>
      <div>
        <Anchor component={Link} to="/banking" size="sm">
          All bank accounts
        </Anchor>
        <Title order={2}>{data.name}</Title>
        <Text c="dimmed">
          Ledger account{' '}
          <Anchor component={Link} to={`/ledger/accounts/${data.account_id}`}>
            {data.account_code} {data.account_name}
          </Anchor>{' '}
          · balance in the books {money(data.ledger_balance)} ·{' '}
          {data.reconciled_to
            ? `reconciled to ${formatDate(data.reconciled_to)}`
            : 'never reconciled'}
        </Text>
      </div>
      <Tabs defaultValue="statement" keepMounted={false}>
        <Tabs.List>
          <Tabs.Tab value="statement">
            Statement lines
            {data.unmatched_lines > 0 && (
              <Badge ml="xs" color="yellow" variant="light">
                {data.unmatched_lines}
              </Badge>
            )}
          </Tabs.Tab>
          <Tabs.Tab value="reconcile">Reconcile</Tabs.Tab>
        </Tabs.List>
        <Tabs.Panel value="statement" pt="md">
          <StatementPanel bank={data} />
        </Tabs.Panel>
        <Tabs.Panel value="reconcile" pt="md">
          <ReconcilePanel bank={data} />
        </Tabs.Panel>
      </Tabs>
    </Stack>
  )
}

function StatementPanel({ bank }: { bank: BankAccount }) {
  const organisation = useOrganisation()
  const key = useBankingKey()
  const refresh = useRefreshBanking()
  const canEdit = can(organisation, 'banking', 'draft')
  const [filter, setFilter] = useState<'unmatched' | 'all'>('unmatched')
  const [page, setPage] = useState(1)
  const [dialog, setDialog] = useState<'import' | 'add' | null>(null)
  const [matching, setMatching] = useState<StatementLine | null>(null)
  const money = (value: string) => formatMoney(value, organisation.base_currency)

  const lines = useQuery({
    queryKey: key('lines', bank.id, filter, page),
    queryFn: () =>
      apiFetch<StatementPage>(
        `/banking/accounts/${bank.id}/statement-lines?unmatched=${filter === 'unmatched'}` +
          `&limit=${PAGE_SIZE}&offset=${(page - 1) * PAGE_SIZE}`,
      ),
    placeholderData: keepPreviousData,
  })
  const unmatch = useMutation({
    mutationFn: (line: StatementLine) =>
      apiFetch(`/banking/statement-lines/${line.id}/unmatch`, { method: 'POST' }),
    onSuccess: refresh,
  })
  const remove = useMutation({
    mutationFn: (line: StatementLine) =>
      apiFetch(`/banking/statement-lines/${line.id}`, { method: 'DELETE' }),
    onSuccess: refresh,
  })
  const pages = Math.ceil((lines.data?.total ?? 0) / PAGE_SIZE)
  const close = () => {
    setDialog(null)
    setMatching(null)
  }

  return (
    <Stack>
      <Group justify="space-between">
        <SegmentedControl
          aria-label="Show statement lines"
          value={filter}
          onChange={(value) => {
            setFilter(value as 'unmatched' | 'all')
            setPage(1)
          }}
          data={[
            { value: 'unmatched', label: 'To match' },
            { value: 'all', label: 'All' },
          ]}
        />
        {canEdit && (
          <Group>
            <Button variant="default" onClick={() => setDialog('add')}>
              Add line
            </Button>
            <Button onClick={() => setDialog('import')}>Import statement</Button>
          </Group>
        )}
      </Group>

      <FormError error={lines.error ?? unmatch.error ?? remove.error} />
      {lines.isPending && <Loader aria-label="Loading statement lines" />}
      {lines.data?.items.length === 0 && (
        <Text c="dimmed">
          {filter === 'unmatched'
            ? 'Nothing to match. Import a statement, or show all lines.'
            : 'No statement lines yet. Import a CSV file from your bank, or add lines by hand.'}
        </Text>
      )}
      {lines.data && lines.data.items.length > 0 && (
        <Table.ScrollContainer minWidth={720}>
          <Table verticalSpacing="sm">
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Date</Table.Th>
                <Table.Th>Description</Table.Th>
                <Table.Th ta="right">Money in</Table.Th>
                <Table.Th ta="right">Money out</Table.Th>
                <Table.Th>In the books</Table.Th>
                <Table.Th w={150} />
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {lines.data.items.map((line) => {
                const out = line.amount.startsWith('-')
                return (
                  <Table.Tr key={line.id}>
                    <Table.Td>{formatDate(line.line_date)}</Table.Td>
                    <Table.Td>
                      {line.description}
                      {line.reference && (
                        <Text size="sm" c="dimmed">
                          {line.reference}
                        </Text>
                      )}
                    </Table.Td>
                    <Table.Td ta="right">{out ? '' : money(line.amount)}</Table.Td>
                    <Table.Td ta="right">{out ? money(line.amount.slice(1)) : ''}</Table.Td>
                    <Table.Td>
                      {line.match ? (
                        <Anchor component={Link} to={`/ledger/entries/${line.match.entry_id}`}>
                          Entry {entryLabel({ number: line.match.entry_number })}
                        </Anchor>
                      ) : (
                        <Badge color="yellow" variant="light">
                          not matched
                        </Badge>
                      )}
                    </Table.Td>
                    <Table.Td ta="right">
                      {line.locked ? (
                        <Badge color="gray" variant="light">
                          reconciled
                        </Badge>
                      ) : !canEdit ? null : line.match ? (
                        <Button
                          variant="subtle"
                          size="compact-sm"
                          loading={unmatch.isPending && unmatch.variables?.id === line.id}
                          onClick={() => unmatch.mutate(line)}
                        >
                          Unmatch
                        </Button>
                      ) : (
                        <Group gap={4} justify="flex-end" wrap="nowrap">
                          <Button size="compact-sm" onClick={() => setMatching(line)}>
                            Match
                          </Button>
                          <Button
                            variant="subtle"
                            color="red"
                            size="compact-sm"
                            aria-label={`Delete line ${line.description}`}
                            onClick={() => remove.mutate(line)}
                          >
                            Delete
                          </Button>
                        </Group>
                      )}
                    </Table.Td>
                  </Table.Tr>
                )
              })}
            </Table.Tbody>
          </Table>
        </Table.ScrollContainer>
      )}
      {pages > 1 && <Pagination total={pages} value={page} onChange={setPage} />}

      <Modal opened={dialog === 'import'} onClose={close} title="Import a bank statement" size="lg">
        {dialog === 'import' && <ImportForm bank={bank} onDone={refresh} onClose={close} />}
      </Modal>
      <Modal opened={dialog === 'add'} onClose={close} title="Add a statement line">
        {dialog === 'add' && (
          <AddLineForm
            bank={bank}
            onDone={async () => {
              close()
              await refresh()
            }}
          />
        )}
      </Modal>
      <Modal opened={matching !== null} onClose={close} title="Match statement line" size="lg">
        {matching !== null && (
          <MatchForm
            line={matching}
            onDone={async () => {
              close()
              await refresh()
            }}
          />
        )}
      </Modal>
    </Stack>
  )
}

interface ImportProps {
  bank: BankAccount
  onDone: () => Promise<void>
  onClose: () => void
}

function ImportForm({ bank, onDone, onClose }: ImportProps) {
  const [text, setText] = useState('')
  const [fileName, setFileName] = useState('')
  const [dateFormat, setDateFormat] = useState('iso')
  const run = useMutation({
    mutationFn: () =>
      apiFetch<StatementImport>(`/banking/accounts/${bank.id}/import`, {
        method: 'POST',
        body: { csv_text: text, date_format: dateFormat },
      }),
    onSuccess: onDone,
  })

  if (run.data) {
    const { imported, duplicates, locked } = run.data
    return (
      <Stack>
        <Alert color={imported > 0 ? 'green' : 'blue'} variant="light">
          {imported} {imported === 1 ? 'line' : 'lines'} imported.
          {duplicates > 0 && ` ${duplicates} were already there and were skipped.`}
          {locked > 0 && ` ${locked} fall in a reconciled stretch and were left out.`}
        </Alert>
        <Group justify="flex-end">
          <Button onClick={onClose}>Done</Button>
        </Group>
      </Stack>
    )
  }
  return (
    <Stack>
      <Text>
        Choose a CSV file exported from your bank. It needs a header row with a date, a
        description, and either an amount column (negative for money out) or separate columns
        for money in and money out. Lines imported before are skipped.
      </Text>
      <input
        type="file"
        accept=".csv,text/csv"
        aria-label="CSV file"
        onChange={async (event) => {
          const file = event.currentTarget.files?.[0]
          setFileName(file?.name ?? '')
          setText(file ? await file.text() : '')
        }}
      />
      <NativeSelect
        label="How dates are written in the file"
        value={dateFormat}
        onChange={(event) => setDateFormat(event.currentTarget.value)}
        data={[
          { value: 'iso', label: '2027-01-31 (year first)' },
          { value: 'dmy', label: '31/01/2027 (day first)' },
          { value: 'mdy', label: '01/31/2027 (month first)' },
        ]}
      />
      <FormError error={run.error} />
      <Group justify="flex-end">
        <Button variant="default" onClick={onClose}>
          Cancel
        </Button>
        <Button disabled={text === ''} loading={run.isPending} onClick={() => run.mutate()}>
          {fileName ? `Import ${fileName}` : 'Import'}
        </Button>
      </Group>
    </Stack>
  )
}

function AddLineForm({ bank, onDone }: { bank: BankAccount; onDone: () => Promise<void> }) {
  const [lineDate, setLineDate] = useState(todayIso)
  const [description, setDescription] = useState('')
  const [reference, setReference] = useState('')
  const [direction, setDirection] = useState('in')
  const [amount, setAmount] = useState('')
  const valid = lineDate !== '' && description.trim() !== '' && SIGNED.test(amount.trim())
  const save = useMutation({
    mutationFn: () =>
      apiFetch(`/banking/accounts/${bank.id}/statement-lines`, {
        method: 'POST',
        body: {
          line_date: lineDate,
          description: description.trim(),
          reference: reference.trim() || null,
          amount: direction === 'out' ? `-${amount.trim()}` : amount.trim(),
        },
      }),
    onSuccess: onDone,
  })

  return (
    <form
      noValidate
      onSubmit={(event) => {
        event.preventDefault()
        if (valid) save.mutate()
      }}
    >
      <Stack>
        <Text c="dimmed" size="sm">
          For a statement you cannot import. The first line is usually the opening balance.
        </Text>
        <FormError error={save.error} />
        <TextInput
          label="Date"
          type="date"
          value={lineDate}
          onChange={(event) => setLineDate(event.currentTarget.value)}
        />
        <TextInput
          label="Description"
          maxLength={255}
          value={description}
          onChange={(event) => setDescription(event.currentTarget.value)}
        />
        <TextInput
          label="Reference"
          description="Optional"
          maxLength={100}
          value={reference}
          onChange={(event) => setReference(event.currentTarget.value)}
        />
        <Group align="flex-end">
          <SegmentedControl
            aria-label="Direction"
            value={direction}
            onChange={setDirection}
            data={[
              { value: 'in', label: 'Money in' },
              { value: 'out', label: 'Money out' },
            ]}
          />
          <TextInput
            label="Amount"
            inputMode="decimal"
            value={amount}
            onChange={(event) => setAmount(event.currentTarget.value.replace('-', ''))}
          />
        </Group>
        <Group justify="flex-end">
          <Button type="submit" disabled={!valid} loading={save.isPending}>
            Add line
          </Button>
        </Group>
      </Stack>
    </form>
  )
}

function MatchForm({ line, onDone }: { line: StatementLine; onDone: () => Promise<void> }) {
  const organisation = useOrganisation()
  const key = useBankingKey()
  const accounts = useAccounts()
  const canPost = can(organisation, 'banking', 'post')
  const [accountId, setAccountId] = useState('')
  const money = (value: string) => formatMoney(value, organisation.base_currency)
  const out = line.amount.startsWith('-')

  const candidates = useQuery({
    queryKey: key('candidates', line.id),
    queryFn: () => apiFetch<LedgerItem[]>(`/banking/statement-lines/${line.id}/candidates`),
  })
  const match = useMutation({
    mutationFn: (item: LedgerItem) =>
      apiFetch(`/banking/statement-lines/${line.id}/match`, {
        method: 'POST',
        body: { journal_line_id: item.journal_line_id },
      }),
    onSuccess: onDone,
  })
  // AI proposes what the line is. Matching or posting stays a click of the person's.
  const ai = useAiStatus().data
  const suggest = useMutation({
    mutationFn: () =>
      apiFetch<BankSuggestion>(`/ai/bank-lines/${line.id}/suggest`, { method: 'POST' }),
    onSuccess: (suggestion) => {
      if (suggestion.account_id !== null) setAccountId(String(suggestion.account_id))
    },
  })
  const create = useMutation({
    mutationFn: () =>
      apiFetch(`/banking/statement-lines/${line.id}/create-entry`, {
        method: 'POST',
        body: { account_id: Number(accountId) },
      }),
    onSuccess: onDone,
  })

  return (
    <Stack>
      <Text>
        {formatDate(line.line_date)} · {line.description} ·{' '}
        <b>
          {money(out ? line.amount.slice(1) : line.amount)} {out ? 'out' : 'in'}
        </b>
      </Text>
      <FormError error={candidates.error ?? match.error ?? create.error ?? suggest.error} />
      {ai?.enabled && (
        <Group>
          <Button variant="default" size="xs" loading={suggest.isPending} onClick={() => suggest.mutate()}>
            Suggest with AI
          </Button>
          {suggest.data && (
            <Text size="sm" role="status">
              {suggest.data.action === 'match' && 'Suggested: the entry marked below. '}
              {suggest.data.action === 'new_entry' && 'Suggested: a new entry, to the account chosen below. '}
              {suggest.data.action === 'none' && 'No suggestion. '}
              {suggest.data.reason}
            </Text>
          )}
        </Group>
      )}

      <Text fw={600}>Already in the books</Text>
      {candidates.isPending && <Loader aria-label="Looking for entries" />}
      {candidates.data?.length === 0 && (
        <Text c="dimmed">
          No unmatched entry on this bank account is for this amount. If this is a customer or
          vendor payment, record it under Sales or Purchases first, then match it here.
        </Text>
      )}
      {candidates.data && candidates.data.length > 0 && (
        <Table verticalSpacing="xs">
          <Table.Tbody>
            {candidates.data.map((item) => (
              <Table.Tr key={item.journal_line_id}>
                <Table.Td>{formatDate(item.entry_date)}</Table.Td>
                <Table.Td>
                  <Anchor component={Link} to={`/ledger/entries/${item.entry_id}`} target="_blank">
                    {entryLabel({ number: item.entry_number })}
                  </Anchor>{' '}
                  {item.description}
                  {suggest.data?.journal_line_id === item.journal_line_id && (
                    <Badge ml="xs" variant="light">
                      suggested
                    </Badge>
                  )}
                </Table.Td>
                <Table.Td ta="right">
                  <Button
                    size="compact-sm"
                    loading={match.isPending && match.variables === item}
                    onClick={() => match.mutate(item)}
                  >
                    Match
                  </Button>
                </Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      )}

      {canPost && (
        <>
          <Text fw={600}>Not in the books yet</Text>
          <Text c="dimmed" size="sm">
            For bank charges, interest and transfers. A journal entry is posted on{' '}
            {formatDate(line.line_date)} between the bank account and the account you choose.
          </Text>
          <Group align="flex-end">
            <NativeSelect
              label={out ? 'What was it spent on?' : 'Where did it come from?'}
              style={{ flex: 1 }}
              value={accountId}
              onChange={(event) => setAccountId(event.currentTarget.value)}
              data={[
                { value: '', label: 'Choose an account' },
                ...postableAccounts(accounts.data ?? []).map((a) => ({
                  value: String(a.id),
                  label: `${a.code} ${a.name}`,
                })),
              ]}
            />
            <Button
              variant="default"
              disabled={accountId === ''}
              loading={create.isPending}
              onClick={() => create.mutate()}
            >
              Post entry and match
            </Button>
          </Group>
        </>
      )}
    </Stack>
  )
}
