import { zodResolver } from '@hookform/resolvers/zod'
import {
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
import { useMutation } from '@tanstack/react-query'
import { useState } from 'react'
import { useFieldArray, useForm, useWatch } from 'react-hook-form'
import { Link, useLocation, useNavigate } from 'react-router'
import { z } from 'zod'

import { apiFetch } from '../../api/client.ts'
import type { Expense } from '../../api/expense-types.ts'
import type { LedgerAccount } from '../../api/ledger-types.ts'
import type { Vendor } from '../../api/purchases-types.ts'
import type { TaxRate } from '../../api/sales-types.ts'
import { FormError } from '../../components/FormError.tsx'
import { todayIso } from '../../utils/dates.ts'
import {
  currencyPlaces,
  fromUnits,
  includedTax,
  isAmount,
  multiplyUnits,
  toUnits,
} from '../../utils/decimal.ts'
import { formatMoney } from '../../utils/money.ts'
import type { AccountSuggestion } from '../../api/ai-types.ts'
import { useAiStatus } from '../ai/ai-api.ts'
import { useOrganisation } from '../auth/auth-context.ts'
import { projectOptions, useProjects } from '../projects/projects-api.ts'
import {
  postableAccounts,
  tagOptions,
  useAccounts,
  useBranches,
  useDepartments,
} from '../ledger/ledger-api.ts'
import { percentLabel, useTaxRates } from '../sales/sales-api.ts'
import { useRefreshPurchases, useVendors } from './purchases-api.ts'

const lineSchema = z.object({
  description: z.string().trim().min(1, 'Say what it was').max(255),
  account_id: z.string().min(1, 'Choose an account'),
  amount: z
    .string()
    .trim()
    .refine((value) => isAmount(value) && toUnits(value) > 0n, 'Enter an amount'),
  tax_rate_id: z.string(),
})

const schema = z.object({
  expense_date: z.string().min(1, 'Choose a date'),
  paid_from_account_id: z.string().min(1, 'Choose the account it was paid from'),
  // A vendor's id, or "" for none. A name can be typed instead.
  vendor_id: z.string(),
  payee: z.string().trim().max(200),
  reference: z.string().trim().max(100),
  notes: z.string().trim().max(1000),
  branch_id: z.string(),
  department_id: z.string(),
  project_id: z.string(),
  prices_include_tax: z.boolean(),
  lines: z.array(lineSchema).min(1),
})
type FormValues = z.infer<typeof schema>

/** Records something that was paid for on the spot. It is posted as it is saved. */
export function ExpenseFormPage() {
  const accounts = useAccounts()
  const vendors = useVendors()
  const taxRates = useTaxRates()
  const error = accounts.error ?? vendors.error ?? taxRates.error
  if (error) return <FormError error={error} />
  if (!accounts.data || !vendors.data || !taxRates.data) return <Loader aria-label="Loading" />
  return <ExpenseForm accounts={accounts.data} vendors={vendors.data} taxRates={taxRates.data} />
}

interface FormProps {
  accounts: LedgerAccount[]
  vendors: Vendor[]
  taxRates: TaxRate[]
}

function ExpenseForm({ accounts, vendors, taxRates }: FormProps) {
  const organisation = useOrganisation()
  const navigate = useNavigate()
  const refresh = useRefreshPurchases()
  const places = currencyPlaces(organisation.base_currency)
  const money = (units: bigint) => formatMoney(fromUnits(units), organisation.base_currency)
  // One key for the life of this form: pressing Save twice records one expense, not two.
  const [idempotencyKey] = useState(() => crypto.randomUUID())

  const postable = postableAccounts(accounts)
  // Bank and cash first, then cards and other liabilities the money can come from.
  const paidFrom = [
    ...postable.filter((a) => a.type === 'asset'),
    ...postable.filter((a) => a.type === 'liability'),
  ]
  const lineAccounts = [
    ...postable.filter((a) => a.type === 'expense'),
    ...postable.filter((a) => a.type === 'asset'),
  ]
  const blankLine = { description: '', account_id: '', amount: '', tax_rate_id: '' }
  const branches = useBranches().data ?? []
  const departments = useDepartments().data ?? []
  const projects = useProjects().data ?? []

  const prefill = (useLocation().state as { prefill?: Partial<FormValues> } | null)?.prefill
  const ai = useAiStatus().data

  const form = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: {
      expense_date: todayIso(),
      // The bank account is 1010 in the default chart.
      paid_from_account_id: String(paidFrom.find((a) => a.code === '1010')?.id ?? ''),
      vendor_id: '',
      payee: '',
      reference: '',
      notes: '',
      branch_id: '',
      department_id: '',
      project_id: '',
      prices_include_tax: true,
      lines: [blankLine],
      // What a document that was read proposed: a start to check and change.
      ...prefill,
    },
  })
  const lines = useFieldArray({ control: form.control, name: 'lines' })
  const watched = useWatch({ control: form.control, name: 'lines' })
  const [pricesIncludeTax, vendorId, branchId, departmentId] = useWatch({
    control: form.control,
    name: ['prices_include_tax', 'vendor_id', 'branch_id', 'department_id'],
  })

  // A preview: the server works the amounts out again when the expense is saved.
  const amounts = watched.map((line) => {
    const value = multiplyUnits(toUnits(line.amount ?? ''), toUnits('1'), places)
    const rate = taxRates.find((item) => String(item.id) === (line.tax_rate_id ?? ''))
    if (!rate || rate.kind === 'reverse_charge') return { amount: value, tax: 0n }
    if (pricesIncludeTax) {
      const tax = includedTax(value, toUnits(rate.rate), places)
      return { amount: value - tax, tax }
    }
    return { amount: value, tax: multiplyUnits(value, toUnits(rate.rate), places, 100n) }
  })
  const subtotal = amounts.reduce((sum, line) => sum + line.amount, 0n)
  const tax = amounts.reduce((sum, line) => sum + line.tax, 0n)

  const save = useMutation({
    mutationFn: (values: FormValues) =>
      apiFetch<Expense>('/purchases/expenses', {
        method: 'POST',
        headers: { 'Idempotency-Key': idempotencyKey },
        body: {
          expense_date: values.expense_date,
          paid_from_account_id: Number(values.paid_from_account_id),
          vendor_id: values.vendor_id ? Number(values.vendor_id) : null,
          payee: values.vendor_id ? null : values.payee || null,
          reference: values.reference || null,
          notes: values.notes || null,
          branch_id: values.branch_id ? Number(values.branch_id) : null,
          department_id: values.department_id ? Number(values.department_id) : null,
project_id: values.project_id ? Number(values.project_id) : null,
          prices_include_tax: values.prices_include_tax,
          lines: values.lines.map((line) => ({
            description: line.description,
            account_id: Number(line.account_id),
            amount: line.amount,
            tax_rate_id: line.tax_rate_id ? Number(line.tax_rate_id) : null,
          })),
        },
      }),
    onSuccess: async (saved) => {
      await refresh()
      await navigate(`/purchases/expenses/${saved.id}`)
    },
  })
  // Asks AI for an account for each line that has a description and no account yet.
  const suggest = useMutation({
    mutationFn: async () => {
      const values = form.getValues('lines')
      const wanted = values
        .map((line, index) => ({ index, description: line.description.trim() }))
        .filter((line) => line.description && !values[line.index].account_id)
      if (wanted.length === 0) return 0
      const answer = await apiFetch<{ suggestions: AccountSuggestion[] }>('/ai/accounts/suggest', {
        method: 'POST',
        body: { side: 'purchases', descriptions: wanted.map((line) => line.description) },
      })
      let filled = 0
      for (const suggestion of answer.suggestions) {
        const line = wanted[suggestion.index]
        if (line && suggestion.account_id !== null) {
          form.setValue(`lines.${line.index}.account_id`, String(suggestion.account_id))
          filled += 1
        }
      }
      return filled
    },
  })
  const errors = form.formState.errors

  return (
    <form onSubmit={form.handleSubmit((values) => save.mutate(values))} noValidate>
      <Stack>
        <Title order={3}>New expense</Title>
        <FormError error={save.error ?? suggest.error} />
        <Group align="flex-start">
          <TextInput
            label="Date"
            type="date"
            error={errors.expense_date?.message}
            {...form.register('expense_date')}
          />
          <NativeSelect
            label="Paid from"
            miw={220}
            data={[
              { value: '', label: 'Choose an account' },
              ...paidFrom.map((a) => ({ value: String(a.id), label: `${a.code} ${a.name}` })),
            ]}
            error={errors.paid_from_account_id?.message}
            {...form.register('paid_from_account_id')}
          />
          <NativeSelect
            label="Paid to"
            miw={200}
            data={[
              { value: '', label: 'Someone not on file' },
              ...vendors
                .filter((v) => v.is_active)
                .map((v) => ({ value: String(v.id), label: v.name })),
            ]}
            {...form.register('vendor_id')}
          />
          {!vendorId && (
            <TextInput
              label="Their name"
              description="Optional"
              error={errors.payee?.message}
              {...form.register('payee')}
            />
          )}
          <TextInput
            label="Reference"
            description="Optional, such as a receipt number"
            error={errors.reference?.message}
            {...form.register('reference')}
          />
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
              data={projectOptions(projects, '')}
              {...form.register('project_id')}
            />
          )}
        </Group>

        <Table.ScrollContainer minWidth={680}>
          <Table verticalSpacing="xs">
            <Table.Thead>
              <Table.Tr>
                <Table.Th>What it was</Table.Th>
                <Table.Th w={200}>Account</Table.Th>
                <Table.Th w={160}>Tax</Table.Th>
                <Table.Th w={130}>{pricesIncludeTax ? 'Amount paid' : 'Amount before tax'}</Table.Th>
                <Table.Th w={36} />
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {lines.fields.map((field, index) => (
                <Table.Tr key={field.id} style={{ verticalAlign: 'top' }}>
                  <Table.Td>
                    <TextInput
                      aria-label={`Description, line ${index + 1}`}
                      error={errors.lines?.[index]?.description?.message}
                      {...form.register(`lines.${index}.description`)}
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
                          .filter((rate) => rate.is_active)
                          .map((rate) => ({
                            value: String(rate.id),
                            label: `${rate.name} (${percentLabel(rate.rate)})`,
                          })),
                      ]}
                      {...form.register(`lines.${index}.tax_rate_id`)}
                    />
                  </Table.Td>
                  <Table.Td>
                    <TextInput
                      aria-label={`Amount, line ${index + 1}`}
                      inputMode="decimal"
                      ta="right"
                      error={errors.lines?.[index]?.amount?.message}
                      {...form.register(`lines.${index}.amount`)}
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

        <Group justify="space-between" align="flex-start">
          <Group gap="xs">
            <Button variant="subtle" onClick={() => lines.append(blankLine)}>
              Add line
            </Button>
            {ai?.enabled && (
              <Button variant="subtle" loading={suggest.isPending} onClick={() => suggest.mutate()}>
                Suggest accounts
              </Button>
            )}
            {suggest.isSuccess && (
              <Text size="sm" c="dimmed" role="status">
                {suggest.data === 0 ? 'No suggestion to add.' : `Filled ${suggest.data}. Check them.`}
              </Text>
            )}
          </Group>
          <Checkbox
            label="Amounts include tax"
            description="As on most receipts. The tax is taken out of each amount."
            {...form.register('prices_include_tax')}
          />
          <Table w={280} withRowBorders={false} verticalSpacing={4} aria-label="Expense totals">
            <Table.Tbody>
              <Table.Tr>
                <Table.Td>Without tax</Table.Td>
                <Table.Td ta="right">{money(subtotal)}</Table.Td>
              </Table.Tr>
              <Table.Tr>
                <Table.Td>Tax</Table.Td>
                <Table.Td ta="right">{money(tax)}</Table.Td>
              </Table.Tr>
              <Table.Tr>
                <Table.Th>Paid</Table.Th>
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
          <Button type="submit" disabled={subtotal + tax === 0n} loading={save.isPending}>
            Record expense
          </Button>
          <Button variant="subtle" component={Link} to="/purchases/expenses">
            Cancel
          </Button>
        </Group>
        <Text c="dimmed" size="sm">
          An expense is posted to the books as it is recorded. To undo one, void it.
        </Text>
      </Stack>
    </form>
  )
}
