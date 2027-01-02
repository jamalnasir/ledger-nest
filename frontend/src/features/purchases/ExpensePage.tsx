import { Anchor, Badge, Button, Group, Loader, Stack, Table, Text, Title } from '@mantine/core'
import { useMutation, useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useParams } from 'react-router'

import { apiFetch } from '../../api/client.ts'
import type { Expense } from '../../api/expense-types.ts'
import { can } from '../../api/types.ts'
import { FormError } from '../../components/FormError.tsx'
import { VoidDialog } from '../../components/VoidDialog.tsx'
import { formatDate } from '../../utils/dates.ts'
import { formatMoney } from '../../utils/money.ts'
import { documentLabel } from '../../utils/numbering.ts'
import { useOrganisation } from '../auth/auth-context.ts'
import { useAccounts } from '../ledger/ledger-api.ts'
import { percentLabel } from '../sales/sales-api.ts'
import { usePurchasesKey, useRefreshPurchases } from './purchases-api.ts'

export function ExpensePage() {
  const { expenseId } = useParams()
  const organisation = useOrganisation()
  const key = usePurchasesKey()
  const refresh = useRefreshPurchases()
  const accounts = useAccounts()
  const path = `/purchases/expenses/${expenseId}`
  const [voiding, setVoiding] = useState(false)

  const expense = useQuery({
    queryKey: key('expense', expenseId),
    queryFn: () => apiFetch<Expense>(path),
  })
  const voidExpense = useMutation({
    mutationFn: (entryDate: string) =>
      apiFetch<Expense>(`${path}/void`, { method: 'POST', body: { entry_date: entryDate } }),
    onSuccess: async () => {
      setVoiding(false)
      await refresh()
    },
  })

  if (expense.isPending) return <Loader aria-label="Loading expense" />
  if (expense.error) return <FormError error={expense.error} />
  const data = expense.data
  const money = (value: string) => formatMoney(value, organisation.base_currency)
  const label = documentLabel('expense', data.number)
  const accountName = (id: number) => {
    const account = accounts.data?.find((a) => a.id === id)
    return account ? `${account.code} ${account.name}` : ''
  }

  return (
    <Stack>
      <Group justify="space-between" align="flex-start">
        <div>
          <Group gap="sm">
            <Title order={3}>Expense {label}</Title>
            {data.status === 'void' && (
              <Badge color="red" variant="light">
                void
              </Badge>
            )}
          </Group>
          <Text>
            {money(data.total)}
            {data.payee && ` to ${data.payee}`} · {formatDate(data.expense_date)} · from{' '}
            {data.paid_from_account_name}
          </Text>
          {data.reference && <Text c="dimmed">Reference: {data.reference}</Text>}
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
        {data.status === 'posted' && can(organisation, 'purchases', 'post') && (
          <Button
            variant="subtle"
            color="red"
            onClick={() => {
              voidExpense.reset()
              setVoiding(true)
            }}
          >
            Void
          </Button>
        )}
      </Group>

      <Table.ScrollContainer minWidth={620}>
        <Table verticalSpacing="sm">
          <Table.Thead>
            <Table.Tr>
              <Table.Th>Description</Table.Th>
              <Table.Th>Account</Table.Th>
              <Table.Th ta="right">Tax</Table.Th>
              <Table.Th ta="right">Amount</Table.Th>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {data.lines.map((line) => (
              <Table.Tr key={line.id}>
                <Table.Td>{line.description}</Table.Td>
                <Table.Td>{accountName(line.account_id)}</Table.Td>
                <Table.Td ta="right">
                  {line.tax_rate_id === null ? '' : percentLabel(line.tax_percent)}
                </Table.Td>
                <Table.Td ta="right">{money(line.amount)}</Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      </Table.ScrollContainer>
      <Group justify="flex-end">
        <Table w={300} withRowBorders={false} verticalSpacing={4} aria-label="Expense totals">
          <Table.Tbody>
            <Table.Tr>
              <Table.Td>Without tax</Table.Td>
              <Table.Td ta="right">{money(data.subtotal)}</Table.Td>
            </Table.Tr>
            <Table.Tr>
              <Table.Td>Tax</Table.Td>
              <Table.Td ta="right">{money(data.tax_total)}</Table.Td>
            </Table.Tr>
            <Table.Tr>
              <Table.Th>Paid</Table.Th>
              <Table.Th ta="right">{money(data.total)}</Table.Th>
            </Table.Tr>
          </Table.Tbody>
        </Table>
      </Group>
      {Number(data.reverse_tax_total) !== 0 && (
        <Text c="dimmed" ta="right">
          Reverse charge: {money(data.reverse_tax_total)} of tax is yours to account for.
        </Text>
      )}

      {data.notes && (
        <div>
          <Text fw={600}>Notes</Text>
          <Text style={{ whiteSpace: 'pre-wrap' }}>{data.notes}</Text>
        </div>
      )}

      <VoidDialog
        opened={voiding}
        onClose={() => setVoiding(false)}
        title={`Void expense ${label}`}
        pending={voidExpense.isPending}
        error={voidExpense.error}
        onConfirm={(entryDate) => voidExpense.mutate(entryDate)}
      >
        Voiding reverses the journal entry, so the money is back in {data.paid_from_account_name}{' '}
        in the books. The expense stays on record as void.
      </VoidDialog>
    </Stack>
  )
}
