import { Anchor, Badge, Button, Group, Loader, Pagination, Table, Text } from '@mantine/core'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router'

import { apiFetch } from '../../api/client.ts'
import type { ExpensePage } from '../../api/expense-types.ts'
import { can } from '../../api/types.ts'
import { FormError } from '../../components/FormError.tsx'
import { formatDate } from '../../utils/dates.ts'
import { formatMoney } from '../../utils/money.ts'
import { documentLabel } from '../../utils/numbering.ts'
import { useOrganisation } from '../auth/auth-context.ts'
import { usePurchasesKey } from './purchases-api.ts'

const PAGE_SIZE = 25

export function ExpenseListPage() {
  const organisation = useOrganisation()
  const key = usePurchasesKey()
  const [page, setPage] = useState(1)
  const expenses = useQuery({
    queryKey: key('expenses', page),
    queryFn: () =>
      apiFetch<ExpensePage>(
        `/purchases/expenses?limit=${PAGE_SIZE}&offset=${(page - 1) * PAGE_SIZE}`,
      ),
    placeholderData: keepPreviousData,
  })
  const pages = Math.ceil((expenses.data?.total ?? 0) / PAGE_SIZE)

  return (
    <>
      <Group justify="space-between">
        <Text c="dimmed" maw={560}>
          Things paid for on the spot from a bank, cash or card account: a taxi, a
          subscription, a lunch. For something you will pay later, enter a bill instead.
        </Text>
        {can(organisation, 'purchases', 'post') && (
          <Button component={Link} to="/purchases/expenses/new">
            New expense
          </Button>
        )}
      </Group>

      <FormError error={expenses.error} />
      {expenses.isPending && <Loader aria-label="Loading expenses" />}
      {expenses.data?.items.length === 0 && <Text c="dimmed">No expenses yet.</Text>}
      {expenses.data && expenses.data.items.length > 0 && (
        <Table.ScrollContainer minWidth={680}>
          <Table verticalSpacing="sm" highlightOnHover>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Expense</Table.Th>
                <Table.Th>Date</Table.Th>
                <Table.Th>Paid to</Table.Th>
                <Table.Th>Paid from</Table.Th>
                <Table.Th ta="right">Total</Table.Th>
                <Table.Th />
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {expenses.data.items.map((expense) => (
                <Table.Tr key={expense.id}>
                  <Table.Td>
                    <Anchor component={Link} to={`/purchases/expenses/${expense.id}`}>
                      {documentLabel('expense', expense.number)}
                    </Anchor>
                  </Table.Td>
                  <Table.Td>{formatDate(expense.expense_date)}</Table.Td>
                  <Table.Td>{expense.payee}</Table.Td>
                  <Table.Td>{expense.paid_from_account_name}</Table.Td>
                  <Table.Td ta="right">
                    {formatMoney(expense.total, organisation.base_currency)}
                  </Table.Td>
                  <Table.Td>
                    {expense.status === 'void' && (
                      <Badge color="red" variant="light">
                        void
                      </Badge>
                    )}
                  </Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </Table.ScrollContainer>
      )}
      {pages > 1 && <Pagination total={pages} value={page} onChange={setPage} />}
    </>
  )
}
