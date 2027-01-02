import { zodResolver } from '@hookform/resolvers/zod'
import {
  Button,
  CloseButton,
  Group,
  Loader,
  NativeSelect,
  Stack,
  Table,
  Text,
  TextInput,
  Title,
} from '@mantine/core'
import { useMutation, useQuery } from '@tanstack/react-query'
import { useFieldArray, useForm, useWatch } from 'react-hook-form'
import { Link, useNavigate } from 'react-router'
import { z } from 'zod'

import { apiFetch } from '../../api/client.ts'
import type {
  Adjustment,
  InventorySettings,
  StockReport,
  Warehouse,
} from '../../api/inventory-types.ts'
import type { Item } from '../../api/item-types.ts'
import type { LedgerAccount } from '../../api/ledger-types.ts'
import { FormError } from '../../components/FormError.tsx'
import { todayIso } from '../../utils/dates.ts'
import { isAmount } from '../../utils/decimal.ts'
import { formatMoney } from '../../utils/money.ts'
import { useOrganisation } from '../auth/auth-context.ts'
import { itemOptions, useItems } from '../items/items-api.ts'
import { postableAccounts, useAccounts } from '../ledger/ledger-api.ts'
import {
  formatQuantity,
  useInventoryKey,
  useInventorySettings,
  useRefreshInventory,
  useWarehouses,
  warehouseOptions,
} from './inventory-api.ts'

const SIGNED = /^[+-]?\d+(\.\d{1,4})?$/

const lineSchema = z.object({
  item_id: z.string().min(1, 'Choose an item'),
  change: z
    .string()
    .trim()
    .refine((value) => SIGNED.test(value) && Number(value) !== 0, 'Use a change like 5 or -2'),
  unit_cost: z
    .string()
    .trim()
    .refine((value) => value === '' || isAmount(value), 'Use a cost like 12.50'),
})

const schema = z.object({
  adjustment_date: z.string().min(1, 'Choose a date'),
  warehouse_id: z.string().min(1, 'Choose a warehouse'),
  account_id: z.string().min(1, 'Choose an account'),
  reason: z.string().trim().max(255),
  lines: z.array(lineSchema).min(1),
})
type FormValues = z.infer<typeof schema>

/** Adds stock or takes it away: opening stock, a count, damage, loss. */
export function AdjustmentFormPage() {
  const items = useItems()
  const warehouses = useWarehouses()
  const accounts = useAccounts()
  const settings = useInventorySettings()
  const error = items.error ?? warehouses.error ?? accounts.error ?? settings.error
  if (error) return <FormError error={error} />
  if (!items.data || !warehouses.data || !accounts.data || !settings.data) {
    return <Loader aria-label="Loading" />
  }
  return (
    <AdjustmentForm
      items={items.data.filter((item) => item.track_stock)}
      warehouses={warehouses.data}
      accounts={accounts.data}
      settings={settings.data}
    />
  )
}

interface FormProps {
  items: Item[]
  warehouses: Warehouse[]
  accounts: LedgerAccount[]
  settings: InventorySettings
}

function AdjustmentForm({ items, warehouses, accounts, settings }: FormProps) {
  const organisation = useOrganisation()
  const navigate = useNavigate()
  const refresh = useRefreshInventory()
  const key = useInventoryKey()
  const blankLine = { item_id: '', change: '', unit_cost: '' }
  const active = warehouses.filter((warehouse) => warehouse.is_active)
  const offsets = postableAccounts(accounts).filter(
    (account) => account.id !== settings.inventory_account_id,
  )

  const form = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: {
      adjustment_date: todayIso(),
      warehouse_id: String((active.find((w) => w.is_default) ?? active[0])?.id ?? ''),
      account_id: '',
      reason: '',
      lines: [blankLine],
    },
  })
  const lines = useFieldArray({ control: form.control, name: 'lines' })
  const watched = useWatch({ control: form.control, name: 'lines' })
  const warehouseId = useWatch({ control: form.control, name: 'warehouse_id' })

  // What the chosen warehouse holds now, to show beside each line.
  const stock = useQuery({
    queryKey: key('stock', `warehouse_id=${warehouseId}`),
    queryFn: () => apiFetch<StockReport>(`/inventory/stock?warehouse_id=${warehouseId}`),
    enabled: warehouseId !== '',
  })
  const held = (itemId: string) => stock.data?.rows.find((row) => String(row.item_id) === itemId)

  const save = useMutation({
    mutationFn: (values: FormValues) =>
      apiFetch<Adjustment>('/inventory/adjustments', {
        method: 'POST',
        body: {
          adjustment_date: values.adjustment_date,
          warehouse_id: Number(values.warehouse_id),
          account_id: Number(values.account_id),
          reason: values.reason || null,
          lines: values.lines.map((line) => ({
            item_id: Number(line.item_id),
            quantity: line.change.replace(/^\+/, ''),
            unit_cost: Number(line.change) > 0 && line.unit_cost ? line.unit_cost : null,
          })),
        },
      }),
    onSuccess: async (saved) => {
      await refresh()
      await navigate(`/inventory/adjustments/${saved.id}`)
    },
  })
  const errors = form.formState.errors

  if (items.length === 0) {
    return (
      <Text c="dimmed">
        No stock items yet. Under Products and services, make a product and switch on “Track
        stock” first.
      </Text>
    )
  }

  return (
    <form onSubmit={form.handleSubmit((values) => save.mutate(values))} noValidate>
      <Stack>
        <Title order={3}>New stock adjustment</Title>
        <FormError error={save.error ?? stock.error} />
        <Group align="flex-start">
          <TextInput
            label="Date"
            type="date"
            error={errors.adjustment_date?.message}
            {...form.register('adjustment_date')}
          />
          <NativeSelect
            label="Warehouse"
            data={warehouseOptions(warehouses, warehouseId, 'Choose a warehouse')}
            error={errors.warehouse_id?.message}
            {...form.register('warehouse_id')}
          />
          <NativeSelect
            label="Against account"
            description="The other side of the entry: an expense for a loss or damage, equity for opening stock."
            miw={240}
            data={[
              { value: '', label: 'Choose an account' },
              ...offsets.map((a) => ({ value: String(a.id), label: `${a.code} ${a.name}` })),
            ]}
            error={errors.account_id?.message}
            {...form.register('account_id')}
          />
          <TextInput
            label="Reason"
            description="Optional, such as Opening stock or Stock count"
            miw={260}
            error={errors.reason?.message}
            {...form.register('reason')}
          />
        </Group>

        <Table.ScrollContainer minWidth={680}>
          <Table verticalSpacing="xs">
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Item</Table.Th>
                <Table.Th w={110} ta="right">
                  In stock
                </Table.Th>
                <Table.Th w={120}>Change</Table.Th>
                <Table.Th w={140}>Cost each</Table.Th>
                <Table.Th w={110} ta="right">
                  After
                </Table.Th>
                <Table.Th w={36} />
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {lines.fields.map((field, index) => {
                const line = watched[index]
                const row = held(line?.item_id ?? '')
                const now = Number(row?.quantity ?? 0)
                const change = SIGNED.test(line?.change ?? '') ? Number(line?.change) : 0
                return (
                  <Table.Tr key={field.id} style={{ verticalAlign: 'top' }}>
                    <Table.Td>
                      <NativeSelect
                        aria-label={`Item, line ${index + 1}`}
                        data={itemOptions(items, line?.item_id ?? '')}
                        error={errors.lines?.[index]?.item_id?.message}
                        {...form.register(`lines.${index}.item_id`)}
                      />
                    </Table.Td>
                    <Table.Td ta="right" pt="md">
                      {line?.item_id ? formatQuantity(row?.quantity ?? '0') : ''}
                    </Table.Td>
                    <Table.Td>
                      <TextInput
                        aria-label={`Change, line ${index + 1}`}
                        placeholder="5 or -2"
                        ta="right"
                        error={errors.lines?.[index]?.change?.message}
                        {...form.register(`lines.${index}.change`)}
                      />
                    </Table.Td>
                    <Table.Td>
                      <TextInput
                        aria-label={`Cost each, line ${index + 1}`}
                        inputMode="decimal"
                        ta="right"
                        disabled={change < 0}
                        placeholder={
                          row && Number(row.average_cost) > 0
                            ? formatMoney(row.average_cost, organisation.base_currency)
                            : undefined
                        }
                        error={errors.lines?.[index]?.unit_cost?.message}
                        {...form.register(`lines.${index}.unit_cost`)}
                      />
                    </Table.Td>
                    <Table.Td ta="right" pt="md">
                      {line?.item_id ? formatQuantity(String(+(now + change).toFixed(4))) : ''}
                    </Table.Td>
                    <Table.Td>
                      <CloseButton
                        aria-label={`Remove line ${index + 1}`}
                        disabled={lines.fields.length <= 1}
                        onClick={() => lines.remove(index)}
                      />
                    </Table.Td>
                  </Table.Tr>
                )
              })}
            </Table.Tbody>
          </Table>
        </Table.ScrollContainer>
        <Group>
          <Button variant="subtle" onClick={() => lines.append(blankLine)}>
            Add line
          </Button>
        </Group>
        <Text c="dimmed" size="sm" maw={640}>
          A positive change adds stock at the cost you give; left empty, at what the item
          costs now. A negative change takes stock away at what it cost.
        </Text>

        <Group>
          <Button type="submit" loading={save.isPending}>
            Record adjustment
          </Button>
          <Button variant="subtle" component={Link} to="/inventory/adjustments">
            Cancel
          </Button>
        </Group>
        <Text c="dimmed" size="sm">
          An adjustment changes stock and is posted to the books as it is recorded. To undo
          one, void it.
        </Text>
      </Stack>
    </form>
  )
}
