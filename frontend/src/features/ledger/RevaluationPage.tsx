import { Anchor, Badge, Button, Group, Loader, Stack, Table, Text, TextInput, Title } from '@mantine/core'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router'

import { apiFetch } from '../../api/client.ts'
import type { Exposure, Revaluation } from '../../api/asset-types.ts'
import { can } from '../../api/types.ts'
import { FormError } from '../../components/FormError.tsx'
import { VoidDialog } from '../../components/VoidDialog.tsx'
import { formatDate, todayIso } from '../../utils/dates.ts'
import { formatMoney } from '../../utils/money.ts'
import { documentLabel } from '../../utils/numbering.ts'
import { useOrganisation } from '../auth/auth-context.ts'
import { isRate } from './currency.ts'
import { useLedgerKey } from './ledger-api.ts'

/** Restates what is owed in foreign currencies at the rates of a day. */
export function RevaluationPage() {
  const organisation = useOrganisation()
  const queryClient = useQueryClient()
  const key = useLedgerKey()
  const base = organisation.base_currency
  const canPost = can(organisation, 'ledger', 'post')
  const [asOf, setAsOf] = useState(todayIso)
  const [typed, setTyped] = useState<Record<string, string>>({})
  const [voiding, setVoiding] = useState<Revaluation | null>(null)

  const exposure = useQuery({
    queryKey: key('currency-exposure'),
    queryFn: () => apiFetch<Exposure[]>('/currency/exposure'),
  })
  const revaluations = useQuery({
    queryKey: key('revaluations'),
    queryFn: () => apiFetch<Revaluation[]>('/currency/revaluations'),
  })
  const refresh = () => queryClient.invalidateQueries({ queryKey: key() })
  const rows = exposure.data ?? []
  const rateOf = (row: Exposure) => typed[row.currency] ?? row.last_rate ?? ''
  const valid = rows.length > 0 && rows.every((row) => isRate(rateOf(row)))

  const post = useMutation({
    mutationFn: () =>
      apiFetch<Revaluation>('/currency/revaluations', {
        method: 'POST',
        body: {
          as_of: asOf,
          rates: Object.fromEntries(rows.map((row) => [row.currency, rateOf(row).trim()])),
        },
      }),
    onSuccess: async () => {
      setTyped({})
      await refresh()
    },
  })
  const voidIt = useMutation({
    mutationFn: (entryDate: string) =>
      apiFetch(`/currency/revaluations/${voiding?.id}/void`, {
        method: 'POST',
        body: { entry_date: entryDate },
      }),
    onSuccess: async () => {
      setVoiding(null)
      await refresh()
    },
  })
  const money = (value: string, currency = base) => formatMoney(value, currency)

  return (
    <Stack gap="xl">
      <Stack>
        <Text c="dimmed" maw={680}>
          Invoices and bills in another currency are in the books at the rate of the day
          they were posted. At a period end, enter the rates of that day to show what is
          still open at its value then. The gain or loss is posted on that day and taken
          back the next, so each document still settles at its own rate.
        </Text>
        <FormError error={exposure.error ?? post.error} />
        {exposure.isPending && <Loader aria-label="Loading currencies" />}
        {exposure.data && rows.length === 0 && (
          <Text c="dimmed">Nothing is open in a foreign currency.</Text>
        )}
        {rows.length > 0 && (
          <>
            <Table.ScrollContainer minWidth={640}>
              <Table verticalSpacing="sm" maw={820}>
                <Table.Thead>
                  <Table.Tr>
                    <Table.Th>Currency</Table.Th>
                    <Table.Th ta="right">Owed to you</Table.Th>
                    <Table.Th ta="right">Owed by you</Table.Th>
                    <Table.Th ta="right">In the books ({base})</Table.Th>
                    <Table.Th w={170}>Rate on that day</Table.Th>
                  </Table.Tr>
                </Table.Thead>
                <Table.Tbody>
                  {rows.map((row) => (
                    <Table.Tr key={row.currency}>
                      <Table.Td>{row.currency}</Table.Td>
                      <Table.Td ta="right">{money(row.receivable, row.currency)}</Table.Td>
                      <Table.Td ta="right">{money(row.payable, row.currency)}</Table.Td>
                      <Table.Td ta="right">{money(row.booked)}</Table.Td>
                      <Table.Td>
                        <TextInput
                          aria-label={`Rate for ${row.currency}`}
                          inputMode="decimal"
                          disabled={!canPost}
                          value={rateOf(row)}
                          onChange={(event) =>
                            setTyped({ ...typed, [row.currency]: event.currentTarget.value })
                          }
                          error={
                            rateOf(row) !== '' && !isRate(rateOf(row))
                              ? 'Enter a rate like 1.0850'
                              : undefined
                          }
                        />
                      </Table.Td>
                    </Table.Tr>
                  ))}
                </Table.Tbody>
              </Table>
            </Table.ScrollContainer>
            {canPost && (
              <Group align="flex-end">
                <TextInput
                  label="Revalue as of"
                  type="date"
                  value={asOf}
                  onChange={(event) => setAsOf(event.currentTarget.value)}
                />
                <Button disabled={!valid || !asOf} loading={post.isPending} onClick={() => post.mutate()}>
                  Post revaluation
                </Button>
              </Group>
            )}
          </>
        )}
      </Stack>

      <Stack>
        <Title order={3}>Revaluations</Title>
        <FormError error={revaluations.error} />
        {revaluations.data?.length === 0 && <Text c="dimmed">None yet.</Text>}
        {revaluations.data && revaluations.data.length > 0 && (
          <Table.ScrollContainer minWidth={640}>
            <Table verticalSpacing="sm" maw={820}>
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>Revaluation</Table.Th>
                  <Table.Th>As of</Table.Th>
                  <Table.Th>Rates</Table.Th>
                  <Table.Th ta="right">Gain or loss</Table.Th>
                  <Table.Th w={90} />
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {revaluations.data.map((row) => (
                  <Table.Tr key={row.id}>
                    <Table.Td>
                      {row.journal_entry_id === null ? (
                        documentLabel('revaluation', row.number)
                      ) : (
                        <Anchor component={Link} to={`/ledger/entries/${row.journal_entry_id}`}>
                          {documentLabel('revaluation', row.number)}
                        </Anchor>
                      )}
                    </Table.Td>
                    <Table.Td>{formatDate(row.as_of)}</Table.Td>
                    <Table.Td>
                      {Object.entries(row.rates)
                        .map(([currency, rate]) => `${currency} ${rate}`)
                        .join(', ')}
                    </Table.Td>
                    <Table.Td ta="right">{money(row.result)}</Table.Td>
                    <Table.Td ta="right">
                      {row.status === 'void' ? (
                        <Badge color="red" variant="light">
                          void
                        </Badge>
                      ) : (
                        canPost && (
                          <Button
                            variant="subtle"
                            color="red"
                            size="compact-sm"
                            aria-label={`Void ${documentLabel('revaluation', row.number)}`}
                            onClick={() => {
                              voidIt.reset()
                              setVoiding(row)
                            }}
                          >
                            Void
                          </Button>
                        )
                      )}
                    </Table.Td>
                  </Table.Tr>
                ))}
              </Table.Tbody>
            </Table>
          </Table.ScrollContainer>
        )}
      </Stack>

      <VoidDialog
        opened={voiding !== null}
        onClose={() => setVoiding(null)}
        title={voiding ? `Void ${documentLabel('revaluation', voiding.number)}` : ''}
        pending={voidIt.isPending}
        error={voidIt.error}
        onConfirm={(entryDate) => voidIt.mutate(entryDate)}
      >
        Voiding reverses both entries of the revaluation: the one that posted the gain or
        loss, and the one that took it back the day after.
      </VoidDialog>
    </Stack>
  )
}
