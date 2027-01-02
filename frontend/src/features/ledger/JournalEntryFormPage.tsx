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
  TextInput,
  Title,
} from '@mantine/core'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useFieldArray, useForm, useWatch } from 'react-hook-form'
import { Link, useNavigate, useParams } from 'react-router'
import { z } from 'zod'

import { apiFetch } from '../../api/client.ts'
import type { JournalEntry, LedgerAccount } from '../../api/ledger-types.ts'
import { can } from '../../api/types.ts'
import { FormError } from '../../components/FormError.tsx'
import { CURRENCIES } from '../../utils/currencies.ts'
import { todayIso } from '../../utils/dates.ts'
import { fromUnits, isAmount, toUnits } from '../../utils/decimal.ts'
import { formatMoney } from '../../utils/money.ts'
import { useOrganisation } from '../auth/auth-context.ts'
import {
  postableAccounts,
  tagOptions,
  useAccounts,
  useBranches,
  useDepartments,
  useLedgerKey,
} from './ledger-api.ts'

const amount = z
  .string()
  .trim()
  .refine((value) => value === '' || isAmount(value), 'Use an amount like 1250.00')

const lineSchema = z
  .object({
    account_id: z.string().min(1, 'Choose an account'),
    description: z.string().trim().max(255),
    debit: amount,
    credit: amount,
    branch_id: z.string(),
    department_id: z.string(),
  })
  .refine((line) => toUnits(line.debit) > 0n !== toUnits(line.credit) > 0n, {
    message: 'Enter a debit or a credit',
    path: ['debit'],
  })

const schema = z
  .object({
    entry_date: z.string().min(1, 'Choose a date'),
    description: z.string().trim().min(1, 'Describe the entry').max(500),
    reference: z.string().trim().max(100),
    // Empty: the organisation's own currency.
    currency: z.string(),
    exchange_rate: z.string().trim(),
    lines: z.array(lineSchema).min(1),
  })
  .refine(
    (values) =>
      values.currency === '' ||
      (/^\d{1,10}(\.\d{1,8})?$/.test(values.exchange_rate) && Number(values.exchange_rate) > 0),
    { message: 'Enter the rate, such as 1.0837', path: ['exchange_rate'] },
  )

type FormValues = z.infer<typeof schema>

const BLANK_LINE = {
  account_id: '',
  description: '',
  debit: '',
  credit: '',
  branch_id: '',
  department_id: '',
}
const BLANK = { currency: '', exchange_rate: '' }

function valuesFrom(entry: JournalEntry | undefined): FormValues {
  if (!entry) {
    return {
      entry_date: todayIso(),
      description: '',
      reference: '',
      ...BLANK,
      lines: [BLANK_LINE, BLANK_LINE],
    }
  }
  const shown = (value: string) => (toUnits(value) === 0n ? '' : fromUnits(toUnits(value)))
  return {
    entry_date: entry.entry_date,
    description: entry.description,
    reference: entry.reference ?? '',
    currency: entry.currency ?? '',
    exchange_rate: entry.exchange_rate ?? '',
    // An entry in a foreign currency is edited in that currency.
    lines: entry.lines.map((line) => ({
      account_id: String(line.account_id),
      description: line.description ?? '',
      debit: shown(entry.currency ? line.foreign_debit : line.debit),
      credit: shown(entry.currency ? line.foreign_credit : line.credit),
      branch_id: line.branch_id === null ? '' : String(line.branch_id),
      department_id: line.department_id === null ? '' : String(line.department_id),
    })),
  }
}

/** Creates a journal entry, or edits a draft when the address has an entry id. */
export function JournalEntryFormPage() {
  const { entryId } = useParams()
  const key = useLedgerKey()
  const accounts = useAccounts()
  const entry = useQuery({
    queryKey: key('entry', entryId),
    queryFn: () => apiFetch<JournalEntry>(`/ledger/journal-entries/${entryId}`),
    enabled: entryId !== undefined,
  })

  if (accounts.isPending || (entryId !== undefined && entry.isPending)) {
    return <Loader aria-label="Loading" />
  }
  if (accounts.error || entry.error) return <FormError error={accounts.error ?? entry.error} />
  if (entry.data && entry.data.status !== 'draft') {
    return (
      <Alert color="yellow" variant="light">
        This entry is posted and cannot be changed.{' '}
        <Link to={`/ledger/entries/${entry.data.id}`}>Open it</Link> to post a reversal instead.
      </Alert>
    )
  }
  // The key gives an edited draft a fresh form if the address changes to another entry.
  return <EntryForm key={entryId ?? 'new'} accounts={accounts.data ?? []} entry={entry.data} />
}

function EntryForm({ accounts, entry }: { accounts: LedgerAccount[]; entry?: JournalEntry }) {
  const organisation = useOrganisation()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const key = useLedgerKey()
  const canPost = can(organisation, 'ledger', 'post')
  // One key for the life of this form: pressing Save twice, or a retry after a dropped
  // connection, creates one entry and not two.
  const [idempotencyKey] = useState(() => crypto.randomUUID())

  const form = useForm<FormValues>({ resolver: zodResolver(schema), defaultValues: valuesFrom(entry) })
  const lines = useFieldArray({ control: form.control, name: 'lines' })
  const watched = useWatch({ control: form.control, name: 'lines' })
  const debit = watched.reduce((sum, line) => sum + toUnits(line.debit ?? ''), 0n)
  const credit = watched.reduce((sum, line) => sum + toUnits(line.credit ?? ''), 0n)
  const balanced = debit === credit && debit > 0n
  // The tag columns appear only for a company that has branches or departments.
  const branches = useBranches().data ?? []
  const departments = useDepartments().data ?? []
  const foreign = useWatch({ control: form.control, name: 'currency' })
  // The amounts on the form are in this currency.
  const currency = foreign || organisation.base_currency

  const options = [
    { value: '', label: 'Choose an account' },
    ...postableAccounts(accounts).map((account) => ({
      value: String(account.id),
      label: `${account.code} ${account.name}`,
    })),
  ]

  const save = useMutation({
    mutationFn: async ({ values, post }: { values: FormValues; post: boolean }) => {
      const body = {
        entry_date: values.entry_date,
        description: values.description,
        reference: values.reference || null,
        currency: values.currency || null,
        exchange_rate: values.currency ? values.exchange_rate : null,
        lines: values.lines.map((line) => ({
          account_id: Number(line.account_id),
          description: line.description || null,
          debit: line.debit || '0',
          credit: line.credit || '0',
          branch_id: line.branch_id ? Number(line.branch_id) : null,
          department_id: line.department_id ? Number(line.department_id) : null,
        })),
      }
      if (!entry) {
        return apiFetch<JournalEntry>('/ledger/journal-entries', {
          method: 'POST',
          body: { ...body, post },
          headers: { 'Idempotency-Key': idempotencyKey },
        })
      }
      const path = `/ledger/journal-entries/${entry.id}`
      const saved = await apiFetch<JournalEntry>(path, { method: 'PUT', body })
      return post ? apiFetch<JournalEntry>(`${path}/post`, { method: 'POST' }) : saved
    },
    onSuccess: async (saved) => {
      await queryClient.invalidateQueries({ queryKey: key() })
      await navigate(`/ledger/entries/${saved.id}`)
    },
  })
  const submit = (post: boolean) => form.handleSubmit((values) => save.mutate({ values, post }))
  const errors = form.formState.errors

  return (
    <form onSubmit={submit(false)} noValidate>
      <Stack>
        <Title order={3}>{entry ? 'Edit draft entry' : 'New journal entry'}</Title>
        <FormError error={save.error} />
        <Group align="flex-start">
          <TextInput
            label="Date"
            type="date"
            error={errors.entry_date?.message}
            {...form.register('entry_date')}
          />
          <TextInput
            label="Description"
            style={{ flex: 1 }}
            miw={240}
            error={errors.description?.message}
            {...form.register('description')}
          />
          <TextInput
            label="Reference"
            description="Optional"
            error={errors.reference?.message}
            {...form.register('reference')}
          />
          <NativeSelect
            label="Currency"
            data={[
              { value: '', label: `${organisation.base_currency} (your currency)` },
              ...CURRENCIES.filter((code) => code !== organisation.base_currency),
            ]}
            {...form.register('currency')}
          />
          {foreign !== '' && (
            <TextInput
              label="Exchange rate"
              description={`What 1 ${foreign} is worth in ${organisation.base_currency}`}
              inputMode="decimal"
              w={190}
              error={errors.exchange_rate?.message}
              {...form.register('exchange_rate')}
            />
          )}
        </Group>
        {foreign !== '' && (
          <Text c="dimmed" size="sm">
            Enter the amounts in {foreign}. The entry is also recorded in{' '}
            {organisation.base_currency} at this rate, which is what reports add up.
          </Text>
        )}

        <Table.ScrollContainer minWidth={720}>
          <Table verticalSpacing="xs">
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Account</Table.Th>
                <Table.Th>Note</Table.Th>
                {branches.length > 0 && <Table.Th w={140}>Branch</Table.Th>}
                {departments.length > 0 && <Table.Th w={140}>Department</Table.Th>}
                <Table.Th w={140}>Debit</Table.Th>
                <Table.Th w={140}>Credit</Table.Th>
                <Table.Th w={40} />
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {lines.fields.map((field, index) => (
                <Table.Tr key={field.id} style={{ verticalAlign: 'top' }}>
                  <Table.Td>
                    <NativeSelect
                      aria-label={`Account, line ${index + 1}`}
                      data={options}
                      error={errors.lines?.[index]?.account_id?.message}
                      {...form.register(`lines.${index}.account_id`)}
                    />
                  </Table.Td>
                  <Table.Td>
                    <TextInput
                      aria-label={`Note, line ${index + 1}`}
                      error={errors.lines?.[index]?.description?.message}
                      {...form.register(`lines.${index}.description`)}
                    />
                  </Table.Td>
                  {branches.length > 0 && (
                    <Table.Td>
                      <NativeSelect
                        aria-label={`Branch, line ${index + 1}`}
                        data={tagOptions(branches, watched[index]?.branch_id ?? '', 'None')}
                        {...form.register(`lines.${index}.branch_id`)}
                      />
                    </Table.Td>
                  )}
                  {departments.length > 0 && (
                    <Table.Td>
                      <NativeSelect
                        aria-label={`Department, line ${index + 1}`}
                        data={tagOptions(departments, watched[index]?.department_id ?? '', 'None')}
                        {...form.register(`lines.${index}.department_id`)}
                      />
                    </Table.Td>
                  )}
                  <Table.Td>
                    <TextInput
                      aria-label={`Debit, line ${index + 1}`}
                      inputMode="decimal"
                      ta="right"
                      error={errors.lines?.[index]?.debit?.message}
                      {...form.register(`lines.${index}.debit`)}
                    />
                  </Table.Td>
                  <Table.Td>
                    <TextInput
                      aria-label={`Credit, line ${index + 1}`}
                      inputMode="decimal"
                      ta="right"
                      error={errors.lines?.[index]?.credit?.message}
                      {...form.register(`lines.${index}.credit`)}
                    />
                  </Table.Td>
                  <Table.Td>
                    <CloseButton
                      aria-label={`Remove line ${index + 1}`}
                      disabled={lines.fields.length <= 2}
                      onClick={() => lines.remove(index)}
                    />
                  </Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
            <Table.Tfoot>
              <Table.Tr>
                <Table.Td colSpan={2 + (branches.length > 0 ? 1 : 0) + (departments.length > 0 ? 1 : 0)}>
                  <Button variant="subtle" onClick={() => lines.append(BLANK_LINE)}>
                    Add line
                  </Button>
                </Table.Td>
                <Table.Td ta="right" fw={600}>
                  {formatMoney(fromUnits(debit), currency)}
                </Table.Td>
                <Table.Td ta="right" fw={600}>
                  {formatMoney(fromUnits(credit), currency)}
                </Table.Td>
                <Table.Td />
              </Table.Tr>
            </Table.Tfoot>
          </Table>
        </Table.ScrollContainer>

        <Text c={balanced ? 'green' : 'dimmed'} role="status">
          {balanced
            ? 'Debits and credits are equal.'
            : debit === credit
              ? 'Enter the amounts. Debits and credits must be equal before the entry can be posted.'
              : `Out of balance by ${formatMoney(
                  fromUnits(debit > credit ? debit - credit : credit - debit),
                  currency,
                )}.`}
        </Text>

        <Group>
          <Button type="submit" variant={canPost ? 'default' : 'filled'} loading={save.isPending}>
            Save draft
          </Button>
          {canPost && (
            <Button onClick={submit(true)} disabled={!balanced} loading={save.isPending}>
              Post
            </Button>
          )}
          <Button
            variant="subtle"
            component={Link}
            to={entry ? `/ledger/entries/${entry.id}` : '/ledger'}
          >
            Cancel
          </Button>
        </Group>
        {!canPost && (
          <Text c="dimmed" size="sm">
            Your role can save drafts. An accountant posts them.
          </Text>
        )}
      </Stack>
    </form>
  )
}
