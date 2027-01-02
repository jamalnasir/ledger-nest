import { Alert, Anchor, Button, Group, Loader, Stack, Table, Text, TextInput } from '@mantine/core'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router'

import { apiFetch } from '../../api/client.ts'
import type { AccountType, OpeningBalances } from '../../api/ledger-types.ts'
import { can } from '../../api/types.ts'
import { FormError } from '../../components/FormError.tsx'
import { todayIso } from '../../utils/dates.ts'
import { fromUnits, isAmount, toUnits } from '../../utils/decimal.ts'
import { formatMoney } from '../../utils/money.ts'
import { useOrganisation } from '../auth/auth-context.ts'
import { postableAccounts, useAccounts, useLedgerKey } from './ledger-api.ts'

const SECTIONS: { type: AccountType; title: string }[] = [
  { type: 'asset', title: 'Assets' },
  { type: 'liability', title: 'Liabilities' },
  { type: 'equity', title: 'Equity' },
]

/** Enters what each account held on the day the company started keeping its books here. */
export function OpeningBalancesPage() {
  const organisation = useOrganisation()
  const queryClient = useQueryClient()
  const key = useLedgerKey()
  const canPost = can(organisation, 'ledger', 'post')
  const accounts = useAccounts()
  const opening = useQuery({
    queryKey: key('opening-balances'),
    queryFn: () => apiFetch<OpeningBalances>('/ledger/opening-balances'),
  })
  const [asOf, setAsOf] = useState(todayIso())
  // Account id to what was typed. Assets are debits; liabilities and equity are credits.
  const [amounts, setAmounts] = useState<Record<number, string>>({})

  const rows = postableAccounts(accounts.data ?? []).filter(
    (account) => account.name !== 'Opening balance equity',
  )
  const units = (id: number) => {
    const typed = (amounts[id] ?? '').trim()
    return typed !== '' && isAmount(typed) ? toUnits(typed) : 0n
  }
  const invalid = rows.some((account) => {
    const typed = (amounts[account.id] ?? '').trim()
    return typed !== '' && !isAmount(typed)
  })
  const total = (type: AccountType) =>
    rows.filter((a) => a.type === type).reduce((sum, a) => sum + units(a.id), 0n)
  const difference = total('asset') - total('liability') - total('equity')
  const money = (value: bigint) => formatMoney(fromUnits(value), organisation.base_currency)

  const post = useMutation({
    mutationFn: () =>
      apiFetch<OpeningBalances>('/ledger/opening-balances', {
        method: 'POST',
        body: {
          as_of: asOf,
          lines: rows
            .filter((account) => units(account.id) > 0n)
            .map((account) => ({
              account_id: account.id,
              [account.type === 'asset' ? 'debit' : 'credit']: fromUnits(units(account.id)),
            })),
        },
      }),
    onSuccess: async () => {
      setAmounts({})
      await queryClient.invalidateQueries({ queryKey: key() })
    },
  })

  if (accounts.isPending || opening.isPending) return <Loader aria-label="Loading" />

  if (opening.data?.entry_id) {
    return (
      <Alert color="green" title="Opening balances are entered" maw={640}>
        They are in{' '}
        <Anchor component={Link} to={`/ledger/entries/${opening.data.entry_id}`}>
          journal entry #{opening.data.entry_number}
        </Anchor>
        , dated {opening.data.as_of}. To change them, reverse that entry and enter them again.
      </Alert>
    )
  }

  return (
    <form
      onSubmit={(event) => {
        event.preventDefault()
        post.mutate()
      }}
    >
      <Stack maw={720}>
        <Text c="dimmed">
          Moving from another system? Enter what each account held on your last day there.
          Whatever is needed to make the two sides equal goes to “Opening balance equity”,
          so you can start with the figures you have.
        </Text>
        <FormError error={accounts.error ?? opening.error ?? post.error} />
        <TextInput
          label="Balances as of"
          description="Usually the day before your first entry here."
          type="date"
          w={220}
          value={asOf}
          onChange={(event) => setAsOf(event.currentTarget.value)}
        />
        {SECTIONS.map(({ type, title }) => (
          <Table key={type} verticalSpacing={6}>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>{title}</Table.Th>
                <Table.Th w={200} ta="right">
                  {type === 'asset' ? 'Balance (debit)' : 'Balance (credit)'}
                </Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {rows
                .filter((account) => account.type === type)
                .map((account) => {
                  const typed = (amounts[account.id] ?? '').trim()
                  return (
                    <Table.Tr key={account.id}>
                      <Table.Td>
                        {account.code} {account.name}
                      </Table.Td>
                      <Table.Td>
                        <TextInput
                          aria-label={`Balance of ${account.name}`}
                          inputMode="decimal"
                          disabled={!canPost}
                          value={amounts[account.id] ?? ''}
                          error={typed !== '' && !isAmount(typed)}
                          styles={{ input: { textAlign: 'right' } }}
                          onChange={(event) => {
                            const value = event.currentTarget.value
                            setAmounts((current) => ({ ...current, [account.id]: value }))
                          }}
                        />
                      </Table.Td>
                    </Table.Tr>
                  )
                })}
            </Table.Tbody>
            <Table.Tfoot>
              <Table.Tr>
                <Table.Th>Total {title.toLowerCase()}</Table.Th>
                <Table.Th ta="right">{money(total(type))}</Table.Th>
              </Table.Tr>
            </Table.Tfoot>
          </Table>
        ))}
        <Text>
          {difference === 0n
            ? 'Assets equal liabilities plus equity: nothing goes to Opening balance equity.'
            : `${money(difference < 0n ? -difference : difference)} goes to Opening balance equity as a ${difference > 0n ? 'credit' : 'debit'}.`}
        </Text>
        {canPost && (
          <Group>
            <Button
              type="submit"
              disabled={invalid || !asOf || rows.every((account) => units(account.id) === 0n)}
              loading={post.isPending}
            >
              Post opening balances
            </Button>
          </Group>
        )}
      </Stack>
    </form>
  )
}
