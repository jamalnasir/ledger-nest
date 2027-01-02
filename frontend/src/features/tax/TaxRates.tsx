import { zodResolver } from '@hookform/resolvers/zod'
import {
  Alert,
  Badge,
  Button,
  Card,
  Checkbox,
  Group,
  Modal,
  MultiSelect,
  NativeSelect,
  Stack,
  Table,
  Text,
  TextInput,
  Title,
} from '@mantine/core'
import { useMutation, useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Controller, useForm, useWatch } from 'react-hook-form'
import { z } from 'zod'

import { apiFetch } from '../../api/client.ts'
import type { LedgerAccount } from '../../api/ledger-types.ts'
import type { TaxKind, TaxRate } from '../../api/sales-types.ts'
import type { TaxPreset } from '../../api/tax-types.ts'
import { DeleteButton } from '../../components/DeleteButton.tsx'
import { FormError } from '../../components/FormError.tsx'
import { isAmount } from '../../utils/decimal.ts'
import { useAuth } from '../auth/auth-context.ts'
import { percentLabel } from '../sales/sales-api.ts'

const TAX_KINDS: { value: TaxKind; label: string; hint: string }[] = [
  { value: 'standard', label: 'Standard', hint: 'Tax is charged at the rate. Use it for reduced rates too.' },
  { value: 'zero', label: 'Zero-rated', hint: 'Taxable at 0%: reported, and tax on costs can still be claimed.' },
  { value: 'exempt', label: 'Exempt', hint: 'No tax is charged, and it is reported apart from zero-rated.' },
  { value: 'out_of_scope', label: 'Out of scope', hint: 'Outside the tax altogether.' },
  {
    value: 'reverse_charge',
    label: 'Reverse charge',
    hint: 'The buyer accounts for the tax. On a bill you owe it and claim it; on an invoice you charge none.',
  },
]
const kindLabel = (kind: TaxKind) => TAX_KINDS.find((item) => item.value === kind)?.label ?? kind
const percent = (value: string) =>
  z
    .string()
    .trim()
    .refine((text) => isAmount(text) && Number(text) <= 100, value)

const schema = z.object({
  name: z.string().trim().min(1, 'Enter a name').max(100),
  kind: z.enum(['standard', 'zero', 'exempt', 'out_of_scope', 'reverse_charge']),
  rate: z.string().trim(),
  account_id: z.string().min(1, 'Choose an account'),
  purchase_account_id: z.string(),
  recoverable_percent: percent('Enter a percentage up to 100'),
  component_ids: z.array(z.string()),
  is_active: z.boolean(),
})
type FormValues = z.infer<typeof schema>

const trimmed = (value: string) => value.replace(/\.?0+$/, '') || '0'

interface Props {
  rates: TaxRate[]
  /** Accounts entries can be posted to. */
  accounts: LedgerAccount[]
  canEdit: boolean
  onChanged: () => Promise<void>
}

/** The company's tax rates, with a way to start from a country's usual ones. */
export function TaxRates({ rates, accounts, canEdit, onChanged }: Props) {
  // `null`: closed. `'new'`: adding. Otherwise the tax rate being edited.
  const [editing, setEditing] = useState<TaxRate | 'new' | null>(null)
  const [choosingCountry, setChoosingCountry] = useState(false)
  const accountName = (id: number | null) => {
    const account = accounts.find((a) => a.id === id)
    return account ? `${account.code} ${account.name}` : ''
  }

  return (
    <Card withBorder>
      <Stack gap="xs">
        <Group justify="space-between">
          <Title order={4}>Tax rates</Title>
          {canEdit && (
            <Group gap="xs">
              <Button variant="default" onClick={() => setChoosingCountry(true)}>
                Start from a country
              </Button>
              <Button onClick={() => setEditing('new')}>New tax rate</Button>
            </Group>
          )}
        </Group>
        <Text c="dimmed" maw={720}>
          The taxes on invoice and bill lines: VAT, GST, sales tax or any other. A rate that
          has been used keeps its percentage; when a tax changes, add a new rate and make the
          old one inactive.
        </Text>
        {rates.length === 0 && (
          <Text c="dimmed">No tax rates yet. Add your own, or start from a country’s usual ones.</Text>
        )}
        {rates.length > 0 && (
          <Table.ScrollContainer minWidth={640}>
            <Table verticalSpacing="xs">
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>Name</Table.Th>
                  <Table.Th>Kind</Table.Th>
                  <Table.Th ta="right">Rate</Table.Th>
                  <Table.Th ta="right">Claimed on purchases</Table.Th>
                  <Table.Th>Account</Table.Th>
                  <Table.Th w={80} />
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {rates.map((rate) => (
                  <Table.Tr key={rate.id}>
                    <Table.Td>
                      <Group gap="xs">
                        {rate.name}
                        {rate.component_ids.length > 0 && <Badge variant="light">group</Badge>}
                        {!rate.is_active && (
                          <Badge color="gray" variant="light">
                            inactive
                          </Badge>
                        )}
                      </Group>
                    </Table.Td>
                    <Table.Td>{kindLabel(rate.kind)}</Table.Td>
                    <Table.Td ta="right">{percentLabel(rate.rate)}</Table.Td>
                    <Table.Td ta="right">
                      {rate.component_ids.length > 0 ? '' : percentLabel(rate.recoverable_percent)}
                    </Table.Td>
                    <Table.Td>
                      {rate.component_ids.length > 0
                        ? rate.component_ids
                            .map((id) => rates.find((other) => other.id === id)?.name)
                            .join(' + ')
                        : accountName(rate.account_id)}
                    </Table.Td>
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
          </Table.ScrollContainer>
        )}
      </Stack>

      <Modal
        opened={editing !== null}
        onClose={() => setEditing(null)}
        title={editing === 'new' ? 'New tax rate' : 'Edit tax rate'}
        size="lg"
      >
        {editing !== null && (
          <TaxRateForm
            rate={editing === 'new' ? null : editing}
            rates={rates}
            accounts={accounts}
            onDone={() => {
              setEditing(null)
              return onChanged()
            }}
          />
        )}
      </Modal>
      <Modal
        opened={choosingCountry}
        onClose={() => setChoosingCountry(false)}
        title="Start from a country"
        size="lg"
      >
        {choosingCountry && (
          <CountryPresets
            onDone={() => {
              setChoosingCountry(false)
              return onChanged()
            }}
          />
        )}
      </Modal>
    </Card>
  )
}

interface TaxRateFormProps {
  rate: TaxRate | null
  rates: TaxRate[]
  accounts: LedgerAccount[]
  onDone: () => Promise<void>
}

function TaxRateForm({ rate, rates, accounts, onDone }: TaxRateFormProps) {
  const liabilities = accounts.filter((a) => a.type === 'liability')
  // Sales tax payable is 2100 in the default chart.
  const defaultAccount = liabilities.find((a) => a.code === '2100') ?? liabilities[0]
  const form = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: {
      name: rate?.name ?? '',
      kind: rate?.kind ?? 'standard',
      rate: rate ? trimmed(rate.rate) : '',
      account_id: String(rate?.account_id ?? defaultAccount?.id ?? ''),
      purchase_account_id: rate?.purchase_account_id ? String(rate.purchase_account_id) : '',
      recoverable_percent: rate ? trimmed(rate.recoverable_percent) : '100',
      component_ids: rate?.component_ids.map(String) ?? [],
      is_active: rate?.is_active ?? true,
    },
  })
  const [kind, componentIds] = useWatch({ control: form.control, name: ['kind', 'component_ids'] })
  const isGroup = componentIds.length > 0
  const hasRate = kind === 'standard' || kind === 'reverse_charge'
  // A rate that is used keeps what it means.
  const fixed = rate?.in_use ?? false

  const save = useMutation({
    mutationFn: (values: FormValues) => {
      const body = {
        name: values.name,
        kind: values.kind,
        rate: hasRate && !isGroup ? values.rate || '0' : '0',
        account_id: Number(values.account_id),
        purchase_account_id: values.purchase_account_id ? Number(values.purchase_account_id) : null,
        recoverable_percent: values.recoverable_percent,
        component_ids: values.component_ids.map(Number),
        is_active: values.is_active,
      }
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
  const componentOptions = rates
    .filter((other) => other.id !== rate?.id && other.kind === 'standard')
    .filter((other) => other.component_ids.length === 0)
    .filter((other) => other.is_active || componentIds.includes(String(other.id)))
    .map((other) => ({ value: String(other.id), label: `${other.name} (${percentLabel(other.rate)})` }))

  return (
    <form
      onSubmit={form.handleSubmit((values) => {
        if (hasRate && !isGroup && !(isAmount(values.rate) && Number(values.rate) <= 100)) {
          form.setError('rate', { message: 'Enter a percentage up to 100' })
          return
        }
        save.mutate(values)
      })}
      noValidate
    >
      <Stack>
        <FormError error={save.error ?? remove.error} />
        {fixed && (
          <Alert color="gray" variant="light">
            This rate is used on documents, so its kind, percentage and claimed share stay as
            they are. For a changed tax, add a new rate and make this one inactive.
          </Alert>
        )}
        <TextInput label="Name" placeholder="VAT 20%" error={errors.name?.message} {...form.register('name')} />
        <NativeSelect
          label="Kind"
          description={TAX_KINDS.find((item) => item.value === kind)?.hint}
          disabled={fixed}
          data={TAX_KINDS.map(({ value, label }) => ({ value, label }))}
          {...form.register('kind')}
        />
        {kind === 'standard' && componentOptions.length > 0 && (
          <Controller
            control={form.control}
            name="component_ids"
            render={({ field }) => (
              <MultiSelect
                label="Made of these taxes"
                description="For taxes charged together, such as a federal and a state tax. Leave empty for a single tax."
                data={componentOptions}
                disabled={fixed}
                value={field.value}
                onChange={field.onChange}
              />
            )}
          />
        )}
        {hasRate && !isGroup && (
          <TextInput
            label="Rate (%)"
            inputMode="decimal"
            disabled={fixed}
            error={errors.rate?.message}
            {...form.register('rate')}
          />
        )}
        {!isGroup && (
          <>
            <NativeSelect
              label="Tax collected goes to"
              data={[
                { value: '', label: 'Choose a liability account' },
                ...liabilities.map((a) => ({ value: String(a.id), label: `${a.code} ${a.name}` })),
              ]}
              error={errors.account_id?.message}
              {...form.register('account_id')}
            />
            {hasRate && (
              <>
                <NativeSelect
                  label="Tax paid on purchases goes to"
                  description="Leave as the same account to keep one balance: what you owe less what you claim."
                  data={[
                    { value: '', label: 'The same account' },
                    ...accounts
                      .filter((a) => a.type === 'asset' || a.type === 'liability')
                      .map((a) => ({ value: String(a.id), label: `${a.code} ${a.name}` })),
                  ]}
                  {...form.register('purchase_account_id')}
                />
                <TextInput
                  label="Share claimed back on purchases (%)"
                  description="100 for VAT or GST you reclaim in full. 0 for a sales tax that is simply a cost: it is then added to the expense."
                  inputMode="decimal"
                  disabled={fixed}
                  error={errors.recoverable_percent?.message}
                  {...form.register('recoverable_percent')}
                />
              </>
            )}
          </>
        )}
        {rate && (
          <Checkbox
            label="Active"
            description="An inactive rate is not offered on new lines."
            {...form.register('is_active')}
          />
        )}
        <Group justify="space-between">
          {rate && !fixed ? (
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

function CountryPresets({ onDone }: { onDone: () => Promise<void> }) {
  const { company, reloadOrganisations } = useAuth()
  const presets = useQuery({
    queryKey: ['tax-presets'],
    queryFn: () => apiFetch<TaxPreset[]>('/tax/presets'),
    staleTime: Infinity,
  })
  const [country, setCountry] = useState(company?.country ?? '')
  const chosen = presets.data?.find((preset) => preset.country === country)
  const apply = useMutation({
    mutationFn: () => apiFetch(`/tax/presets/${country}/apply`, { method: 'POST' }),
    onSuccess: async () => {
      // The company takes over what the tax and its number are called there.
      await reloadOrganisations()
      await onDone()
    },
  })

  return (
    <Stack>
      <FormError error={presets.error ?? apply.error} />
      <Text c="dimmed">
        Adds a country’s usual rates to this company. Rates you already have are kept, and
        everything can be changed afterwards.
      </Text>
      <NativeSelect
        label="Country"
        value={country}
        onChange={(event) => setCountry(event.currentTarget.value)}
        data={[
          { value: '', label: 'Choose a country' },
          ...(presets.data ?? []).map((preset) => ({
            value: preset.country,
            label: preset.country_name,
          })),
        ]}
      />
      {chosen && (
        <>
          <Text size="sm">
            The tax is called <b>{chosen.tax_name}</b> and its registration number{' '}
            <b>{chosen.number_label}</b>.
          </Text>
          <Table verticalSpacing={4}>
            <Table.Tbody>
              {chosen.rates.map((rate) => (
                <Table.Tr key={rate.name}>
                  <Table.Td>{rate.name}</Table.Td>
                  <Table.Td>{rate.components.length > 0 ? rate.components.join(' + ') : kindLabel(rate.kind)}</Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
          {chosen.note && <Text size="sm">{chosen.note}</Text>}
          <Alert color="yellow" variant="light">
            These are a starting point, not tax advice. Rates change and many countries have
            more than are listed here: check them against your tax office before you invoice.
          </Alert>
        </>
      )}
      <Group justify="flex-end">
        <Button disabled={!chosen} loading={apply.isPending} onClick={() => apply.mutate()}>
          Add these rates
        </Button>
      </Group>
    </Stack>
  )
}
