import { zodResolver } from '@hookform/resolvers/zod'
import {
  Alert,
  Button,
  CloseButton,
  Group,
  Loader,
  NativeSelect,
  Stack,
  Table,
  Text,
  Textarea,
  TextInput,
  Title,
} from '@mantine/core'
import { useMutation, useQuery } from '@tanstack/react-query'
import { useFieldArray, useForm, useWatch } from 'react-hook-form'
import { Link, useNavigate, useParams } from 'react-router'
import { z } from 'zod'

import { apiFetch } from '../../api/client.ts'
import type { LedgerAccount } from '../../api/ledger-types.ts'
import type { PurchaseOrder } from '../../api/purchase-order-types.ts'
import type { Vendor } from '../../api/purchases-types.ts'
import type { TaxRate } from '../../api/sales-types.ts'
import { FormError } from '../../components/FormError.tsx'
import { todayIso } from '../../utils/dates.ts'
import { currencyPlaces, fromUnits, isAmount, multiplyUnits, toUnits } from '../../utils/decimal.ts'
import { formatMoney } from '../../utils/money.ts'
import { useOrganisation } from '../auth/auth-context.ts'
import { itemOptions, lineFromItem, useItems } from '../items/items-api.ts'
import { postableAccounts, useAccounts } from '../ledger/ledger-api.ts'
import { percentLabel, useTaxRates } from '../sales/sales-api.ts'
import { usePurchasesKey, useRefreshPurchases, useVendors } from './purchases-api.ts'

const lineSchema = z.object({
  description: z.string().trim().min(1, 'Describe the line').max(255),
  quantity: z
    .string()
    .trim()
    .refine((value) => isAmount(value) && toUnits(value) > 0n, 'Enter a quantity'),
  unit_price: z
    .string()
    .trim()
    .refine((value) => isAmount(value), 'Use a price like 1250.00'),
  account_id: z.string().min(1, 'Choose an account'),
  tax_rate_id: z.string(),
  item_id: z.string(),
})

const schema = z
  .object({
    vendor_id: z.string().min(1, 'Choose a vendor'),
    order_date: z.string().min(1, 'Choose a date'),
    expected_date: z.string(),
    reference: z.string().trim().max(100),
    notes: z.string().trim().max(1000),
    lines: z.array(lineSchema).min(1),
  })
  .refine((values) => !values.expected_date || values.expected_date >= values.order_date, {
    message: 'Before the order date',
    path: ['expected_date'],
  })
type FormValues = z.infer<typeof schema>

/** Creates a purchase order, or edits a draft when the address has an order id. */
export function PurchaseOrderFormPage() {
  const { orderId } = useParams()
  const key = usePurchasesKey()
  const accounts = useAccounts()
  const vendors = useVendors()
  const taxRates = useTaxRates()
  const order = useQuery({
    queryKey: key('order', orderId),
    queryFn: () => apiFetch<PurchaseOrder>(`/purchases/orders/${orderId}`),
    enabled: orderId !== undefined,
  })

  const error = accounts.error ?? vendors.error ?? taxRates.error ?? order.error
  if (error) return <FormError error={error} />
  if (!accounts.data || !vendors.data || !taxRates.data) return <Loader aria-label="Loading" />
  if (orderId !== undefined && !order.data) return <Loader aria-label="Loading" />
  if (order.data && order.data.status !== 'draft') {
    return (
      <Alert color="yellow" variant="light">
        This order is {order.data.status} and cannot be changed.{' '}
        <Link to={`/purchases/orders/${order.data.id}`}>Open it</Link> instead.
      </Alert>
    )
  }
  if (vendors.data.length === 0) {
    return (
      <Alert color="blue" variant="light">
        Add a vendor first, on the <Link to="/purchases/vendors">Vendors</Link> page.
      </Alert>
    )
  }
  return (
    <OrderForm
      key={orderId ?? 'new'}
      accounts={accounts.data}
      vendors={vendors.data}
      taxRates={taxRates.data}
      order={order.data}
    />
  )
}

interface FormProps {
  accounts: LedgerAccount[]
  vendors: Vendor[]
  taxRates: TaxRate[]
  order?: PurchaseOrder
}

function OrderForm({ accounts, vendors, taxRates, order }: FormProps) {
  const organisation = useOrganisation()
  const navigate = useNavigate()
  const refresh = useRefreshPurchases()
  const places = currencyPlaces(organisation.base_currency)
  const money = (units: bigint) => formatMoney(fromUnits(units), organisation.base_currency)

  const postable = postableAccounts(accounts)
  const lineAccounts = [
    ...postable.filter((a) => a.type === 'expense'),
    ...postable.filter((a) => a.type === 'asset'),
  ]
  const blankLine = {
    description: '',
    quantity: '1',
    unit_price: '',
    account_id: '',
    tax_rate_id: '',
    item_id: '',
  }
  // The item column appears only for a company that has items.
  const items = useItems().data ?? []
  const shown = (value: string) => fromUnits(toUnits(value))

  const form = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: order
      ? {
          vendor_id: String(order.vendor_id),
          order_date: order.order_date,
          expected_date: order.expected_date ?? '',
          reference: order.reference ?? '',
          notes: order.notes ?? '',
          lines: order.lines.map((line) => ({
            description: line.description,
            quantity: shown(line.quantity).replace(/\.00$/, ''),
            unit_price: shown(line.unit_price),
            account_id: String(line.account_id),
            tax_rate_id: line.tax_rate_id === null ? '' : String(line.tax_rate_id),
            item_id: line.item_id === null ? '' : String(line.item_id),
          })),
        }
      : {
          vendor_id: '',
          order_date: todayIso(),
          expected_date: '',
          reference: '',
          notes: '',
          lines: [blankLine],
        },
  })
  const lines = useFieldArray({ control: form.control, name: 'lines' })
  const watched = useWatch({ control: form.control, name: 'lines' })

  // A preview: the server works the amounts out again when the order is saved.
  const rateOf = (id: string) => taxRates.find((rate) => String(rate.id) === id)?.rate ?? '0'
  const amounts = watched.map((line) => {
    const amount = multiplyUnits(toUnits(line.quantity ?? ''), toUnits(line.unit_price ?? ''), places)
    return { amount, tax: multiplyUnits(amount, toUnits(rateOf(line.tax_rate_id ?? '')), places, 100n) }
  })
  const subtotal = amounts.reduce((sum, line) => sum + line.amount, 0n)
  const tax = amounts.reduce((sum, line) => sum + line.tax, 0n)

  const save = useMutation({
    mutationFn: (values: FormValues) => {
      const body = {
        vendor_id: Number(values.vendor_id),
        order_date: values.order_date,
        expected_date: values.expected_date || null,
        reference: values.reference || null,
        notes: values.notes || null,
        lines: values.lines.map((line) => ({
          description: line.description,
          quantity: line.quantity,
          unit_price: line.unit_price,
          account_id: Number(line.account_id),
          tax_rate_id: line.tax_rate_id ? Number(line.tax_rate_id) : null,
          item_id: line.item_id ? Number(line.item_id) : null,
        })),
      }
      return order
        ? apiFetch<PurchaseOrder>(`/purchases/orders/${order.id}`, { method: 'PUT', body })
        : apiFetch<PurchaseOrder>('/purchases/orders', { method: 'POST', body })
    },
    onSuccess: async (saved) => {
      await refresh()
      await navigate(`/purchases/orders/${saved.id}`)
    },
  })
  const errors = form.formState.errors
  const used = new Set(order?.lines.map((line) => line.tax_rate_id))

  return (
    <form onSubmit={form.handleSubmit((values) => save.mutate(values))} noValidate>
      <Stack>
        <Title order={3}>{order ? 'Edit draft purchase order' : 'New purchase order'}</Title>
        <FormError error={save.error} />
        <Group align="flex-start">
          <NativeSelect
            label="Vendor"
            miw={240}
            data={[
              { value: '', label: 'Choose a vendor' },
              ...vendors
                .filter((v) => v.is_active || v.id === order?.vendor_id)
                .map((v) => ({ value: String(v.id), label: v.name })),
            ]}
            error={errors.vendor_id?.message}
            {...form.register('vendor_id')}
          />
          <TextInput
            label="Order date"
            type="date"
            error={errors.order_date?.message}
            {...form.register('order_date')}
          />
          <TextInput
            label="Expected"
            type="date"
            description="Optional: when it should arrive"
            error={errors.expected_date?.message}
            {...form.register('expected_date')}
          />
          <TextInput
            label="Reference"
            description="Optional, such as a quote number"
            error={errors.reference?.message}
            {...form.register('reference')}
          />
        </Group>

        <Table.ScrollContainer minWidth={720}>
          <Table verticalSpacing="xs">
            <Table.Thead>
              <Table.Tr>
                {items.length > 0 && <Table.Th w={150}>Item</Table.Th>}
                <Table.Th>Description</Table.Th>
                <Table.Th w={80}>Quantity</Table.Th>
                <Table.Th w={110}>Unit price</Table.Th>
                <Table.Th w={160}>Account</Table.Th>
                <Table.Th w={140}>Tax</Table.Th>
                <Table.Th w={100} ta="right">
                  Amount
                </Table.Th>
                <Table.Th w={36} />
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {lines.fields.map((field, index) => (
                <Table.Tr key={field.id} style={{ verticalAlign: 'top' }}>
                  {items.length > 0 && (
                    <Table.Td>
                      <NativeSelect
                        aria-label={`Item, line ${index + 1}`}
                        data={itemOptions(items, watched[index]?.item_id ?? '')}
                        value={watched[index]?.item_id ?? ''}
                        onChange={(event) => {
                          const item = items.find((i) => String(i.id) === event.currentTarget.value)
                          // Choosing an item fills the line in; it can still be changed.
                          lines.update(index, {
                            ...form.getValues(`lines.${index}`),
                            ...(item ? lineFromItem(item, 'purchases') : { item_id: '' }),
                          })
                        }}
                      />
                    </Table.Td>
                  )}
                  <Table.Td>
                    <TextInput
                      aria-label={`Description, line ${index + 1}`}
                      error={errors.lines?.[index]?.description?.message}
                      {...form.register(`lines.${index}.description`)}
                    />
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
                    <TextInput
                      aria-label={`Unit price, line ${index + 1}`}
                      inputMode="decimal"
                      ta="right"
                      error={errors.lines?.[index]?.unit_price?.message}
                      {...form.register(`lines.${index}.unit_price`)}
                    />
                  </Table.Td>
                  <Table.Td>
                    <NativeSelect
                      aria-label={`Account, line ${index + 1}`}
                      data={[
                        { value: '', label: 'Choose an account' },
                        ...lineAccounts.map((a) => ({
                          value: String(a.id),
                          label: `${a.code} ${a.name}`,
                        })),
                      ]}
                      error={errors.lines?.[index]?.account_id?.message}
                      {...form.register(`lines.${index}.account_id`)}
                    />
                  </Table.Td>
                  <Table.Td>
                    <NativeSelect
                      aria-label={`Tax, line ${index + 1}`}
                      data={[
                        { value: '', label: 'No tax' },
                        ...taxRates
                          .filter((rate) => rate.is_active || used.has(rate.id))
                          .map((rate) => ({
                            value: String(rate.id),
                            label: `${rate.name} (${percentLabel(rate.rate)})`,
                          })),
                      ]}
                      {...form.register(`lines.${index}.tax_rate_id`)}
                    />
                  </Table.Td>
                  <Table.Td ta="right" pt="md">
                    {money(amounts[index]?.amount ?? 0n)}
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

        <Group justify="space-between" align="flex-start">
          <Button variant="subtle" onClick={() => lines.append(blankLine)}>
            Add line
          </Button>
          <Text fw={600} role="status">
            Total {money(subtotal + tax)}
            {tax > 0n && ` (including ${money(tax)} tax)`}
          </Text>
        </Group>

        <Textarea
          label="Notes"
          description="Optional"
          autosize
          minRows={2}
          maw={560}
          error={errors.notes?.message}
          {...form.register('notes')}
        />

        <Group>
          <Button type="submit" loading={save.isPending}>
            Save draft
          </Button>
          <Button
            variant="subtle"
            component={Link}
            to={order ? `/purchases/orders/${order.id}` : '/purchases/orders'}
          >
            Cancel
          </Button>
        </Group>
        <Text c="dimmed" size="sm">
          A draft can be changed freely. An accountant approves it, which gives it its number.
        </Text>
      </Stack>
    </form>
  )
}
