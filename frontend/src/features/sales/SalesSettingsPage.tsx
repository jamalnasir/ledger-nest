import { zodResolver } from '@hookform/resolvers/zod'
import {
  Badge,
  Button,
  Card,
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
import { useMutation, useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useForm } from 'react-hook-form'
import { z } from 'zod'

import { apiFetch } from '../../api/client.ts'
import type { LedgerAccount } from '../../api/ledger-types.ts'
import type { SalesSettings, TaxRate } from '../../api/sales-types.ts'
import { roleAtLeast } from '../../api/types.ts'
import { FormError } from '../../components/FormError.tsx'
import { isAmount } from '../../utils/decimal.ts'
import { useOrganisation } from '../auth/auth-context.ts'
import { postableAccounts, useAccounts } from '../ledger/ledger-api.ts'
import { percentLabel, useRefreshSales, useSalesKey, useTaxRates } from './sales-api.ts'

const schema = z.object({
  name: z.string().trim().min(1, 'Enter a name').max(100),
  rate: z
    .string()
    .trim()
    .refine((value) => isAmount(value) && Number(value) <= 100, 'Enter a percentage up to 100'),
  account_id: z.string().min(1, 'Choose an account'),
  is_active: z.boolean(),
})
type FormValues = z.infer<typeof schema>

export function SalesSettingsPage() {
  const organisation = useOrganisation()
  const canEdit = roleAtLeast(organisation.role, 'accountant')
  const key = useSalesKey()
  const refresh = useRefreshSales()
  const accounts = useAccounts()
  const taxRates = useTaxRates()
  const settings = useQuery({
    queryKey: key('settings'),
    queryFn: () => apiFetch<SalesSettings>('/sales/settings'),
  })
  // `null`: closed. `'new'`: adding. Otherwise the tax rate being edited.
  const [editing, setEditing] = useState<TaxRate | 'new' | null>(null)

  const setReceivable = useMutation({
    mutationFn: (accountId: string) =>
      apiFetch<SalesSettings>('/sales/settings', {
        method: 'PUT',
        body: { receivable_account_id: Number(accountId) },
      }),
    onSuccess: refresh,
  })

  const error = accounts.error ?? taxRates.error ?? settings.error
  if (error) return <FormError error={error} />
  if (!accounts.data || !taxRates.data || !settings.data) return <Loader aria-label="Loading" />

  const postable = postableAccounts(accounts.data)
  const accountName = (id: number) => {
    const account = accounts.data.find((a) => a.id === id)
    return account ? `${account.code} ${account.name}` : ''
  }
  const receivableId = settings.data.receivable_account_id

  return (
    <Stack>
      <Card withBorder>
        <Stack gap="xs">
          <Title order={4}>Accounts receivable</Title>
          <Text c="dimmed">
            The asset account that holds what customers owe. Posting an invoice adds to it and a
            payment takes from it. Invoices already posted keep the account they were posted to.
          </Text>
          <FormError error={setReceivable.error} />
          <NativeSelect
            aria-label="Accounts receivable account"
            maw={360}
            disabled={!canEdit || setReceivable.isPending}
            value={receivableId === null ? '' : String(receivableId)}
            onChange={(event) => {
              if (event.currentTarget.value) setReceivable.mutate(event.currentTarget.value)
            }}
            data={[
              ...(receivableId === null ? [{ value: '', label: 'Choose an account' }] : []),
              ...postable
                .filter((a) => a.type === 'asset' || a.id === receivableId)
                .map((a) => ({ value: String(a.id), label: `${a.code} ${a.name}` })),
            ]}
          />
        </Stack>
      </Card>

      <Card withBorder>
        <Stack gap="xs">
          <Group justify="space-between">
            <Title order={4}>Tax rates</Title>
            {canEdit && <Button onClick={() => setEditing('new')}>New tax rate</Button>}
          </Group>
          <Text c="dimmed">
            Taxes you charge on invoice lines. The tax collected goes to the liability account
            of the rate. Changing a rate does not change invoices saved before.
          </Text>
          {taxRates.data.length === 0 && <Text c="dimmed">No tax rates yet.</Text>}
          {taxRates.data.length > 0 && (
            <Table verticalSpacing="xs">
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>Name</Table.Th>
                  <Table.Th ta="right">Rate</Table.Th>
                  <Table.Th>Account</Table.Th>
                  <Table.Th w={80} />
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {taxRates.data.map((rate) => (
                  <Table.Tr key={rate.id}>
                    <Table.Td>
                      <Group gap="xs">
                        {rate.name}
                        {!rate.is_active && (
                          <Badge color="gray" variant="light">
                            inactive
                          </Badge>
                        )}
                      </Group>
                    </Table.Td>
                    <Table.Td ta="right">{percentLabel(rate.rate)}</Table.Td>
                    <Table.Td>{accountName(rate.account_id)}</Table.Td>
                    <Table.Td ta="right">
                      {canEdit && (
                        <Button
                          variant="subtle"
                          size="compact-sm"
                          aria-label={`Edit ${rate.name}`}
                          onClick={() => setEditing(rate)}
                        >
                          Edit
                        </Button>
                      )}
                    </Table.Td>
                  </Table.Tr>
                ))}
              </Table.Tbody>
            </Table>
          )}
        </Stack>
      </Card>

      <Modal
        opened={editing !== null}
        onClose={() => setEditing(null)}
        title={editing === 'new' ? 'New tax rate' : 'Edit tax rate'}
      >
        {editing !== null && (
          <TaxRateForm
            rate={editing === 'new' ? null : editing}
            accounts={postable.filter((a) => a.type === 'liability')}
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

interface TaxRateFormProps {
  rate: TaxRate | null
  /** Liability accounts the tax can go to. */
  accounts: LedgerAccount[]
  onDone: () => Promise<void>
}

function TaxRateForm({ rate, accounts, onDone }: TaxRateFormProps) {
  // Sales tax payable is 2100 in the default chart.
  const defaultAccount = accounts.find((a) => a.code === '2100') ?? accounts[0]
  const form = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: {
      name: rate?.name ?? '',
      rate: rate ? rate.rate.replace(/\.?0+$/, '') : '',
      account_id: String(rate?.account_id ?? defaultAccount?.id ?? ''),
      is_active: rate?.is_active ?? true,
    },
  })

  const save = useMutation({
    mutationFn: (values: FormValues) => {
      const body = { ...values, account_id: Number(values.account_id) }
      return rate
        ? apiFetch(`/sales/tax-rates/${rate.id}`, { method: 'PUT', body })
        : apiFetch('/sales/tax-rates', { method: 'POST', body })
    },
    onSuccess: onDone,
  })
  const remove = useMutation({
    mutationFn: () => apiFetch(`/sales/tax-rates/${rate?.id}`, { method: 'DELETE' }),
    onSuccess: onDone,
  })
  const errors = form.formState.errors

  return (
    <form onSubmit={form.handleSubmit((values) => save.mutate(values))} noValidate>
      <Stack>
        <FormError error={save.error ?? remove.error} />
        <TextInput
          label="Name"
          placeholder="Sales tax"
          error={errors.name?.message}
          {...form.register('name')}
        />
        <TextInput
          label="Rate (%)"
          inputMode="decimal"
          error={errors.rate?.message}
          {...form.register('rate')}
        />
        <NativeSelect
          label="Tax collected goes to"
          data={[
            { value: '', label: 'Choose a liability account' },
            ...accounts.map((a) => ({ value: String(a.id), label: `${a.code} ${a.name}` })),
          ]}
          error={errors.account_id?.message}
          {...form.register('account_id')}
        />
        {rate && (
          <Checkbox
            label="Active"
            description="An inactive rate is not offered on new invoice lines."
            {...form.register('is_active')}
          />
        )}
        <Group justify="space-between">
          {rate ? (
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
