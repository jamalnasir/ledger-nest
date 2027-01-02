import { zodResolver } from '@hookform/resolvers/zod'
import {
  Badge,
  Button,
  Checkbox,
  Group,
  Loader,
  Modal,
  NativeSelect,
  SimpleGrid,
  Stack,
  Table,
  Text,
  TextInput,
  Title,
} from '@mantine/core'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useForm, useWatch } from 'react-hook-form'
import { z } from 'zod'

import { apiFetch } from '../../api/client.ts'
import type { Item } from '../../api/item-types.ts'
import type { LedgerAccount } from '../../api/ledger-types.ts'
import type { TaxRate } from '../../api/sales-types.ts'
import { can } from '../../api/types.ts'
import { DeleteButton } from '../../components/DeleteButton.tsx'
import { FormError } from '../../components/FormError.tsx'
import { fromUnits, isAmount, toUnits } from '../../utils/decimal.ts'
import { formatMoney } from '../../utils/money.ts'
import { useOrganisation } from '../auth/auth-context.ts'
import { postableAccounts, useAccounts, useLedgerKey } from '../ledger/ledger-api.ts'
import { percentLabel, useTaxRates } from '../sales/sales-api.ts'
import { formatQuantity } from '../inventory/inventory-api.ts'
import { useItems } from './items-api.ts'

const price = z
  .string()
  .trim()
  .refine((value) => value === '' || isAmount(value), 'Use a price like 1250.00')

const schema = z.object({
  code: z.string().trim().min(1, 'Enter a code').max(50),
  name: z.string().trim().min(1, 'Enter a name').max(200),
  description: z.string().trim().max(255),
  kind: z.enum(['service', 'product']),
  unit: z.string().trim().max(20),
  sale_price: price,
  purchase_price: price,
  income_account_id: z.string(),
  expense_account_id: z.string(),
  sale_tax_rate_id: z.string(),
  purchase_tax_rate_id: z.string(),
  is_active: z.boolean(),
  track_stock: z.boolean(),
  reorder_level: price,
})
type FormValues = z.infer<typeof schema>

const id = (value: number | null) => (value === null ? '' : String(value))
const numberOrNull = (value: string) => (value ? Number(value) : null)

/** What the company sells and buys. Choosing an item on a line fills the line in. */
export function ItemsPage() {
  const organisation = useOrganisation()
  const queryClient = useQueryClient()
  const key = useLedgerKey()
  const canEdit = can(organisation, 'sales', 'draft') || can(organisation, 'purchases', 'draft')
  const items = useItems()
  const accounts = useAccounts()
  const taxRates = useTaxRates()
  // `null`: closed. `'new'`: adding. Otherwise the item being edited.
  const [editing, setEditing] = useState<Item | 'new' | null>(null)
  const done = async () => {
    setEditing(null)
    await queryClient.invalidateQueries({ queryKey: key('items') })
  }
  const money = (value: string | null) =>
    value === null ? '' : formatMoney(value, organisation.base_currency)

  return (
    <Stack>
      <Group justify="space-between" align="flex-start">
        <div>
          <Title order={2}>Products and services</Title>
          <Text c="dimmed" maw={640}>
            What you sell and buy, each with its usual price, account and tax. Choose one on
            an invoice, quotation, bill or order line and the line is filled in; you can
            still change it there. For a product, switch on “Track stock” to count it in
            Inventory.
          </Text>
        </div>
        {canEdit && <Button onClick={() => setEditing('new')}>New item</Button>}
      </Group>

      <FormError error={items.error ?? accounts.error ?? taxRates.error} />
      {items.isPending && <Loader aria-label="Loading items" />}
      {items.data?.length === 0 && (
        <Text c="dimmed">
          No items yet. Add the things you invoice most often, so you do not type them again.
        </Text>
      )}
      {items.data && items.data.length > 0 && (
        <Table.ScrollContainer minWidth={800}>
          <Table verticalSpacing="sm">
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Code</Table.Th>
                <Table.Th>Name</Table.Th>
                <Table.Th>Kind</Table.Th>
                <Table.Th>Unit</Table.Th>
                <Table.Th ta="right">Sale price</Table.Th>
                <Table.Th ta="right">Purchase price</Table.Th>
                <Table.Th ta="right">In stock</Table.Th>
                <Table.Th w={80} />
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {items.data.map((item) => (
                <Table.Tr key={item.id}>
                  <Table.Td>{item.code}</Table.Td>
                  <Table.Td>
                    <Group gap="xs">
                      {item.name}
                      {!item.is_active && (
                        <Badge color="gray" variant="light">
                          inactive
                        </Badge>
                      )}
                    </Group>
                  </Table.Td>
                  <Table.Td>{item.kind === 'product' ? 'Product' : 'Service'}</Table.Td>
                  <Table.Td>{item.unit}</Table.Td>
                  <Table.Td ta="right">{money(item.sale_price)}</Table.Td>
                  <Table.Td ta="right">{money(item.purchase_price)}</Table.Td>
                  <Table.Td ta="right">
                    {item.quantity_on_hand === null ? '' : formatQuantity(item.quantity_on_hand)}
                  </Table.Td>
                  <Table.Td ta="right">
                    {canEdit && (
                      <Button
                        variant="subtle"
                        size="compact-sm"
                        aria-label={`Edit ${item.name}`}
                        onClick={() => setEditing(item)}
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
        title={editing === 'new' ? 'New item' : 'Edit item'}
        size="lg"
      >
        {editing !== null && accounts.data && taxRates.data && (
          <ItemForm
            item={editing === 'new' ? null : editing}
            accounts={postableAccounts(accounts.data)}
            taxRates={taxRates.data}
            currency={organisation.base_currency}
            onDone={done}
          />
        )}
      </Modal>
    </Stack>
  )
}

interface ItemFormProps {
  item: Item | null
  accounts: LedgerAccount[]
  taxRates: TaxRate[]
  currency: string
  onDone: () => Promise<void>
}

function ItemForm({ item, accounts, taxRates, currency, onDone }: ItemFormProps) {
  const shown = (value: string | null) => (value === null ? '' : fromUnits(toUnits(value)))
  const form = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: {
      code: item?.code ?? '',
      name: item?.name ?? '',
      description: item?.description ?? '',
      kind: item?.kind ?? 'service',
      unit: item?.unit ?? '',
      sale_price: shown(item?.sale_price ?? null),
      purchase_price: shown(item?.purchase_price ?? null),
      income_account_id: id(item?.income_account_id ?? null),
      expense_account_id: id(item?.expense_account_id ?? null),
      sale_tax_rate_id: id(item?.sale_tax_rate_id ?? null),
      purchase_tax_rate_id: id(item?.purchase_tax_rate_id ?? null),
      is_active: item?.is_active ?? true,
      track_stock: item?.track_stock ?? false,
      reorder_level: shown(item?.reorder_level ?? null),
    },
  })
  const [kind, trackStock] = useWatch({ control: form.control, name: ['kind', 'track_stock'] })
  const tracked = kind === 'product' && trackStock
  const save = useMutation({
    mutationFn: (values: FormValues) => {
      const body = {
        code: values.code,
        name: values.name,
        description: values.description || null,
        kind: values.kind,
        unit: values.unit || null,
        sale_price: values.sale_price || null,
        purchase_price: values.purchase_price || null,
        income_account_id: numberOrNull(values.income_account_id),
        expense_account_id: numberOrNull(values.expense_account_id),
        sale_tax_rate_id: numberOrNull(values.sale_tax_rate_id),
        purchase_tax_rate_id: numberOrNull(values.purchase_tax_rate_id),
        is_active: values.is_active,
        track_stock: values.kind === 'product' && values.track_stock,
        reorder_level:
          values.kind === 'product' && values.track_stock ? values.reorder_level || null : null,
      }
      return item
        ? apiFetch(`/items/${item.id}`, { method: 'PUT', body })
        : apiFetch('/items', { method: 'POST', body })
    },
    onSuccess: onDone,
  })
  const remove = useMutation({
    mutationFn: () => apiFetch(`/items/${item?.id}`, { method: 'DELETE' }),
    onSuccess: onDone,
  })
  const errors = form.formState.errors
  const accountOptions = (types: LedgerAccount['type'][], none: string) => [
    { value: '', label: none },
    ...accounts
      .filter((account) => types.includes(account.type))
      .map((account) => ({ value: String(account.id), label: `${account.code} ${account.name}` })),
  ]
  const taxOptions = [
    { value: '', label: 'No tax' },
    ...taxRates
      .filter((rate) => rate.is_active)
      .map((rate) => ({ value: String(rate.id), label: `${rate.name} (${percentLabel(rate.rate)})` })),
  ]

  return (
    <form onSubmit={form.handleSubmit((values) => save.mutate(values))} noValidate>
      <Stack>
        <FormError error={save.error ?? remove.error} />
        <SimpleGrid cols={{ base: 1, sm: 2 }}>
          <TextInput
            label="Code"
            description="Your own short code or part number."
            error={errors.code?.message}
            {...form.register('code')}
          />
          <TextInput label="Name" error={errors.name?.message} {...form.register('name')} />
        </SimpleGrid>
        <TextInput
          label="Description on documents"
          description="Optional. Left empty, the name is printed."
          error={errors.description?.message}
          {...form.register('description')}
        />
        <SimpleGrid cols={{ base: 1, sm: 2 }}>
          <NativeSelect
            label="Kind"
            data={[
              { value: 'service', label: 'Service' },
              { value: 'product', label: 'Product' },
            ]}
            {...form.register('kind')}
          />
          <TextInput
            label="Unit"
            description="Optional: hour, day, piece, kg."
            error={errors.unit?.message}
            {...form.register('unit')}
          />
        </SimpleGrid>
        {kind === 'product' && (
          <SimpleGrid cols={{ base: 1, sm: 2 }}>
            <Checkbox
              label="Track stock"
              description="Count what is on hand. A bill adds to stock, an invoice takes from it, and the cost of what is sold is posted."
              mt="xs"
              {...form.register('track_stock')}
            />
            {tracked && (
              <TextInput
                label="Reorder level"
                description="Optional. Stock at or below this is marked as low."
                inputMode="decimal"
                error={errors.reorder_level?.message}
                {...form.register('reorder_level')}
              />
            )}
          </SimpleGrid>
        )}
        <Text fw={600}>When you sell it</Text>
        <SimpleGrid cols={{ base: 1, sm: 3 }}>
          <TextInput
            label={`Sale price (${currency})`}
            inputMode="decimal"
            error={errors.sale_price?.message}
            {...form.register('sale_price')}
          />
          <NativeSelect
            label="Income account"
            data={accountOptions(['income'], 'Choose on the line')}
            {...form.register('income_account_id')}
          />
          <NativeSelect label="Tax on sales" data={taxOptions} {...form.register('sale_tax_rate_id')} />
        </SimpleGrid>
        <Text fw={600}>When you buy it</Text>
        <SimpleGrid cols={{ base: 1, sm: 3 }}>
          <TextInput
            label={`Purchase price (${currency})`}
            inputMode="decimal"
            error={errors.purchase_price?.message}
            {...form.register('purchase_price')}
          />
          <NativeSelect
            label={tracked ? 'Cost of goods sold account' : 'Expense or asset account'}
            description={
              tracked
                ? 'Bills put it in the inventory account. Its cost goes here when it is sold.'
                : undefined
            }
            data={
              tracked
                ? accountOptions(['expense'], 'The one in the inventory settings')
                : accountOptions(['expense', 'asset'], 'Choose on the line')
            }
            {...form.register('expense_account_id')}
          />
          <NativeSelect
            label="Tax on purchases"
            data={taxOptions}
            {...form.register('purchase_tax_rate_id')}
          />
        </SimpleGrid>
        {item && (
          <Checkbox
            label="Active"
            description="An inactive item is not offered on new lines."
            {...form.register('is_active')}
          />
        )}
        <Group justify="space-between">
          {item ? (
            <DeleteButton pending={remove.isPending} onConfirm={() => remove.mutate()} />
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
