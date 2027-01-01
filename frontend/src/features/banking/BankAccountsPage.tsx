import { zodResolver } from '@hookform/resolvers/zod'
import {
  Anchor,
  Badge,
  Button,
  Checkbox,
  Group,
  Loader,
  Modal,
  NativeSelect,
  Stack,
  Table,
  Text,
  TextInput,
  Title,
} from '@mantine/core'
import { useMutation } from '@tanstack/react-query'
import { useState } from 'react'
import { useForm } from 'react-hook-form'
import { Link } from 'react-router'
import { z } from 'zod'

import { apiFetch } from '../../api/client.ts'
import type { BankAccount } from '../../api/banking-types.ts'
import type { LedgerAccount } from '../../api/ledger-types.ts'
import { roleAtLeast } from '../../api/types.ts'
import { FormError } from '../../components/FormError.tsx'
import { formatDate } from '../../utils/dates.ts'
import { formatMoney } from '../../utils/money.ts'
import { useOrganisation } from '../auth/auth-context.ts'
import { postableAccounts, useAccounts } from '../ledger/ledger-api.ts'
import { useBankAccounts, useRefreshBanking } from './banking-api.ts'

const schema = z.object({
  name: z.string().trim().min(1, 'Enter a name').max(100),
  account_id: z.string().min(1, 'Choose an account'),
  bank_name: z.string().trim().max(100),
  account_number: z.string().trim().max(50),
  is_active: z.boolean(),
})
type FormValues = z.infer<typeof schema>

export function BankAccountsPage() {
  const organisation = useOrganisation()
  const canEdit = roleAtLeast(organisation.role, 'accountant')
  const bankAccounts = useBankAccounts()
  const accounts = useAccounts()
  const refresh = useRefreshBanking()
  // `null`: closed. `'new'`: adding. Otherwise the bank account being edited.
  const [editing, setEditing] = useState<BankAccount | 'new' | null>(null)
  const money = (value: string) => formatMoney(value, organisation.base_currency)

  // Ledger accounts that can still be linked: assets not used by another bank account.
  const taken = new Set((bankAccounts.data ?? []).map((bank) => bank.account_id))
  const free = postableAccounts(accounts.data ?? []).filter(
    (account) => account.type === 'asset' && !taken.has(account.id),
  )

  return (
    <Stack>
      <Group justify="space-between" align="flex-start">
        <div>
          <Title order={2}>Banking</Title>
          <Text c="dimmed">
            Bank and cash accounts. Import statements and match them to the books.
          </Text>
        </div>
        {canEdit && <Button onClick={() => setEditing('new')}>New bank account</Button>}
      </Group>

      <FormError error={bankAccounts.error ?? accounts.error} />
      {bankAccounts.isPending && <Loader aria-label="Loading bank accounts" />}
      {bankAccounts.data?.length === 0 && (
        <Text c="dimmed">
          No bank accounts yet. Add one for each bank or cash account you want to reconcile.
        </Text>
      )}
      {bankAccounts.data && bankAccounts.data.length > 0 && (
        <Table.ScrollContainer minWidth={720}>
          <Table verticalSpacing="sm" highlightOnHover>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Bank account</Table.Th>
                <Table.Th>Ledger account</Table.Th>
                <Table.Th ta="right">Balance in the books</Table.Th>
                <Table.Th ta="right">To match</Table.Th>
                <Table.Th>Reconciled to</Table.Th>
                <Table.Th w={70} />
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {bankAccounts.data.map((bank) => (
                <Table.Tr key={bank.id}>
                  <Table.Td>
                    <Group gap="xs">
                      <Anchor component={Link} to={`/banking/${bank.id}`}>
                        {bank.name}
                      </Anchor>
                      {!bank.is_active && (
                        <Badge color="gray" variant="light">
                          inactive
                        </Badge>
                      )}
                    </Group>
                    {bank.bank_name && (
                      <Text size="sm" c="dimmed">
                        {bank.bank_name} {bank.account_number}
                      </Text>
                    )}
                  </Table.Td>
                  <Table.Td>
                    {bank.account_code} {bank.account_name}
                  </Table.Td>
                  <Table.Td ta="right">{money(bank.ledger_balance)}</Table.Td>
                  <Table.Td ta="right">
                    {bank.unmatched_lines > 0 ? (
                      <Badge color="yellow" variant="light">
                        {bank.unmatched_lines}
                      </Badge>
                    ) : (
                      ''
                    )}
                  </Table.Td>
                  <Table.Td>{bank.reconciled_to ? formatDate(bank.reconciled_to) : 'Never'}</Table.Td>
                  <Table.Td ta="right">
                    {canEdit && (
                      <Button
                        variant="subtle"
                        size="compact-sm"
                        aria-label={`Edit ${bank.name}`}
                        onClick={() => setEditing(bank)}
                      >
                        Edit
                      </Button>
                    )}
                  </Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </Table.ScrollContainer>
      )}

      <Modal
        opened={editing !== null}
        onClose={() => setEditing(null)}
        title={editing === 'new' ? 'New bank account' : 'Edit bank account'}
      >
        {editing !== null && (
          <BankAccountForm
            bank={editing === 'new' ? null : editing}
            accounts={
              editing === 'new'
                ? free
                : (accounts.data ?? []).filter(
                    (a) => a.id === editing.account_id || free.includes(a),
                  )
            }
            onDone={() => {
              setEditing(null)
              return refresh()
            }}
          />
        )}
      </Modal>
    </Stack>
  )
}

interface FormProps {
  bank: BankAccount | null
  accounts: LedgerAccount[]
  onDone: () => Promise<void>
}

function BankAccountForm({ bank, accounts, onDone }: FormProps) {
  const form = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: {
      name: bank?.name ?? '',
      account_id: String(bank?.account_id ?? accounts.find((a) => a.code === '1010')?.id ?? ''),
      bank_name: bank?.bank_name ?? '',
      account_number: bank?.account_number ?? '',
      is_active: bank?.is_active ?? true,
    },
  })
  const save = useMutation({
    mutationFn: (values: FormValues) => {
      const body = {
        name: values.name,
        account_id: Number(values.account_id),
        bank_name: values.bank_name || null,
        account_number: values.account_number || null,
        is_active: values.is_active,
      }
      return bank
        ? apiFetch(`/banking/accounts/${bank.id}`, { method: 'PUT', body })
        : apiFetch('/banking/accounts', { method: 'POST', body })
    },
    onSuccess: onDone,
  })
  const remove = useMutation({
    mutationFn: () => apiFetch(`/banking/accounts/${bank?.id}`, { method: 'DELETE' }),
    onSuccess: onDone,
  })
  const errors = form.formState.errors

  return (
    <form onSubmit={form.handleSubmit((values) => save.mutate(values))} noValidate>
      <Stack>
        <FormError error={save.error ?? remove.error} />
        <TextInput
          label="Name"
          placeholder="Main current account"
          error={errors.name?.message}
          {...form.register('name')}
        />
        <NativeSelect
          label="Ledger account"
          description="The asset account that holds this bank account's balance in the books."
          data={[
            { value: '', label: 'Choose an account' },
            ...accounts.map((a) => ({ value: String(a.id), label: `${a.code} ${a.name}` })),
          ]}
          error={errors.account_id?.message}
          {...form.register('account_id')}
        />
        <TextInput
          label="Bank"
          description="Optional"
          error={errors.bank_name?.message}
          {...form.register('bank_name')}
        />
        <TextInput
          label="Account number"
          description="Optional. Shown only to tell accounts apart."
          error={errors.account_number?.message}
          {...form.register('account_number')}
        />
        {bank && <Checkbox label="Active" {...form.register('is_active')} />}
        <Group justify="space-between">
          {bank ? (
            <Button
              variant="subtle"
              color="red"
              loading={remove.isPending}
              onClick={() => remove.mutate()}
            >
              Delete
            </Button>
          ) : (
            <span />
          )}
          <Button type="submit" loading={save.isPending}>
            Save
          </Button>
        </Group>
      </Stack>
    </form>
  )
}
