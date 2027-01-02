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
import type { StockReport, Transfer, Warehouse } from '../../api/inventory-types.ts'
import type { Item } from '../../api/item-types.ts'
import { FormError } from '../../components/FormError.tsx'
import { todayIso } from '../../utils/dates.ts'
import { isAmount, toUnits } from '../../utils/decimal.ts'
import { itemOptions, useItems } from '../items/items-api.ts'
import {
  formatQuantity,
  useInventoryKey,
  useRefreshInventory,
  useWarehouses,
  warehouseOptions,
} from './inventory-api.ts'

const lineSchema = z.object({
  item_id: z.string().min(1, 'Choose an item'),
  quantity: z
    .string()
    .trim()
    .refine((value) => isAmount(value) && toUnits(value) > 0n, 'Enter a quantity'),
})

const schema = z
  .object({
    transfer_date: z.string().min(1, 'Choose a date'),
    from_warehouse_id: z.string().min(1, 'Choose a warehouse'),
    to_warehouse_id: z.string().min(1, 'Choose a warehouse'),
    notes: z.string().trim().max(255),
    lines: z.array(lineSchema).min(1),
  })
  .refine((values) => values.from_warehouse_id !== values.to_warehouse_id, {
    path: ['to_warehouse_id'],
    message: 'Choose a different warehouse',
  })
type FormValues = z.infer<typeof schema>

/** Moves stock from one warehouse to another. */
export function TransferFormPage() {
  const items = useItems()
  const warehouses = useWarehouses()
  const error = items.error ?? warehouses.error
  if (error) return <FormError error={error} />
  if (!items.data || !warehouses.data) return <Loader aria-label="Loading" />
  return (
    <TransferForm
      items={items.data.filter((item) => item.track_stock)}
      warehouses={warehouses.data}
    />
  )
}

function TransferForm({ items, warehouses }: { items: Item[]; warehouses: Warehouse[] }) {
  const navigate = useNavigate()
  const refresh = useRefreshInventory()
  const key = useInventoryKey()
  const blankLine = { item_id: '', quantity: '' }
  const active = warehouses.filter((warehouse) => warehouse.is_active)

  const form = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: {
      transfer_date: todayIso(),
      from_warehouse_id: String((active.find((w) => w.is_default) ?? active[0])?.id ?? ''),
      to_warehouse_id: '',
      notes: '',
      lines: [blankLine],
    },
  })
  const lines = useFieldArray({ control: form.control, name: 'lines' })
  const watched = useWatch({ control: form.control, name: 'lines' })
  const [fromId, toId] = useWatch({
    control: form.control,
    name: ['from_warehouse_id', 'to_warehouse_id'],
  })

  const stock = useQuery({
    queryKey: key('stock', `warehouse_id=${fromId}`),
    queryFn: () => apiFetch<StockReport>(`/inventory/stock?warehouse_id=${fromId}`),
    enabled: fromId !== '',
  })
  const held = (itemId: string) =>
    stock.data?.rows.find((row) => String(row.item_id) === itemId)?.quantity ?? '0'

  const save = useMutation({
    mutationFn: (values: FormValues) =>
      apiFetch<Transfer>('/inventory/transfers', {
        method: 'POST',
        body: {
          transfer_date: values.transfer_date,
          from_warehouse_id: Number(values.from_warehouse_id),
          to_warehouse_id: Number(values.to_warehouse_id),
          notes: values.notes || null,
          lines: values.lines.map((line) => ({
            item_id: Number(line.item_id),
            quantity: line.quantity,
          })),
        },
      }),
    onSuccess: async (saved) => {
      await refresh()
      await navigate(`/inventory/transfers/${saved.id}`)
    },
  })
  const errors = form.formState.errors

  if (active.length < 2) {
    return (
      <Text c="dimmed">
        A transfer needs two warehouses. Add another under Warehouses and settings first.
      </Text>
    )
  }

  return (
    <form onSubmit={form.handleSubmit((values) => save.mutate(values))} noValidate>
      <Stack>
        <Title order={3}>New stock transfer</Title>
        <FormError error={save.error ?? stock.error} />
        <Group align="flex-start">
          <TextInput
            label="Date"
            type="date"
            error={errors.transfer_date?.message}
            {...form.register('transfer_date')}
          />
          <NativeSelect
            label="From"
            data={warehouseOptions(warehouses, fromId, 'Choose a warehouse')}
            error={errors.from_warehouse_id?.message}
            {...form.register('from_warehouse_id')}
          />
          <NativeSelect
            label="To"
            data={warehouseOptions(warehouses, toId, 'Choose a warehouse')}
            error={errors.to_warehouse_id?.message}
            {...form.register('to_warehouse_id')}
          />
          <TextInput
            label="Notes"
            description="Optional"
            miw={260}
            error={errors.notes?.message}
            {...form.register('notes')}
          />
        </Group>

        <Table.ScrollContainer minWidth={520}>
          <Table verticalSpacing="xs" maw={640}>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Item</Table.Th>
                <Table.Th w={130} ta="right">
                  In stock there
                </Table.Th>
                <Table.Th w={120}>Quantity</Table.Th>
                <Table.Th w={36} />
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {lines.fields.map((field, index) => (
                <Table.Tr key={field.id} style={{ verticalAlign: 'top' }}>
                  <Table.Td>
                    <NativeSelect
                      aria-label={`Item, line ${index + 1}`}
                      data={itemOptions(items, watched[index]?.item_id ?? '')}
                      error={errors.lines?.[index]?.item_id?.message}
                      {...form.register(`lines.${index}.item_id`)}
                    />
                  </Table.Td>
                  <Table.Td ta="right" pt="md">
                    {watched[index]?.item_id ? formatQuantity(held(watched[index].item_id)) : ''}
                  </Table.Td>
                  <Table.Td>
                    <TextInput
                      aria-label={`Quantity, line ${index + 1}`}
                      inputMode="decimal"
                      ta="right"
                      error={errors.lines?.[index]?.quantity?.message}
                      {...form.register(`lines.${index}.quantity`)}
                    />
                  </Table.Td>
                  <Table.Td>
                    <CloseButton
                      aria-label={`Remove line ${index + 1}`}
                      disabled={lines.fields.length <= 1}
                      onClick={() => lines.remove(index)}
                    />
                  </Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </Table.ScrollContainer>
        <Group>
          <Button variant="subtle" onClick={() => lines.append(blankLine)}>
            Add line
          </Button>
        </Group>

        <Group>
          <Button type="submit" loading={save.isPending}>
            Record transfer
          </Button>
          <Button variant="subtle" component={Link} to="/inventory/transfers">
            Cancel
          </Button>
        </Group>
        <Text c="dimmed" size="sm">
          Stock moves at what it cost. Nothing is posted to the ledger: the company owns the
          same stock as before.
        </Text>
      </Stack>
    </form>
  )
}
