import { Anchor, Group, Loader, Stack, Table, Text, TextInput, Title } from '@mantine/core'
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useParams } from 'react-router'

import { apiFetch } from '../../api/client.ts'
import type { AccountLedger } from '../../api/ledger-types.ts'
import { FormError } from '../../components/FormError.tsx'
import { formatDate } from '../../utils/dates.ts'
import { toUnits } from '../../utils/decimal.ts'
import { formatMoney } from '../../utils/money.ts'
import { useOrganisation } from '../auth/auth-context.ts'
import { useLedgerKey } from './ledger-api.ts'

/** The posted entries of one account, with a running balance. */
export function AccountTransactionsPage() {
  const { accountId } = useParams()
  const organisation = useOrganisation()
  const key = useLedgerKey()
  const [from, setFrom] = useState('')
  const [to, setTo] = useState('')

  const ledger = useQuery({
    queryKey: key('transactions', accountId, from, to),
    queryFn: () => {
      const params = new URLSearchParams()
      if (from) params.set('date_from', from)
      if (to) params.set('date_to', to)
      return apiFetch<AccountLedger>(
        `/ledger/accounts/${accountId}/transactions?${params.toString()}`,
      )
    },
  })
  const money = (value: string) => formatMoney(value, organisation.base_currency)
  const side = (value: string) => (toUnits(value) === 0n ? '' : money(value))

  return (
    <Stack>
      <Anchor component={Link} to="/ledger/accounts" size="sm">
        Back to the chart of accounts
      </Anchor>
      <FormError error={ledger.error} />
      {ledger.isPending && <Loader aria-label="Loading account" />}
      {ledger.data && (
        <>
          <Group justify="space-between" align="flex-end">
            <div>
              <Title order={3}>
                {ledger.data.account.code} {ledger.data.account.name}
              </Title>
              <Text c="dimmed">Balance {money(ledger.data.closing_balance)}</Text>
            </div>
            <Group>
              <TextInput
                label="From"
                type="date"
                value={from}
                onChange={(event) => setFrom(event.currentTarget.value)}
              />
              <TextInput
                label="To"
                type="date"
                value={to}
                onChange={(event) => setTo(event.currentTarget.value)}
              />
            </Group>
          </Group>

          <Table.ScrollContainer minWidth={640}>
            <Table verticalSpacing="sm">
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>Date</Table.Th>
                  <Table.Th>Entry</Table.Th>
                  <Table.Th>Description</Table.Th>
                  <Table.Th ta="right">Debit</Table.Th>
                  <Table.Th ta="right">Credit</Table.Th>
                  <Table.Th ta="right">Balance</Table.Th>
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {from && (
                  <Table.Tr>
                    <Table.Td colSpan={5}>Opening balance</Table.Td>
                    <Table.Td ta="right">{money(ledger.data.opening_balance)}</Table.Td>
                  </Table.Tr>
                )}
                {ledger.data.transactions.map((line, index) => (
                  <Table.Tr key={`${line.entry_id}-${index}`}>
                    <Table.Td>{formatDate(line.entry_date)}</Table.Td>
                    <Table.Td>
                      <Anchor component={Link} to={`/ledger/entries/${line.entry_id}`}>
                        #{line.number}
                      </Anchor>
                    </Table.Td>
                    <Table.Td>{line.description}</Table.Td>
                    <Table.Td ta="right">{side(line.debit)}</Table.Td>
                    <Table.Td ta="right">{side(line.credit)}</Table.Td>
                    <Table.Td ta="right">{money(line.balance)}</Table.Td>
                  </Table.Tr>
                ))}
              </Table.Tbody>
            </Table>
          </Table.ScrollContainer>
          {ledger.data.transactions.length === 0 && (
            <Text c="dimmed">No posted entries for this account in this date range.</Text>
          )}
        </>
      )}
    </Stack>
  )
}
