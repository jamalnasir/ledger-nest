import {
  Button,
  Group,
  Loader,
  Modal,
  NativeSelect,
  Stack,
  Table,
  Text,
  TextInput,
} from '@mantine/core'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'

import { apiFetch } from '../../api/client.ts'
import type { LedgerAccount } from '../../api/ledger-types.ts'
import type { Budget, BudgetReport, BudgetSummary } from '../../api/planning-types.ts'
import { can } from '../../api/types.ts'
import { DeleteButton } from '../../components/DeleteButton.tsx'
import { FormError } from '../../components/FormError.tsx'
import { todayIso } from '../../utils/dates.ts'
import { fromUnits, isAmount, toUnits } from '../../utils/decimal.ts'
import { formatMoney } from '../../utils/money.ts'
import { useOrganisation } from '../auth/auth-context.ts'
import { useAccounts, useFiscalYears, useLedgerKey } from './ledger-api.ts'

/** Spreads a yearly amount over the periods; the last takes what rounding leaves. */
function spread(yearly: string, periods: number): string[] {
  const total = toUnits(yearly)
  const each = (total / BigInt(periods) / 100n) * 100n
  return Array.from({ length: periods }, (_, index) =>
    fromUnits(index === periods - 1 ? total - each * BigInt(periods - 1) : each),
  )
}

/** Budgets for a financial year, and each one against what actually happened. */
export function BudgetsPage() {
  const organisation = useOrganisation()
  const queryClient = useQueryClient()
  const key = useLedgerKey()
  const canEdit = can(organisation, 'ledger', 'draft')
  const budgets = useQuery({
    queryKey: key('budgets'),
    queryFn: () => apiFetch<BudgetSummary[]>('/budgets'),
  })
  const accounts = useAccounts()
  const [chosen, setChosen] = useState('')
  const [adding, setAdding] = useState(false)
  const budgetId = chosen || String(budgets.data?.[0]?.id ?? '')
  const refresh = () => queryClient.invalidateQueries({ queryKey: key('budgets') })

  return (
    <Stack>
      <Group justify="space-between" align="flex-end">
        <Text c="dimmed" maw={620}>
          A budget says what you expect to earn and spend in a year. Enter a yearly amount
          for each account; it is spread evenly over the months and compared with the books.
        </Text>
        <Group align="flex-end">
          {budgets.data && budgets.data.length > 0 && (
            <NativeSelect
              label="Budget"
              value={budgetId}
              onChange={(event) => setChosen(event.currentTarget.value)}
              data={budgets.data.map((budget) => ({
                value: String(budget.id),
                label: `${budget.name} (${budget.fiscal_year_name})`,
              }))}
            />
          )}
          {canEdit && <Button onClick={() => setAdding(true)}>New budget</Button>}
        </Group>
      </Group>
      <FormError error={budgets.error ?? accounts.error} />
      {budgets.isPending && <Loader aria-label="Loading budgets" />}
      {budgets.data?.length === 0 && <Text c="dimmed">No budgets yet.</Text>}
      {budgetId && accounts.data && (
        <BudgetEditor
          key={budgetId}
          budgetId={budgetId}
          accounts={accounts.data}
          canEdit={canEdit}
          onChanged={refresh}
          onDeleted={async () => {
            setChosen('')
            await refresh()
          }}
        />
      )}
      <Modal opened={adding} onClose={() => setAdding(false)} title="New budget">
        <NewBudget
          onDone={async (created) => {
            setAdding(false)
            await refresh()
            setChosen(String(created.id))
          }}
        />
      </Modal>
    </Stack>
  )
}

function NewBudget({ onDone }: { onDone: (budget: Budget) => Promise<void> }) {
  const years = useFiscalYears()
  const [name, setName] = useState('')
  const [yearId, setYearId] = useState('')
  const year = yearId || String(years.data?.[0]?.id ?? '')
  const create = useMutation({
    mutationFn: () =>
      apiFetch<Budget>('/budgets', {
        method: 'POST',
        body: { name: name.trim(), fiscal_year_id: Number(year) },
      }),
    onSuccess: onDone,
  })
  return (
    <Stack>
      <FormError error={create.error ?? years.error} />
      <TextInput
        label="Name"
        placeholder="Budget"
        value={name}
        onChange={(event) => setName(event.currentTarget.value)}
      />
      <NativeSelect
        label="Financial year"
        value={year}
        onChange={(event) => setYearId(event.currentTarget.value)}
        data={(years.data ?? []).map((item) => ({ value: String(item.id), label: item.name }))}
      />
      <Group justify="flex-end">
        <Button
          disabled={!name.trim() || !year}
          loading={create.isPending}
          onClick={() => create.mutate()}
        >
          Create budget
        </Button>
      </Group>
    </Stack>
  )
}

interface EditorProps {
  budgetId: string
  accounts: LedgerAccount[]
  canEdit: boolean
  onChanged: () => Promise<void>
  onDeleted: () => Promise<void>
}

function BudgetEditor({ budgetId, accounts, canEdit, onChanged, onDeleted }: EditorProps) {
  const organisation = useOrganisation()
  const queryClient = useQueryClient()
  const key = useLedgerKey()
  const money = (value: string) => formatMoney(value, organisation.base_currency)
  const [dateTo, setDateTo] = useState(todayIso)
  // What was typed for an account's year, by account id. Untyped: what is saved.
  const [typed, setTyped] = useState<Record<number, string>>({})
  const budget = useQuery({
    queryKey: key('budgets', budgetId),
    queryFn: () => apiFetch<Budget>(`/budgets/${budgetId}`),
  })
  const report = useQuery({
    queryKey: key('budgets', budgetId, 'report', dateTo),
    queryFn: () => apiFetch<BudgetReport>(`/budgets/${budgetId}/report?date_to=${dateTo}`),
    enabled: dateTo !== '',
  })
  const rows = accounts.filter(
    (account) => (account.type === 'income' || account.type === 'expense') && account.is_active,
  )
  const saved = (accountId: number) => {
    const line = budget.data?.lines.find((item) => item.account_id === accountId)
    if (!line) return ''
    const total = line.amounts.reduce((sum, amount) => sum + toUnits(amount), 0n)
    return total === 0n ? '' : fromUnits(total)
  }
  const yearly = (accountId: number) => typed[accountId] ?? saved(accountId)
  const valid = rows.every((row) => yearly(row.id).trim() === '' || isAmount(yearly(row.id)))
  const save = useMutation({
    mutationFn: () =>
      apiFetch<Budget>(`/budgets/${budgetId}`, {
        method: 'PUT',
        body: {
          name: budget.data?.name,
          notes: budget.data?.notes,
          lines: rows
            .filter((row) => toUnits(yearly(row.id)) > 0n)
            .map((row) => ({
              account_id: row.id,
              amounts: spread(yearly(row.id), budget.data?.periods.length ?? 12),
            })),
        },
      }),
    onSuccess: async () => {
      setTyped({})
      await queryClient.invalidateQueries({ queryKey: key('budgets') })
      await onChanged()
    },
  })
  const remove = useMutation({
    mutationFn: () => apiFetch(`/budgets/${budgetId}`, { method: 'DELETE' }),
    onSuccess: onDeleted,
  })
  const actual = (accountId: number) => report.data?.rows.find((row) => row.account_id === accountId)

  if (budget.isPending) return <Loader aria-label="Loading budget" />
  return (
    <Stack>
      <FormError error={budget.error ?? report.error ?? save.error ?? remove.error} />
      <Group align="flex-end">
        <TextInput
          label="Compare up to"
          type="date"
          value={dateTo}
          onChange={(event) => setDateTo(event.currentTarget.value)}
        />
        {report.data && (
          <Text c="dimmed" pb={6}>
            Profit so far: {money(report.data.profit_actual)} against a budget of{' '}
            {money(report.data.profit_budget)}.
          </Text>
        )}
      </Group>
      <Table.ScrollContainer minWidth={720}>
        <Table verticalSpacing="xs" aria-label="Budget">
          <Table.Thead>
            <Table.Tr>
              <Table.Th>Account</Table.Th>
              <Table.Th w={170}>Budget for the year</Table.Th>
              <Table.Th ta="right">Budget so far</Table.Th>
              <Table.Th ta="right">Actual so far</Table.Th>
              <Table.Th ta="right">Difference</Table.Th>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {(['income', 'expense'] as const).map((type) => [
              <Table.Tr key={type}>
                <Table.Th colSpan={5}>{type === 'income' ? 'Income' : 'Expenses'}</Table.Th>
              </Table.Tr>,
              ...rows
                .filter((row) => row.type === type)
                .map((row) => {
                  const figures = actual(row.id)
                  return (
                    <Table.Tr key={row.id}>
                      <Table.Td>
                        {row.code} {row.name}
                      </Table.Td>
                      <Table.Td>
                        <TextInput
                          aria-label={`Budget for ${row.code} ${row.name}`}
                          inputMode="decimal"
                          ta="right"
                          disabled={!canEdit}
                          value={yearly(row.id)}
                          onChange={(event) =>
                            setTyped({ ...typed, [row.id]: event.currentTarget.value })
                          }
                          error={
                            yearly(row.id).trim() !== '' && !isAmount(yearly(row.id))
                              ? 'Use an amount like 12000'
                              : undefined
                          }
                        />
                      </Table.Td>
                      <Table.Td ta="right">{figures ? money(figures.budget) : ''}</Table.Td>
                      <Table.Td ta="right">{figures ? money(figures.actual) : ''}</Table.Td>
                      <Table.Td ta="right">{figures ? money(figures.difference) : ''}</Table.Td>
                    </Table.Tr>
                  )
                }),
            ])}
          </Table.Tbody>
        </Table>
      </Table.ScrollContainer>
      {canEdit && (
        <Group justify="space-between">
          <DeleteButton
            label="Delete budget"
            pending={remove.isPending}
            onConfirm={() => remove.mutate()}
          />
          <Button disabled={!valid} loading={save.isPending} onClick={() => save.mutate()}>
            Save budget
          </Button>
        </Group>
      )}
    </Stack>
  )
}
