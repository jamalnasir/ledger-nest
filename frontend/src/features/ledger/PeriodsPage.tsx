import {
  Anchor,
  Badge,
  Button,
  Card,
  Group,
  Loader,
  Modal,
  NativeSelect,
  Stack,
  Table,
  Text,
  Title,
} from '@mantine/core'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router'

import { apiFetch } from '../../api/client.ts'
import type { FiscalYear, Period, PeriodStatus } from '../../api/ledger-types.ts'
import { roleAtLeast } from '../../api/types.ts'
import { FormError } from '../../components/FormError.tsx'
import { formatDate, todayIso } from '../../utils/dates.ts'
import { useOrganisation } from '../auth/auth-context.ts'
import { postableAccounts, useAccounts, useFiscalYears, useLedgerKey } from './ledger-api.ts'

const STATUS_COLOR: Record<PeriodStatus, string> = { open: 'green', closed: 'yellow', locked: 'red' }
type Action = 'close' | 'reopen' | 'lock'

/** The day after a YYYY-MM-DD date. */
function dayAfter(iso: string): string {
  const [year, month, day] = iso.split('-').map(Number)
  const next = new Date(Date.UTC(year, month - 1, day + 1))
  return next.toISOString().slice(0, 10)
}

export function PeriodsPage() {
  const organisation = useOrganisation()
  const queryClient = useQueryClient()
  const key = useLedgerKey()
  const isAdmin = roleAtLeast(organisation.role, 'admin')
  const years = useFiscalYears()
  const accounts = useAccounts()
  const [locking, setLocking] = useState<Period | null>(null)
  const [closing, setClosing] = useState<FiscalYear | null>(null)
  const [retainedId, setRetainedId] = useState('')
  // Closing and reopening a year post entries, so everything in the ledger is refreshed.
  const refresh = () => queryClient.invalidateQueries({ queryKey: key() })

  const equityAccounts = postableAccounts(accounts.data ?? []).filter((a) => a.type === 'equity')
  // Retained earnings is 3100 in the default chart; otherwise the first equity account.
  const retained =
    retainedId ||
    String((equityAccounts.find((a) => a.code === '3100') ?? equityAccounts[0])?.id ?? '')

  const closeYear = useMutation({
    mutationFn: (year: FiscalYear) =>
      apiFetch(`/ledger/fiscal-years/${year.id}/close`, {
        method: 'POST',
        body: { retained_earnings_account_id: Number(retained) },
      }),
    onSuccess: () => {
      setClosing(null)
      return refresh()
    },
  })
  const reopenYear = useMutation({
    mutationFn: (year: FiscalYear) =>
      apiFetch(`/ledger/fiscal-years/${year.id}/reopen`, { method: 'POST' }),
    onSuccess: refresh,
  })

  const change = useMutation({
    mutationFn: ({ period, action }: { period: Period; action: Action }) =>
      apiFetch(`/ledger/periods/${period.id}/${action}`, { method: 'POST' }),
    onSuccess: () => {
      setLocking(null)
      return refresh()
    },
  })
  const addYear = useMutation({
    mutationFn: () => {
      // Years follow one another; the first one starts in January of this year.
      const latest = years.data?.[0]
      const start = latest ? dayAfter(latest.end_date) : `${todayIso().slice(0, 4)}-01-01`
      return apiFetch('/ledger/fiscal-years', { method: 'POST', body: { start_date: start } })
    },
    onSuccess: refresh,
  })

  return (
    <>
      <Group justify="space-between">
        <Text c="dimmed">
          Entries can be posted only into an open period. Close a period when its books are done;
          lock it to make that permanent.
        </Text>
        {isAdmin && (
          <Button loading={addYear.isPending} onClick={() => addYear.mutate()}>
            Add next financial year
          </Button>
        )}
      </Group>

      <FormError
        error={years.error ?? addYear.error ?? reopenYear.error ?? (locking ? null : change.error)}
      />
      {years.isPending && <Loader aria-label="Loading periods" />}
      {years.data?.length === 0 && <Text>No financial years yet.</Text>}

      {years.data?.map((year) => (
        <Card key={year.id} withBorder>
          <Group justify="space-between" mb="sm">
            <div>
              <Group gap="sm">
                <Title order={4}>{year.name}</Title>
                {year.closed && (
                  <Badge color="blue" variant="light">
                    year closed
                  </Badge>
                )}
              </Group>
              <Text c="dimmed">
                {formatDate(year.start_date)} to {formatDate(year.end_date)}
                {year.closing_entry_id !== null && (
                  <>
                    {' · '}
                    <Anchor component={Link} to={`/ledger/entries/${year.closing_entry_id}`}>
                      closing entry
                    </Anchor>
                  </>
                )}
              </Text>
            </div>
            {isAdmin &&
              (year.closed ? (
                <Button
                  variant="default"
                  loading={reopenYear.isPending}
                  onClick={() => reopenYear.mutate(year)}
                >
                  Reopen year
                </Button>
              ) : (
                <Button
                  variant="default"
                  onClick={() => {
                    closeYear.reset()
                    setClosing(year)
                  }}
                >
                  Close year
                </Button>
              ))}
          </Group>
          <Table.ScrollContainer minWidth={480}>
            <Table verticalSpacing="xs">
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>Period</Table.Th>
                  <Table.Th>Status</Table.Th>
                  <Table.Th />
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {year.periods.map((period) => (
                  <Table.Tr key={period.id}>
                    <Table.Td>{period.name}</Table.Td>
                    <Table.Td>
                      <Badge color={STATUS_COLOR[period.status]} variant="light">
                        {period.status}
                      </Badge>
                    </Table.Td>
                    <Table.Td>
                      {isAdmin && period.status !== 'locked' && (
                        <Group gap="xs" justify="flex-end">
                          <Button
                            variant="default"
                            size="compact-sm"
                            aria-label={`${period.status === 'open' ? 'Close' : 'Reopen'} ${period.name}`}
                            // In a closed year the year is reopened first.
                            disabled={change.isPending || year.closed}
                            onClick={() =>
                              change.mutate({
                                period,
                                action: period.status === 'open' ? 'close' : 'reopen',
                              })
                            }
                          >
                            {period.status === 'open' ? 'Close' : 'Reopen'}
                          </Button>
                          <Button
                            variant="subtle"
                            color="red"
                            size="compact-sm"
                            aria-label={`Lock ${period.name}`}
                            onClick={() => {
                              change.reset()
                              setLocking(period)
                            }}
                          >
                            Lock
                          </Button>
                        </Group>
                      )}
                    </Table.Td>
                  </Table.Tr>
                ))}
              </Table.Tbody>
            </Table>
          </Table.ScrollContainer>
        </Card>
      ))}

      <Modal opened={closing !== null} onClose={() => setClosing(null)} title="Close year">
        <Stack>
          <Text>
            Closing {closing?.name} posts one entry on its last day. The entry brings every income
            and expense account to zero and moves the profit or loss to the account below. The
            year&apos;s open periods are then closed.
          </Text>
          <NativeSelect
            label="Retained earnings account"
            data={equityAccounts.map((a) => ({ value: String(a.id), label: `${a.code} ${a.name}` }))}
            value={retained}
            onChange={(event) => setRetainedId(event.currentTarget.value)}
          />
          <Text c="dimmed" size="sm">
            You can reopen the year later, unless its last period has been locked.
          </Text>
          <FormError error={closeYear.error} />
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setClosing(null)}>
              Cancel
            </Button>
            <Button
              loading={closeYear.isPending}
              disabled={retained === ''}
              onClick={() => closing && closeYear.mutate(closing)}
            >
              Close year
            </Button>
          </Group>
        </Stack>
      </Modal>

      <Modal opened={locking !== null} onClose={() => setLocking(null)} title="Lock period">
        <Stack>
          <Text>
            Lock {locking?.name}? Nothing more can be posted to it, and a locked period cannot be
            reopened.
          </Text>
          <FormError error={change.error} />
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setLocking(null)}>
              Cancel
            </Button>
            <Button
              color="red"
              loading={change.isPending}
              onClick={() => locking && change.mutate({ period: locking, action: 'lock' })}
            >
              Lock period
            </Button>
          </Group>
        </Stack>
      </Modal>
    </>
  )
}
