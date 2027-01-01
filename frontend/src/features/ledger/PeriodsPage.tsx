import { Badge, Button, Card, Group, Loader, Modal, Stack, Table, Text, Title } from '@mantine/core'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'

import { apiFetch } from '../../api/client.ts'
import type { Period, PeriodStatus } from '../../api/ledger-types.ts'
import { roleAtLeast } from '../../api/types.ts'
import { FormError } from '../../components/FormError.tsx'
import { formatDate, todayIso } from '../../utils/dates.ts'
import { useOrganisation } from '../auth/auth-context.ts'
import { useFiscalYears, useLedgerKey } from './ledger-api.ts'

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
  const [locking, setLocking] = useState<Period | null>(null)
  const refresh = () => queryClient.invalidateQueries({ queryKey: key('fiscal-years') })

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

      <FormError error={years.error ?? addYear.error ?? (locking ? null : change.error)} />
      {years.isPending && <Loader aria-label="Loading periods" />}
      {years.data?.length === 0 && <Text>No financial years yet.</Text>}

      {years.data?.map((year) => (
        <Card key={year.id} withBorder>
          <Group justify="space-between" mb="sm">
            <Title order={4}>{year.name}</Title>
            <Text c="dimmed">
              {formatDate(year.start_date)} to {formatDate(year.end_date)}
            </Text>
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
                            disabled={change.isPending}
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
