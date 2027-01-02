import {
  Alert,
  Anchor,
  Badge,
  Button,
  Group,
  Loader,
  Modal,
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
import type { JournalEntry } from '../../api/ledger-types.ts'
import { can } from '../../api/types.ts'
import { ApprovalBar } from '../../components/ApprovalBar.tsx'
import { FormError } from '../../components/FormError.tsx'
import { formatDate, todayIso } from '../../utils/dates.ts'
import { fromUnits, toUnits } from '../../utils/decimal.ts'
import { formatMoney } from '../../utils/money.ts'
import { useOrganisation } from '../auth/auth-context.ts'
import { entryLabel, useBranches, useDepartments, useLedgerKey } from './ledger-api.ts'

/** The documents that post journal entries, and where each one is shown. */
const SOURCES = {
  invoice: { name: 'an invoice', noun: 'invoice', path: '/sales/invoices' },
  customer_payment: { name: 'a customer payment', noun: 'payment', path: '/sales/payments' },
  bill: { name: 'a bill', noun: 'bill', path: '/purchases/bills' },
  vendor_payment: { name: 'a vendor payment', noun: 'payment', path: '/purchases/payments' },
}

export function JournalEntryPage() {
  const { entryId } = useParams()
  const organisation = useOrganisation()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const key = useLedgerKey()
  const path = `/ledger/journal-entries/${entryId}`
  const isClerk = can(organisation, 'ledger', 'draft')
  const isAccountant = can(organisation, 'ledger', 'post')

  const [dialog, setDialog] = useState<'reverse' | 'delete' | null>(null)
  const branches = useBranches().data ?? []
  const departments = useDepartments().data ?? []
  const [reversalDate, setReversalDate] = useState(todayIso)

  const entry = useQuery({
    queryKey: key('entry', entryId),
    queryFn: () => apiFetch<JournalEntry>(path),
  })
  const refresh = () => queryClient.invalidateQueries({ queryKey: key() })

  const post = useMutation({
    mutationFn: () => apiFetch<JournalEntry>(`${path}/post`, { method: 'POST' }),
    onSuccess: refresh,
  })
  const reverse = useMutation({
    mutationFn: () =>
      apiFetch<JournalEntry>(`${path}/reverse`, {
        method: 'POST',
        body: { entry_date: reversalDate },
      }),
    onSuccess: async (reversal) => {
      setDialog(null)
      await refresh()
      await navigate(`/ledger/entries/${reversal.id}`)
    },
  })
  const remove = useMutation({
    mutationFn: () => apiFetch(path, { method: 'DELETE' }),
    onSuccess: async () => {
      await navigate('/ledger')
      await refresh()
    },
  })

  if (entry.isPending) return <Loader aria-label="Loading entry" />
  if (entry.error) return <FormError error={entry.error} />
  const data = entry.data
  const money = (value: string) =>
    toUnits(value) === 0n ? '' : formatMoney(value, organisation.base_currency)
  const foreignMoney = (value: string) =>
    toUnits(value) === 0n || !data.currency ? '' : formatMoney(value, data.currency)
  const source =
    data.source_type === null
      ? null
      : { ...SOURCES[data.source_type], path: `${SOURCES[data.source_type].path}/${data.source_id}` }
  const canReverse =
    isAccountant &&
    data.status === 'posted' &&
    // A year-end closing entry is undone by reopening its financial year.
    !data.is_closing &&
    // An entry posted by an invoice or a payment is undone by voiding that document.
    source === null &&
    data.reverses_id === null &&
    data.reversed_by_id === null

  return (
    <Stack>
      <Group justify="space-between" align="flex-start">
        <div>
          <Group gap="sm">
            <Title order={3}>
              {data.status === 'draft' ? 'Draft entry' : `Entry ${entryLabel(data)}`}
            </Title>
            <Badge color={data.status === 'posted' ? 'green' : 'gray'} variant="light">
              {data.status}
            </Badge>
          </Group>
          <Text>
            {formatDate(data.entry_date)} · {data.description}
          </Text>
          {data.reference && <Text c="dimmed">Reference: {data.reference}</Text>}
          {data.currency && (
            <Text c="dimmed">
              Entered in {data.currency} at {data.exchange_rate} {organisation.base_currency} per{' '}
              {data.currency}
            </Text>
          )}
        </div>
        <Group>
          {data.status === 'draft' && isClerk && (
            <>
              <Button variant="default" component={Link} to={`/ledger/entries/${data.id}/edit`}>
                Edit
              </Button>
              <Button variant="subtle" color="red" onClick={() => setDialog('delete')}>
                Delete
              </Button>
            </>
          )}
          {data.status === 'draft' && isAccountant && (
            <Button loading={post.isPending} onClick={() => post.mutate()}>
              Post
            </Button>
          )}
          {canReverse && (
            <Button variant="default" onClick={() => setDialog('reverse')}>
              Reverse
            </Button>
          )}
        </Group>
      </Group>

      <FormError error={post.error} />
      {data.status === 'draft' && <ApprovalBar kind="journal_entry" documentId={data.id} />}
      {data.is_closing && (
        <Alert color="blue" variant="light">
          This is a year-end closing entry. To undo it, reopen the financial year on the{' '}
          <Anchor component={Link} to="/ledger/periods">
            Periods
          </Anchor>{' '}
          page.
        </Alert>
      )}
      {source !== null && (
        <Alert color="blue" variant="light">
          This entry was posted by{' '}
          <Anchor component={Link} to={source.path}>
            {source.name}
          </Anchor>
          . To undo it, void the {source.noun}.
        </Alert>
      )}
      {data.reversed_by_id !== null && (
        <Alert color="orange" variant="light">
          This entry was reversed by{' '}
          <Anchor component={Link} to={`/ledger/entries/${data.reversed_by_id}`}>
            another entry
          </Anchor>
          .
        </Alert>
      )}
      {data.reverses_id !== null && (
        <Alert color="orange" variant="light">
          This entry reverses{' '}
          <Anchor component={Link} to={`/ledger/entries/${data.reverses_id}`}>
            an earlier entry
          </Anchor>
          .
        </Alert>
      )}

      <Table.ScrollContainer minWidth={data.currency ? 760 : 560}>
        <Table verticalSpacing="sm">
          <Table.Thead>
            <Table.Tr>
              <Table.Th>Account</Table.Th>
              <Table.Th>Note</Table.Th>
              {data.currency && (
                <>
                  <Table.Th ta="right">Debit ({data.currency})</Table.Th>
                  <Table.Th ta="right">Credit ({data.currency})</Table.Th>
                </>
              )}
              <Table.Th ta="right">Debit</Table.Th>
              <Table.Th ta="right">Credit</Table.Th>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {data.lines.map((line) => (
              <Table.Tr key={line.id}>
                <Table.Td>
                  <Anchor component={Link} to={`/ledger/accounts/${line.account_id}`}>
                    {line.account_code} {line.account_name}
                  </Anchor>
                </Table.Td>
                <Table.Td>
                  {line.description}
                  {(line.branch_id !== null || line.department_id !== null) && (
                    <Text size="xs" c="dimmed">
                      {[
                        branches.find((b) => b.id === line.branch_id)?.name,
                        departments.find((d) => d.id === line.department_id)?.name,
                      ]
                        .filter(Boolean)
                        .join(' / ')}
                    </Text>
                  )}
                </Table.Td>
                {data.currency && (
                  <>
                    <Table.Td ta="right" c="dimmed">
                      {foreignMoney(line.foreign_debit)}
                    </Table.Td>
                    <Table.Td ta="right" c="dimmed">
                      {foreignMoney(line.foreign_credit)}
                    </Table.Td>
                  </>
                )}
                <Table.Td ta="right">{money(line.debit)}</Table.Td>
                <Table.Td ta="right">{money(line.credit)}</Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
          <Table.Tfoot>
            <Table.Tr>
              <Table.Th colSpan={data.currency ? 4 : 2}>Total</Table.Th>
              <Table.Th ta="right">{formatMoney(data.total, organisation.base_currency)}</Table.Th>
              <Table.Th ta="right">
                {/* Added up from the lines, so an unbalanced draft is visible as one. */}
                {formatMoney(
                  fromUnits(data.lines.reduce((sum, line) => sum + toUnits(line.credit), 0n)),
                  organisation.base_currency,
                )}
              </Table.Th>
            </Table.Tr>
          </Table.Tfoot>
        </Table>
      </Table.ScrollContainer>

      <Modal opened={dialog === 'reverse'} onClose={() => setDialog(null)} title="Reverse entry">
        <Stack>
          <Text>
            A new entry is posted with the debits and credits swapped. This entry stays in the
            ledger unchanged.
          </Text>
          <TextInput
            label="Date of the reversal"
            description="It must fall in an open period."
            type="date"
            value={reversalDate}
            onChange={(event) => setReversalDate(event.currentTarget.value)}
          />
          <FormError error={reverse.error} />
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setDialog(null)}>
              Cancel
            </Button>
            <Button
              loading={reverse.isPending}
              disabled={!reversalDate}
              onClick={() => reverse.mutate()}
            >
              Post reversal
            </Button>
          </Group>
        </Stack>
      </Modal>

      <Modal opened={dialog === 'delete'} onClose={() => setDialog(null)} title="Delete draft">
        <Stack>
          <Text>Delete this draft? This cannot be undone.</Text>
          <FormError error={remove.error} />
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setDialog(null)}>
              Cancel
            </Button>
            <Button color="red" loading={remove.isPending} onClick={() => remove.mutate()}>
              Delete
            </Button>
          </Group>
        </Stack>
      </Modal>
    </Stack>
  )
}
