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
} from '@mantine/core'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useForm, useWatch } from 'react-hook-form'
import { Link } from 'react-router'
import { z } from 'zod'

import { apiFetch } from '../../api/client.ts'
import { ACCOUNT_TYPES, type LedgerAccount } from '../../api/ledger-types.ts'
import { can } from '../../api/types.ts'
import { FormError } from '../../components/FormError.tsx'
import { useOrganisation } from '../auth/auth-context.ts'
import { useAccounts, useLedgerKey } from './ledger-api.ts'

const schema = z.object({
  code: z
    .string()
    .trim()
    .min(1, 'Enter a code')
    .max(20)
    .regex(/^[\w.-]+$/, 'Use letters, numbers, dots and dashes'),
  name: z.string().trim().min(1, 'Enter a name').max(200),
  type: z.enum(['asset', 'liability', 'equity', 'income', 'expense']),
  parent_id: z.string(),
  cash_flow: z.string(),
  is_intercompany: z.boolean(),
  is_active: z.boolean(),
})
type FormValues = z.infer<typeof schema>

/** An account followed by the accounts under it, each with its depth in the tree. */
function inTreeOrder(accounts: LedgerAccount[]): { account: LedgerAccount; depth: number }[] {
  const rows: { account: LedgerAccount; depth: number }[] = []
  const visit = (parentId: number | null, depth: number) => {
    for (const account of accounts) {
      if (account.parent_id === parentId) {
        rows.push({ account, depth })
        visit(account.id, depth + 1)
      }
    }
  }
  visit(null, 0)
  return rows
}

export function AccountsPage() {
  const organisation = useOrganisation()
  const queryClient = useQueryClient()
  const key = useLedgerKey()
  const canEdit = can(organisation, 'ledger', 'post')
  const accounts = useAccounts()
  // `null`: closed. `'new'`: adding. Otherwise the account being edited.
  const [editing, setEditing] = useState<LedgerAccount | 'new' | null>(null)
  const refresh = () => queryClient.invalidateQueries({ queryKey: key('accounts') })

  const addDefaults = useMutation({
    mutationFn: () => apiFetch('/ledger/accounts/defaults', { method: 'POST' }),
    onSuccess: refresh,
  })

  return (
    <>
      <Group justify="space-between">
        <Text c="dimmed">
          The accounts that journal entries are posted to. Open an account to see its entries.
        </Text>
        {canEdit && <Button onClick={() => setEditing('new')}>New account</Button>}
      </Group>

      <FormError error={accounts.error ?? addDefaults.error} />
      {accounts.isPending && <Loader aria-label="Loading accounts" />}
      {accounts.data?.length === 0 && (
        <Stack align="flex-start">
          <Text>This organisation has no accounts yet.</Text>
          {canEdit && (
            <Button
              variant="default"
              loading={addDefaults.isPending}
              onClick={() => addDefaults.mutate()}
            >
              Add the default chart of accounts
            </Button>
          )}
        </Stack>
      )}

      {accounts.data && accounts.data.length > 0 && (
        <Table.ScrollContainer minWidth={520}>
          <Table verticalSpacing="xs">
            <Table.Thead>
              <Table.Tr>
                <Table.Th w={120}>Code</Table.Th>
                <Table.Th>Name</Table.Th>
                <Table.Th w={100} />
              </Table.Tr>
            </Table.Thead>
            {ACCOUNT_TYPES.map((group) => {
              const rows = inTreeOrder(accounts.data.filter((a) => a.type === group.value))
              if (rows.length === 0) return null
              return (
                <Table.Tbody key={group.value}>
                  <Table.Tr>
                    <Table.Th colSpan={3} bg="var(--mantine-color-default-hover)">
                      {group.label}
                    </Table.Th>
                  </Table.Tr>
                  {rows.map(({ account, depth }) => (
                    <Table.Tr key={account.id}>
                      <Table.Td>{account.code}</Table.Td>
                      <Table.Td pl={`calc(var(--mantine-spacing-xs) + ${depth * 24}px)`}>
                        <Group gap="xs">
                          <Anchor component={Link} to={`/ledger/accounts/${account.id}`}>
                            {account.name}
                          </Anchor>
                          {!account.is_active && (
                            <Badge color="gray" variant="light">
                              inactive
                            </Badge>
                          )}
                        </Group>
                      </Table.Td>
                      <Table.Td ta="right">
                        {canEdit && (
                          <Button
                            variant="subtle"
                            size="compact-sm"
                            aria-label={`Edit ${account.code} ${account.name}`}
                            onClick={() => setEditing(account)}
                          >
                            Edit
                          </Button>
                        )}
                      </Table.Td>
                    </Table.Tr>
                  ))}
                </Table.Tbody>
              )
            })}
          </Table>
        </Table.ScrollContainer>
      )}

      <Modal
        opened={editing !== null}
        onClose={() => setEditing(null)}
        title={editing === 'new' ? 'New account' : 'Edit account'}
      >
        {editing !== null && (
          <AccountForm
            account={editing === 'new' ? null : editing}
            accounts={accounts.data ?? []}
            onDone={() => {
              setEditing(null)
              return refresh()
            }}
          />
        )}
      </Modal>
    </>
  )
}

interface AccountFormProps {
  account: LedgerAccount | null
  accounts: LedgerAccount[]
  onDone: () => Promise<void>
}

function AccountForm({ account, accounts, onDone }: AccountFormProps) {
  const form = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: {
      code: account?.code ?? '',
      name: account?.name ?? '',
      type: account?.type ?? 'asset',
      parent_id: account?.parent_id ? String(account.parent_id) : '',
      cash_flow: account?.cash_flow ?? '',
      is_intercompany: account?.is_intercompany ?? false,
      is_active: account?.is_active ?? true,
    },
  })
  const type = useWatch({ control: form.control, name: 'type' })
  const parents = accounts.filter((other) => other.type === type && other.id !== account?.id)

  const save = useMutation({
    mutationFn: (values: FormValues) => {
      const shared = {
        code: values.code,
        name: values.name,
        parent_id: values.parent_id ? Number(values.parent_id) : null,
        cash_flow: values.cash_flow || null,
        is_intercompany: values.is_intercompany,
      }
      return account
        ? apiFetch(`/ledger/accounts/${account.id}`, {
            method: 'PATCH',
            body: { ...shared, is_active: values.is_active },
          })
        : apiFetch('/ledger/accounts', { method: 'POST', body: { ...shared, type: values.type } })
    },
    onSuccess: onDone,
  })
  const remove = useMutation({
    mutationFn: () => apiFetch(`/ledger/accounts/${account?.id}`, { method: 'DELETE' }),
    onSuccess: onDone,
  })
  const errors = form.formState.errors

  return (
    <form onSubmit={form.handleSubmit((values) => save.mutate(values))} noValidate>
      <Stack>
        <FormError error={save.error ?? remove.error} />
        <TextInput label="Code" error={errors.code?.message} {...form.register('code')} />
        <TextInput label="Name" error={errors.name?.message} {...form.register('name')} />
        <NativeSelect
          label="Type"
          description={account ? 'The type of an account cannot be changed.' : undefined}
          disabled={account !== null}
          data={ACCOUNT_TYPES.map((t) => ({ value: t.value, label: t.label }))}
          {...form.register('type', {
            // A parent must be of the same type, so a new type clears it.
            onChange: () => form.setValue('parent_id', ''),
          })}
        />
        <NativeSelect
          label="Under"
          description="Optional. An account with others under it only groups them."
          data={[
            { value: '', label: 'No parent account' },
            ...parents.map((p) => ({ value: String(p.id), label: `${p.code} ${p.name}` })),
          ]}
          {...form.register('parent_id')}
        />
        {type !== 'income' && type !== 'expense' && (
          <NativeSelect
            label="On the cash flow statement"
            description="Where a change in this account's balance is shown."
            data={[
              {
                value: '',
                label: type === 'equity' ? 'Default (financing)' : 'Default (operating)',
              },
              { value: 'operating', label: 'Operating: day-to-day trading' },
              { value: 'investing', label: 'Investing: equipment and other long-term assets' },
              { value: 'financing', label: 'Financing: owners and lenders' },
            ]}
            {...form.register('cash_flow')}
          />
        )}
        <Checkbox
          label="Between companies of the group"
          description="For what is owed to or by another of your companies, or sold to it. Such accounts are left out when the companies are added together."
          {...form.register('is_intercompany')}
        />
        {account && (
          <Checkbox
            label="Active"
            description="Inactive accounts keep their history but take no new entries."
            {...form.register('is_active')}
          />
        )}
        <Group justify="space-between">
          {account ? (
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
