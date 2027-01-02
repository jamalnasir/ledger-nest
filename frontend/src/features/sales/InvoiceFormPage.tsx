import { zodResolver } from '@hookform/resolvers/zod'
import {
  Alert,
  Button,
  Checkbox,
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
import { useEffect } from 'react'
import { useFieldArray, useForm, useWatch } from 'react-hook-form'
import { Link, useLocation, useNavigate, useParams } from 'react-router'
import { z } from 'zod'

import { apiFetch } from '../../api/client.ts'
import type { LedgerAccount } from '../../api/ledger-types.ts'
import type { Customer, Invoice, InvoiceKind, TaxRate } from '../../api/sales-types.ts'
import { can } from '../../api/types.ts'
import { FormError } from '../../components/FormError.tsx'
import { todayIso } from '../../utils/dates.ts'
import { currencyPlaces, fromUnits, isAmount, includedTax, multiplyUnits, toUnits } from '../../utils/decimal.ts'
import { formatMoney } from '../../utils/money.ts'
import { useOrganisation } from '../auth/auth-context.ts'
import { projectOptions, useProjects } from '../projects/projects-api.ts'
import { currencyOptions, isRate, useLastRate } from '../ledger/currency.ts'
import {
  useInventorySettings,
  useWarehouses,
  warehouseOptions,
} from '../inventory/inventory-api.ts'
import { itemOptions, lineFromItem, useItems } from '../items/items-api.ts'
import {
  postableAccounts,
  tagOptions,
  useAccounts,
  useBranches,
  useDepartments,
} from '../ledger/ledger-api.ts'
import {
  kindName,
  percentLabel,
  useCustomers,
  useRefreshSales,
  useSalesKey,
  useTaxRates,
} from './sales-api.ts'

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
  warehouse_id: z.string(),
})

const schema = z
  .object({
    customer_id: z.string().min(1, 'Choose a customer'),
    invoice_date: z.string().min(1, 'Choose a date'),
    due_date: z.string(),
    reference: z.string().trim().max(100),
    notes: z.string().trim().max(1000),
    branch_id: z.string(),
    department_id: z.string(),
    project_id: z.string(),
    prices_include_tax: z.boolean(),
    // Empty: the company's own currency.
    currency: z.string(),
    exchange_rate: z.string().trim(),
    lines: z.array(lineSchema).min(1),
  })
  .refine((values) => values.currency === '' || isRate(values.exchange_rate), {
    message: 'Enter a rate like 1.0850',
    path: ['exchange_rate'],
  })
  .refine((values) => !values.due_date || values.due_date >= values.invoice_date, {
    message: 'The due date is before the invoice date',
    path: ['due_date'],
  })

type FormValues = z.infer<typeof schema>

/**
 * Creates an invoice or a credit note, or edits a draft when the address has an id.
 * `kind` is what a new document will be; a draft keeps the kind it was made with.
 */
export function InvoiceFormPage({ kind = 'invoice' }: { kind?: InvoiceKind }) {
  const { invoiceId } = useParams()
  const key = useSalesKey()
  const accounts = useAccounts()
  const customers = useCustomers()
  const taxRates = useTaxRates()
  // Waited for, so a stock item chosen at once already knows its inventory account.
  const stockSettings = useInventorySettings()
  const invoice = useQuery({
    queryKey: key('invoice', invoiceId),
    queryFn: () => apiFetch<Invoice>(`/sales/invoices/${invoiceId}`),
    enabled: invoiceId !== undefined,
  })

  const error = accounts.error ?? customers.error ?? taxRates.error ?? invoice.error
  if (error) return <FormError error={error} />
  if (!accounts.data || !customers.data || !taxRates.data || stockSettings.isPending) {
    return <Loader aria-label="Loading" />
  }
  if (invoiceId !== undefined && !invoice.data) return <Loader aria-label="Loading" />
  if (invoice.data && invoice.data.status !== 'draft') {
    return (
      <Alert color="yellow" variant="light">
        This {kindName(invoice.data.kind)} is {invoice.data.status} and cannot be changed.{' '}
        <Link to={`/sales/invoices/${invoice.data.id}`}>Open it</Link> instead.
      </Alert>
    )
  }
  if (customers.data.length === 0) {
    return (
      <Alert color="blue" variant="light">
        Add a customer first, on the <Link to="/sales/customers">Customers</Link> page.
      </Alert>
    )
  }
  return (
    <InvoiceForm
      // The key gives an edited draft a fresh form if the address changes to another invoice.
      key={invoiceId ?? `new-${kind}`}
      kind={invoice.data?.kind ?? kind}
      accounts={accounts.data}
      customers={customers.data}
      taxRates={taxRates.data}
      invoice={invoice.data}
    />
  )
}

interface FormProps {
  kind: InvoiceKind
  accounts: LedgerAccount[]
  customers: Customer[]
  taxRates: TaxRate[]
  invoice?: Invoice
}

function InvoiceForm({ kind, accounts, customers, taxRates, invoice }: FormProps) {
  const noun = kindName(kind)
  const organisation = useOrganisation()
  const navigate = useNavigate()
  const refresh = useRefreshSales()
  const canPost = can(organisation, 'sales', 'post')

  const incomeAccounts = postableAccounts(accounts).filter((a) => a.type === 'income')
  // Sales is 4000 in the default chart; otherwise the first income account.
  const defaultAccount = String(
    (incomeAccounts.find((a) => a.code === '4000') ?? incomeAccounts[0])?.id ?? '',
  )
  const blankLine = {
    description: '',
    quantity: '1',
    unit_price: '',
    account_id: defaultAccount,
    tax_rate_id: '',
    item_id: '',
    warehouse_id: '',
  }
  // The item column appears only for a company that has items.
  const items = useItems().data ?? []
  // The warehouse column appears only when there is a choice to make.
  const warehouses = useWarehouses().data ?? []
  const stockAccount = useInventorySettings().data?.inventory_account_id ?? null
  const isStock = (itemId: string | undefined) =>
    items.some((item) => String(item.id) === itemId && item.track_stock)
  const shown = (value: string) => fromUnits(toUnits(value))
  const prefill = (useLocation().state as { prefill?: Partial<FormValues> } | null)?.prefill

  const form = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: invoice
      ? {
          customer_id: String(invoice.customer_id),
          invoice_date: invoice.invoice_date,
          due_date: invoice.due_date,
          reference: invoice.reference ?? '',
          notes: invoice.notes ?? '',
          prices_include_tax: invoice.prices_include_tax,
          currency: invoice.currency ?? '',
          exchange_rate: invoice.exchange_rate ?? '',
          branch_id: invoice.branch_id === null ? '' : String(invoice.branch_id),
          department_id: invoice.department_id === null ? '' : String(invoice.department_id),
          project_id: invoice.project_id === null ? '' : String(invoice.project_id),
          lines: invoice.lines.map((line) => ({
            description: line.description,
            quantity: shown(line.quantity).replace(/\.00$/, ''),
            unit_price: shown(line.unit_price),
            account_id: String(line.account_id),
            tax_rate_id: line.tax_rate_id === null ? '' : String(line.tax_rate_id),
            item_id: line.item_id === null ? '' : String(line.item_id),
            warehouse_id: line.warehouse_id === null ? '' : String(line.warehouse_id),
          })),
        }
      : {
          customer_id: '',
          invoice_date: todayIso(),
          due_date: '',
          reference: '',
          notes: '',
          branch_id: '',
          department_id: '',
          project_id: '',
          prices_include_tax: false,
          currency: '',
          exchange_rate: '',
          lines: [blankLine],
          // What another page worked out, such as a document that was read: a start
          // to check and change, like anything typed here.
          ...prefill,
        },
  })
  const lines = useFieldArray({ control: form.control, name: 'lines' })
  // The amounts on the form are in the document's currency.
  const foreign = useWatch({ control: form.control, name: 'currency' })
  const currency = foreign || organisation.base_currency
  const places = currencyPlaces(currency)
  const money = (units: bigint) => formatMoney(fromUnits(units), currency)
  // A foreign currency starts from the rate last used for it.
  const lastRate = useLastRate(foreign).data
  useEffect(() => {
    if (lastRate && !form.getValues('exchange_rate')) form.setValue('exchange_rate', lastRate)
  }, [lastRate, form])
  const watched = useWatch({ control: form.control, name: 'lines' })
  const customerId = useWatch({ control: form.control, name: 'customer_id' })
  const customer = customers.find((c) => String(c.id) === customerId)
  // Shown only for a company that has branches or departments.
  const branches = useBranches().data ?? []
  const departments = useDepartments().data ?? []
  const projects = useProjects().data ?? []
  const [branchId, departmentId] = useWatch({ control: form.control, name: ['branch_id', 'department_id'] })

  // A preview: the server works the amounts out again when the invoice is saved.
  const pricesIncludeTax = useWatch({ control: form.control, name: 'prices_include_tax' })
  const amounts = watched.map((line) => {
    const value = multiplyUnits(toUnits(line.quantity ?? ''), toUnits(line.unit_price ?? ''), places)
    const rate = taxRates.find((item) => String(item.id) === (line.tax_rate_id ?? ''))
    // Under the reverse charge the seller charges nothing: the buyer accounts for the tax.
    if (!rate || rate.kind === 'reverse_charge') return { amount: value, tax: 0n }
    if (pricesIncludeTax) {
      const tax = includedTax(value, toUnits(rate.rate), places)
      return { amount: value - tax, tax }
    }
    return { amount: value, tax: multiplyUnits(value, toUnits(rate.rate), places, 100n) }
  })
  const chooseWarehouse =
    warehouses.filter((warehouse) => warehouse.is_active).length > 1 &&
    watched.some((line) => isStock(line.item_id))
  const subtotal = amounts.reduce((sum, line) => sum + line.amount, 0n)
  const tax = amounts.reduce((sum, line) => sum + line.tax, 0n)

  const save = useMutation({
    mutationFn: async ({ values, post }: { values: FormValues; post: boolean }) => {
      const body = {
        customer_id: Number(values.customer_id),
        invoice_date: values.invoice_date,
        due_date: kind === 'invoice' ? values.due_date || null : null,
        reference: values.reference || null,
        notes: values.notes || null,
        prices_include_tax: values.prices_include_tax,
        currency: values.currency || null,
        exchange_rate: values.currency ? values.exchange_rate : null,
        branch_id: values.branch_id ? Number(values.branch_id) : null,
        department_id: values.department_id ? Number(values.department_id) : null,
project_id: values.project_id ? Number(values.project_id) : null,
        lines: values.lines.map((line) => ({
          description: line.description,
          quantity: line.quantity,
          unit_price: line.unit_price,
          account_id: Number(line.account_id),
          tax_rate_id: line.tax_rate_id ? Number(line.tax_rate_id) : null,
          item_id: line.item_id ? Number(line.item_id) : null,
          warehouse_id:
            isStock(line.item_id) && line.warehouse_id ? Number(line.warehouse_id) : null,
        })),
      }
      if (!invoice) {
        return apiFetch<Invoice>('/sales/invoices', {
          method: 'POST',
          body: { ...body, kind, post },
        })
      }
      const path = `/sales/invoices/${invoice.id}`
      const saved = await apiFetch<Invoice>(path, { method: 'PUT', body })
      return post ? apiFetch<Invoice>(`${path}/post`, { method: 'POST' }) : saved
    },
    onSuccess: async (saved) => {
      await refresh()
      await navigate(`/sales/invoices/${saved.id}`)
    },
  })
  const submit = (post: boolean) => form.handleSubmit((values) => save.mutate({ values, post }))
  const errors = form.formState.errors

  // An inactive customer or tax rate stays in the list only if this draft already uses it.
  const customerOptions = customers.filter((c) => c.is_active || c.id === invoice?.customer_id)
  const used = new Set(invoice?.lines.map((line) => line.tax_rate_id))
  const taxOptions = [
    { value: '', label: 'No tax' },
    ...taxRates
      .filter((rate) => rate.is_active || used.has(rate.id))
      .map((rate) => ({
        value: String(rate.id),
        label: `${rate.name} (${percentLabel(rate.rate)})`,
      })),
  ]

  return (
    <form onSubmit={submit(false)} noValidate>
      <Stack>
        <Title order={3}>{invoice ? `Edit draft ${noun}` : `New ${noun}`}</Title>
        {kind === 'credit_note' && (
          <Text c="dimmed" maw={640}>
            A credit note reduces what the customer owes, for a return, a discount or a
            correction. Enter the amounts as positive numbers. After posting, apply it to one
            or more invoices, or leave it on the customer’s account.
          </Text>
        )}
        <FormError error={save.error} />
        <Group align="flex-start">
          <NativeSelect
            label="Customer"
            miw={240}
            data={[
              { value: '', label: 'Choose a customer' },
              ...customerOptions.map((c) => ({ value: String(c.id), label: c.name })),
            ]}
            error={errors.customer_id?.message}
            {...form.register('customer_id')}
          />
          <TextInput
            label={kind === 'invoice' ? 'Invoice date' : 'Date'}
            type="date"
            error={errors.invoice_date?.message}
            {...form.register('invoice_date')}
          />
          {kind === 'invoice' && (
            <TextInput
              label="Due date"
              type="date"
              description={
                customer
                  ? `Empty: ${customer.payment_terms_days} days after the invoice date`
                  : 'Empty: the customer’s payment terms'
              }
              error={errors.due_date?.message}
              {...form.register('due_date')}
            />
          )}
          <TextInput
            label="Reference"
            description="Optional, such as an order number"
            error={errors.reference?.message}
            {...form.register('reference')}
          />
          <NativeSelect
            label="Currency"
            data={currencyOptions(organisation.base_currency, [invoice?.currency ?? null])}
            {...form.register('currency')}
          />
          {foreign !== '' && (
            <TextInput
              label="Exchange rate"
              description={`What 1 ${foreign} is worth in ${organisation.base_currency}`}
              inputMode="decimal"
              w={170}
              error={errors.exchange_rate?.message}
              {...form.register('exchange_rate')}
            />
          )}
          {branches.length > 0 && (
            <NativeSelect
              label="Branch"
              data={tagOptions(branches, branchId, 'None')}
              {...form.register('branch_id')}
            />
          )}
          {departments.length > 0 && (
            <NativeSelect
              label="Department"
              data={tagOptions(departments, departmentId, 'None')}
              {...form.register('department_id')}
            />
          )}
          {projects.length > 0 && (
            <NativeSelect
              label="Project"
              data={projectOptions(projects, String(invoice?.project_id ?? ''))}
              {...form.register('project_id')}
            />
          )}
        </Group>

        <Table.ScrollContainer minWidth={720}>
          <Table verticalSpacing="xs">
            <Table.Thead>
              <Table.Tr>
                {items.length > 0 && <Table.Th w={150}>Item</Table.Th>}
                <Table.Th>Description</Table.Th>
                {chooseWarehouse && <Table.Th w={140}>Warehouse</Table.Th>}
                <Table.Th w={80}>Quantity</Table.Th>
                <Table.Th w={110}>Unit price</Table.Th>
                <Table.Th w={160}>Income account</Table.Th>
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
                            ...(item ? lineFromItem(item, 'sales', stockAccount) : { item_id: '' }),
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
                  {chooseWarehouse && (
                    <Table.Td>
                      {isStock(watched[index]?.item_id) && (
                        <NativeSelect
                          aria-label={`Warehouse, line ${index + 1}`}
                          data={warehouseOptions(
                            warehouses,
                            watched[index]?.warehouse_id ?? '',
                            'Default',
                          )}
                          {...form.register(`lines.${index}.warehouse_id`)}
                        />
                      )}
                    </Table.Td>
                  )}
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
                      aria-label={`Income account, line ${index + 1}`}
                      data={[
                        { value: '', label: 'Choose an account' },
                        ...incomeAccounts.map((a) => ({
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
                      data={taxOptions}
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
          <Checkbox
            label="Prices include tax"
            description="The tax is taken out of each price instead of added to it."
            {...form.register('prices_include_tax')}
          />
          <Table w={280} withRowBorders={false} verticalSpacing={4} aria-label="Invoice totals">
            <Table.Tbody>
              <Table.Tr>
                <Table.Td>Subtotal</Table.Td>
                <Table.Td ta="right">{money(subtotal)}</Table.Td>
              </Table.Tr>
              <Table.Tr>
                <Table.Td>Tax</Table.Td>
                <Table.Td ta="right">{money(tax)}</Table.Td>
              </Table.Tr>
              <Table.Tr>
                <Table.Th>Total</Table.Th>
                <Table.Th ta="right">{money(subtotal + tax)}</Table.Th>
              </Table.Tr>
            </Table.Tbody>
          </Table>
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
          <Button type="submit" variant={canPost ? 'default' : 'filled'} loading={save.isPending}>
            Save draft
          </Button>
          {canPost && (
            <Button onClick={submit(true)} disabled={subtotal + tax === 0n} loading={save.isPending}>
              Post {noun}
            </Button>
          )}
          <Button
            variant="subtle"
            component={Link}
            to={invoice ? `/sales/invoices/${invoice.id}` : '/sales'}
          >
            Cancel
          </Button>
        </Group>
        <Text c="dimmed" size="sm">
          {canPost
            ? `Posting gives the ${noun} its number and records it in the ledger. After that it cannot be changed, only voided.`
            : 'Your role can save drafts. An accountant posts them.'}
        </Text>
      </Stack>
    </form>
  )
}
