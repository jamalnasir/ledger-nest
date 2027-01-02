import { zodResolver } from '@hookform/resolvers/zod'
import {
  Anchor,
  Badge,
  Button,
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
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useForm, useWatch } from 'react-hook-form'
import { Link } from 'react-router'
import { z } from 'zod'

import { apiFetch } from '../../api/client.ts'
import type {
  AssetRegister,
  DepreciationRun,
  FixedAsset,
  RunPreview,
} from '../../api/asset-types.ts'
import type { LedgerAccount } from '../../api/ledger-types.ts'
import { can } from '../../api/types.ts'
import { DeleteButton } from '../../components/DeleteButton.tsx'
import { FormError } from '../../components/FormError.tsx'
import { VoidDialog } from '../../components/VoidDialog.tsx'
import { formatDate, todayIso } from '../../utils/dates.ts'
import { fromUnits, isAmount, toUnits } from '../../utils/decimal.ts'
import { formatMoney } from '../../utils/money.ts'
import { documentLabel } from '../../utils/numbering.ts'
import { useOrganisation } from '../auth/auth-context.ts'
import { postableAccounts, useAccounts, useLedgerKey } from '../ledger/ledger-api.ts'

const amount = (message: string) =>
  z
    .string()
    .trim()
    .refine((value) => isAmount(value), message)
const optionalAmount = z
  .string()
  .trim()
  .refine((value) => value === '' || isAmount(value), 'Use an amount like 1250.00')

const schema = z
  .object({
    code: z.string().trim().min(1, 'Enter a code').max(50),
    name: z.string().trim().min(1, 'Enter a name').max(200),
    acquired_on: z.string().min(1, 'Choose a date'),
    cost: amount('Enter what it cost').refine((value) => toUnits(value) > 0n, 'Enter what it cost'),
    salvage_value: optionalAmount,
    method: z.enum(['straight_line', 'declining_balance']),
    useful_life_months: z.string().trim(),
    annual_rate: z.string().trim(),
    asset_account_id: z.string().min(1, 'Choose an account'),
    accumulated_account_id: z.string().min(1, 'Choose an account'),
    expense_account_id: z.string().min(1, 'Choose an account'),
    opening_accumulated_depreciation: optionalAmount,
    depreciated_through: z.string(),
  })
  .refine(
    (values) => values.method !== 'straight_line' || /^[1-9]\d{0,3}$/.test(values.useful_life_months),
    { path: ['useful_life_months'], message: 'Enter the months, such as 60' },
  )
  .refine(
    (values) =>
      values.method !== 'declining_balance' ||
      (isAmount(values.annual_rate) && Number(values.annual_rate) > 0 && Number(values.annual_rate) <= 100),
    { path: ['annual_rate'], message: 'Enter a percentage, such as 25' },
  )
type FormValues = z.infer<typeof schema>

/** The last day of a month given as "2027-03". */
function monthEnd(month: string): string {
  const [year, number] = month.split('-').map(Number)
  const day = new Date(Date.UTC(year, number, 0)).getUTCDate()
  return `${month}-${String(day).padStart(2, '0')}`
}

/** The fixed asset register, with depreciation runs and disposals. */
export function AssetsPage() {
  const organisation = useOrganisation()
  const queryClient = useQueryClient()
  const key = useLedgerKey()
  const accounts = useAccounts()
  const canEdit = can(organisation, 'ledger', 'draft')
  const canPost = can(organisation, 'ledger', 'post')
  const money = (value: string) => formatMoney(value, organisation.base_currency)
  // `null`: closed. `'new'`: adding. Otherwise the asset being edited.
  const [editing, setEditing] = useState<FixedAsset | 'new' | null>(null)
  const [disposing, setDisposing] = useState<FixedAsset | null>(null)
  const [undoing, setUndoing] = useState<FixedAsset | null>(null)
  const [voiding, setVoiding] = useState<DepreciationRun | null>(null)
  const [month, setMonth] = useState(() => todayIso().slice(0, 7))

  const register = useQuery({
    queryKey: key('assets'),
    queryFn: () => apiFetch<AssetRegister>('/assets'),
  })
  const runs = useQuery({
    queryKey: key('depreciation-runs'),
    queryFn: () => apiFetch<DepreciationRun[]>('/assets/depreciation'),
  })
  const preview = useQuery({
    queryKey: key('depreciation-preview', month),
    queryFn: () => apiFetch<RunPreview>(`/assets/depreciation/preview?period_end=${monthEnd(month)}`),
    enabled: /^\d{4}-\d{2}$/.test(month),
  })
  const refresh = () => queryClient.invalidateQueries({ queryKey: key() })
  const done = async () => {
    setEditing(null)
    setDisposing(null)
    setUndoing(null)
    setVoiding(null)
    await refresh()
  }
  const postRun = useMutation({
    mutationFn: () =>
      apiFetch('/assets/depreciation', { method: 'POST', body: { period_end: monthEnd(month) } }),
    onSuccess: done,
  })
  const voidRun = useMutation({
    mutationFn: (entryDate: string) =>
      apiFetch(`/assets/depreciation/${voiding?.id}/void`, {
        method: 'POST',
        body: { entry_date: entryDate },
      }),
    onSuccess: done,
  })
  const undoDisposal = useMutation({
    mutationFn: (entryDate: string) =>
      apiFetch(`/assets/${undoing?.id}/undo-disposal`, {
        method: 'POST',
        body: { entry_date: entryDate },
      }),
    onSuccess: done,
  })
  const postable = postableAccounts(accounts.data ?? [])
  const data = register.data

  return (
    <Stack gap="xl">
      <Stack>
        <Group justify="space-between" align="flex-start">
          <Text c="dimmed" maw={640}>
            Equipment, vehicles and other things kept for years. Record buying one with a
            bill, an expense or a journal entry to its asset account; add it here to spread
            its cost over its life.
          </Text>
          {canEdit && <Button onClick={() => setEditing('new')}>New asset</Button>}
        </Group>
        <FormError error={register.error ?? accounts.error} />
        {register.isPending && <Loader aria-label="Loading assets" />}
        {data?.assets.length === 0 && <Text c="dimmed">No assets on the register yet.</Text>}
        {data && data.assets.length > 0 && (
          <Table.ScrollContainer minWidth={820}>
            <Table verticalSpacing="sm">
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>Code</Table.Th>
                  <Table.Th>Name</Table.Th>
                  <Table.Th>Acquired</Table.Th>
                  <Table.Th ta="right">Cost</Table.Th>
                  <Table.Th ta="right">Depreciation</Table.Th>
                  <Table.Th ta="right">Book value</Table.Th>
                  <Table.Th w={170} />
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {data.assets.map((asset) => (
                  <Table.Tr key={asset.id}>
                    <Table.Td>{asset.code}</Table.Td>
                    <Table.Td>
                      <Group gap="xs">
                        {asset.name}
                        {asset.status === 'disposed' && (
                          <Badge color="gray" variant="light">
                            disposed
                          </Badge>
                        )}
                      </Group>
                    </Table.Td>
                    <Table.Td>{formatDate(asset.acquired_on)}</Table.Td>
                    <Table.Td ta="right">{money(asset.cost)}</Table.Td>
                    <Table.Td ta="right">{money(asset.accumulated_depreciation)}</Table.Td>
                    <Table.Td ta="right">
                      {asset.status === 'disposed' ? '' : money(asset.book_value)}
                    </Table.Td>
                    <Table.Td ta="right">
                      <Group gap={4} justify="flex-end" wrap="nowrap">
                        {canEdit && (
                          <Button
                            variant="subtle"
                            size="compact-sm"
                            aria-label={`Edit ${asset.name}`}
                            onClick={() => setEditing(asset)}
                          >
                            Edit
                          </Button>
                        )}
                        {canPost && asset.status === 'active' && (
                          <Button
                            variant="subtle"
                            size="compact-sm"
                            aria-label={`Dispose of ${asset.name}`}
                            onClick={() => setDisposing(asset)}
                          >
                            Dispose
                          </Button>
                        )}
                        {canPost && asset.status === 'disposed' && (
                          <Button
                            variant="subtle"
                            size="compact-sm"
                            aria-label={`Undo the disposal of ${asset.name}`}
                            onClick={() => {
                              undoDisposal.reset()
                              setUndoing(asset)
                            }}
                          >
                            Undo disposal
                          </Button>
                        )}
                      </Group>
                    </Table.Td>
                  </Table.Tr>
                ))}
              </Table.Tbody>
              <Table.Tfoot>
                <Table.Tr>
                  <Table.Th colSpan={3}>Assets in use</Table.Th>
                  <Table.Th ta="right">{money(data.total_cost)}</Table.Th>
                  <Table.Th ta="right">{money(data.total_accumulated)}</Table.Th>
                  <Table.Th ta="right">{money(data.total_book_value)}</Table.Th>
                  <Table.Th />
                </Table.Tr>
              </Table.Tfoot>
            </Table>
          </Table.ScrollContainer>
        )}
      </Stack>

      <Stack>
        <div>
          <Title order={3}>Depreciation</Title>
          <Text c="dimmed" maw={640}>
            A run writes off every asset up to the end of a month, in one journal entry.
            Months that were missed are caught up in the same run.
          </Text>
        </div>
        <FormError error={preview.error ?? postRun.error ?? runs.error} />
        <Group align="flex-end">
          <TextInput
            label="Up to the end of"
            type="month"
            value={month}
            onChange={(event) => setMonth(event.currentTarget.value)}
          />
          {canPost && (
            <Button
              disabled={!preview.data || preview.data.lines.length === 0}
              loading={postRun.isPending}
              onClick={() => postRun.mutate()}
            >
              Post depreciation
            </Button>
          )}
        </Group>
        {preview.data && preview.data.lines.length === 0 && (
          <Text c="dimmed">Nothing is left to depreciate up to that month.</Text>
        )}
        {preview.data && preview.data.lines.length > 0 && (
          <Table verticalSpacing="xs" maw={560} aria-label="Depreciation to post">
            <Table.Tbody>
              {preview.data.lines.map((line) => (
                <Table.Tr key={line.asset_id}>
                  <Table.Td>
                    {line.code} {line.name}
                  </Table.Td>
                  <Table.Td ta="right">{money(line.amount)}</Table.Td>
                </Table.Tr>
              ))}
              <Table.Tr>
                <Table.Th>To post</Table.Th>
                <Table.Th ta="right">{money(preview.data.total)}</Table.Th>
              </Table.Tr>
            </Table.Tbody>
          </Table>
        )}
        {runs.data && runs.data.length > 0 && (
          <Table verticalSpacing="sm" maw={720} aria-label="Depreciation runs">
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Run</Table.Th>
                <Table.Th>Up to</Table.Th>
                <Table.Th ta="right">Amount</Table.Th>
                <Table.Th w={90} />
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {runs.data.map((run) => (
                <Table.Tr key={run.id}>
                  <Table.Td>
                    {run.journal_entry_id === null ? (
                      documentLabel('depreciation', run.number)
                    ) : (
                      <Anchor component={Link} to={`/ledger/entries/${run.journal_entry_id}`}>
                        {documentLabel('depreciation', run.number)}
                      </Anchor>
                    )}
                  </Table.Td>
                  <Table.Td>{formatDate(run.period_end)}</Table.Td>
                  <Table.Td ta="right">{money(run.total)}</Table.Td>
                  <Table.Td ta="right">
                    {run.status === 'void' ? (
                      <Badge color="red" variant="light">
                        void
                      </Badge>
                    ) : (
                      canPost && (
                        <Button
                          variant="subtle"
                          color="red"
                          size="compact-sm"
                          aria-label={`Void ${documentLabel('depreciation', run.number)}`}
                          onClick={() => {
                            voidRun.reset()
                            setVoiding(run)
                          }}
                        >
                          Void
                        </Button>
                      )
                    )}
                  </Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        )}
      </Stack>

      <Modal
        opened={editing !== null}
        onClose={() => setEditing(null)}
        title={editing === 'new' ? 'New asset' : 'Edit asset'}
        size="lg"
      >
        {/* The form starts from the usual accounts, so it waits for the chart. */}
        {editing !== null && !accounts.data && <Loader aria-label="Loading accounts" />}
        {editing !== null && accounts.data && (
          <AssetForm asset={editing === 'new' ? null : editing} accounts={postable} onDone={done} />
        )}
      </Modal>
      <Modal
        opened={disposing !== null}
        onClose={() => setDisposing(null)}
        title={disposing ? `Dispose of ${disposing.name}` : ''}
      >
        {disposing !== null && (
          <DisposeForm
            asset={disposing}
            accounts={postable}
            currency={organisation.base_currency}
            onDone={done}
          />
        )}
      </Modal>
      <VoidDialog
        opened={voiding !== null}
        onClose={() => setVoiding(null)}
        title={voiding ? `Void ${documentLabel('depreciation', voiding.number)}` : ''}
        pending={voidRun.isPending}
        error={voidRun.error}
        onConfirm={(entryDate) => voidRun.mutate(entryDate)}
      >
        Voiding reverses the journal entry and puts the depreciation back on the assets.
        Only the newest run can be voided.
      </VoidDialog>
      <VoidDialog
        opened={undoing !== null}
        onClose={() => setUndoing(null)}
        title={undoing ? `Undo the disposal of ${undoing.name}` : ''}
        pending={undoDisposal.isPending}
        error={undoDisposal.error}
        onConfirm={(entryDate) => undoDisposal.mutate(entryDate)}
      >
        The disposal entry is reversed and the asset is back on the register.
      </VoidDialog>
    </Stack>
  )
}

function accountOptions(accounts: LedgerAccount[], types: LedgerAccount['type'][]) {
  return [
    { value: '', label: 'Choose an account' },
    ...accounts
      .filter((account) => types.includes(account.type))
      .map((account) => ({ value: String(account.id), label: `${account.code} ${account.name}` })),
  ]
}

interface AssetFormProps {
  asset: FixedAsset | null
  accounts: LedgerAccount[]
  onDone: () => Promise<void>
}

function AssetForm({ asset, accounts, onDone }: AssetFormProps) {
  const shown = (value: string | null | undefined) => (value ? fromUnits(toUnits(value)) : '')
  const byCode = (code: string) => String(accounts.find((a) => a.code === code)?.id ?? '')
  const form = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: {
      code: asset?.code ?? '',
      name: asset?.name ?? '',
      acquired_on: asset?.acquired_on ?? todayIso(),
      cost: shown(asset?.cost),
      salvage_value: asset && Number(asset.salvage_value) ? shown(asset.salvage_value) : '',
      method: asset?.method ?? 'straight_line',
      useful_life_months: asset?.useful_life_months ? String(asset.useful_life_months) : '60',
      annual_rate: asset?.annual_rate ? String(Number(asset.annual_rate)) : '',
      // Equipment, accumulated depreciation and depreciation in the default chart.
      asset_account_id: String(asset?.asset_account_id ?? byCode('1500')),
      accumulated_account_id: String(asset?.accumulated_account_id ?? byCode('1510')),
      expense_account_id: String(asset?.expense_account_id ?? byCode('6700')),
      opening_accumulated_depreciation: '',
      depreciated_through: '',
    },
  })
  const method = useWatch({ control: form.control, name: 'method' })
  const locked = asset?.is_locked ?? false
  const save = useMutation({
    mutationFn: (values: FormValues) => {
      const straight = values.method === 'straight_line'
      const body = {
        code: values.code,
        name: values.name,
        acquired_on: values.acquired_on,
        cost: values.cost,
        salvage_value: values.salvage_value || '0',
        method: values.method,
        useful_life_months: straight ? Number(values.useful_life_months) : null,
        annual_rate: straight ? null : values.annual_rate,
        asset_account_id: Number(values.asset_account_id),
        accumulated_account_id: Number(values.accumulated_account_id),
        expense_account_id: Number(values.expense_account_id),
        opening_accumulated_depreciation: values.opening_accumulated_depreciation || '0',
        depreciated_through: values.depreciated_through || null,
      }
      return asset
        ? apiFetch(`/assets/${asset.id}`, { method: 'PUT', body })
        : apiFetch('/assets', { method: 'POST', body })
    },
    onSuccess: onDone,
  })
  const remove = useMutation({
    mutationFn: () => apiFetch(`/assets/${asset?.id}`, { method: 'DELETE' }),
    onSuccess: onDone,
  })
  const errors = form.formState.errors

  return (
    <form onSubmit={form.handleSubmit((values) => save.mutate(values))} noValidate>
      <Stack>
        <FormError error={save.error ?? remove.error} />
        {locked && (
          <Text c="dimmed" size="sm">
            Depreciation has been posted for this asset, so only its name can change.
          </Text>
        )}
        <SimpleGrid cols={{ base: 1, sm: 2 }}>
          <TextInput
            label="Code"
            disabled={locked}
            error={errors.code?.message}
            {...form.register('code')}
          />
          <TextInput label="Name" error={errors.name?.message} {...form.register('name')} />
          <TextInput
            label="Acquired on"
            type="date"
            disabled={locked}
            error={errors.acquired_on?.message}
            {...form.register('acquired_on')}
          />
          <TextInput
            label="Cost"
            inputMode="decimal"
            disabled={locked}
            error={errors.cost?.message}
            {...form.register('cost')}
          />
          <NativeSelect
            label="Depreciation method"
            description="Straight line: the same every month. Declining balance: a percentage of what is left, so more at first."
            disabled={locked}
            data={[
              { value: 'straight_line', label: 'Straight line' },
              { value: 'declining_balance', label: 'Declining balance' },
            ]}
            {...form.register('method')}
          />
          {method === 'straight_line' ? (
            <TextInput
              label="Useful life in months"
              inputMode="numeric"
              disabled={locked}
              error={errors.useful_life_months?.message}
              {...form.register('useful_life_months')}
            />
          ) : (
            <TextInput
              label="Percentage a year"
              inputMode="decimal"
              disabled={locked}
              error={errors.annual_rate?.message}
              {...form.register('annual_rate')}
            />
          )}
          <TextInput
            label="Salvage value"
            description="Optional. What it should fetch at the end; this part is not written off."
            inputMode="decimal"
            disabled={locked}
            error={errors.salvage_value?.message}
            {...form.register('salvage_value')}
          />
          <NativeSelect
            label="Asset account"
            description="Where its cost is."
            disabled={locked}
            data={accountOptions(accounts, ['asset'])}
            error={errors.asset_account_id?.message}
            {...form.register('asset_account_id')}
          />
          <NativeSelect
            label="Accumulated depreciation account"
            description="Where what is written off gathers, against the cost."
            disabled={locked}
            data={accountOptions(accounts, ['asset'])}
            error={errors.accumulated_account_id?.message}
            {...form.register('accumulated_account_id')}
          />
          <NativeSelect
            label="Depreciation expense account"
            disabled={locked}
            data={accountOptions(accounts, ['expense'])}
            error={errors.expense_account_id?.message}
            {...form.register('expense_account_id')}
          />
          {!asset && (
            <>
              <TextInput
                label="Already written off"
                description="Optional. For an asset brought in from another system."
                inputMode="decimal"
                error={errors.opening_accumulated_depreciation?.message}
                {...form.register('opening_accumulated_depreciation')}
              />
              <TextInput
                label="Written off up to"
                description="The month end that was worked out to."
                type="date"
                {...form.register('depreciated_through')}
              />
            </>
          )}
        </SimpleGrid>
        <Group justify="space-between">
          {asset && !locked ? (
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

interface DisposeProps {
  asset: FixedAsset
  accounts: LedgerAccount[]
  currency: string
  onDone: () => Promise<void>
}

function DisposeForm({ asset, accounts, currency, onDone }: DisposeProps) {
  const [disposedOn, setDisposedOn] = useState(todayIso)
  const [proceeds, setProceeds] = useState('')
  const [moneyId, setMoneyId] = useState('')
  const [resultId, setResultId] = useState('')
  const valid = proceeds.trim() === '' || isAmount(proceeds)
  const sold = valid ? toUnits(proceeds) : 0n
  const result = sold - toUnits(asset.book_value)
  const money = (units: bigint) => formatMoney(fromUnits(units), currency)
  const dispose = useMutation({
    mutationFn: () =>
      apiFetch(`/assets/${asset.id}/dispose`, {
        method: 'POST',
        body: {
          disposed_on: disposedOn,
          proceeds: fromUnits(sold),
          proceeds_account_id: sold > 0n && moneyId ? Number(moneyId) : null,
          gain_loss_account_id: result !== 0n && resultId ? Number(resultId) : null,
        },
      }),
    onSuccess: onDone,
  })
  const ready = valid && disposedOn && (sold === 0n || moneyId) && (result === 0n || resultId)

  return (
    <Stack>
      <FormError error={dispose.error} />
      <Text>
        Its book value is {money(toUnits(asset.book_value))}. Run depreciation up to the
        month before first, if you have not.
      </Text>
      <TextInput
        label="Disposed on"
        type="date"
        value={disposedOn}
        onChange={(event) => setDisposedOn(event.currentTarget.value)}
      />
      <TextInput
        label="Sold for"
        description="Leave empty for something scrapped or lost."
        inputMode="decimal"
        value={proceeds}
        onChange={(event) => setProceeds(event.currentTarget.value)}
        error={valid ? undefined : 'Use an amount like 1250.00'}
      />
      {sold > 0n && (
        <NativeSelect
          label="Money went to"
          data={accountOptions(
            accounts.filter(
              (a) => a.id !== asset.asset_account_id && a.id !== asset.accumulated_account_id,
            ),
            ['asset'],
          )}
          value={moneyId}
          onChange={(event) => setMoneyId(event.currentTarget.value)}
        />
      )}
      {result !== 0n && (
        <NativeSelect
          label={
            result > 0n ? `Gain of ${money(result)} goes to` : `Loss of ${money(-result)} goes to`
          }
          data={accountOptions(accounts, ['income', 'expense'])}
          value={resultId}
          onChange={(event) => setResultId(event.currentTarget.value)}
        />
      )}
      <Group justify="flex-end">
        <Button disabled={!ready} loading={dispose.isPending} onClick={() => dispose.mutate()}>
          Dispose
        </Button>
      </Group>
    </Stack>
  )
}
