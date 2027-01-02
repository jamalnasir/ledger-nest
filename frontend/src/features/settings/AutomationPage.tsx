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
  Textarea,
  TextInput,
  Title,
} from '@mantine/core'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'

import { apiFetch } from '../../api/client.ts'
import type { InvoiceSummary } from '../../api/sales-types.ts'
import type { AutomationRule } from '../../api/workflow-types.ts'
import { DeleteButton } from '../../components/DeleteButton.tsx'
import { FormError } from '../../components/FormError.tsx'
import { formatDate, todayIso } from '../../utils/dates.ts'
import { documentLabel } from '../../utils/numbering.ts'
import { useLedgerKey } from '../ledger/ledger-api.ts'

const KINDS = {
  invoice_reminder: 'Remind customers of overdue invoices',
  recurring_invoice: 'Make an invoice again on a schedule',
} as const

/** Things the application does by itself once a day. */
export function AutomationPage() {
  const queryClient = useQueryClient()
  const key = useLedgerKey()
  const rules = useQuery({
    queryKey: key('automation'),
    queryFn: () => apiFetch<AutomationRule[]>('/automation/rules'),
  })
  const [adding, setAdding] = useState(false)
  const [ran, setRan] = useState<Record<number, string>>({})
  const refresh = () => queryClient.invalidateQueries({ queryKey: key() })
  const run = useMutation({
    mutationFn: (id: number) =>
      apiFetch<{ rule_id: number; result: string }>(`/automation/rules/${id}/run`, { method: 'POST' }),
    onSuccess: async (answer) => {
      setRan({ ...ran, [answer.rule_id]: answer.result })
      await refresh()
    },
  })
  const remove = useMutation({
    mutationFn: (id: number) => apiFetch(`/automation/rules/${id}`, { method: 'DELETE' }),
    onSuccess: refresh,
  })

  return (
    <Stack>
      <Group justify="space-between" align="flex-start">
        <div>
          <Title order={2}>Automation</Title>
          <Text c="dimmed" maw={640}>
            Rules run by themselves once a day. You can also run one now to see what it does.
          </Text>
        </div>
        <Button onClick={() => setAdding(true)}>New rule</Button>
      </Group>
      <FormError error={rules.error ?? run.error ?? remove.error} />
      {rules.isPending && <Loader aria-label="Loading rules" />}
      {rules.data?.length === 0 && <Text c="dimmed">No rules yet.</Text>}
      {rules.data && rules.data.length > 0 && (
        <Table.ScrollContainer minWidth={760}>
          <Table verticalSpacing="sm" aria-label="Automation rules">
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Rule</Table.Th>
                <Table.Th>What it does</Table.Th>
                <Table.Th>Last run</Table.Th>
                <Table.Th w={260} />
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {rules.data.map((rule) => (
                <Table.Tr key={rule.id}>
                  <Table.Td>
                    <Group gap="xs">
                      {rule.name}
                      {!rule.is_active && (
                        <Badge color="gray" variant="light">
                          off
                        </Badge>
                      )}
                    </Group>
                  </Table.Td>
                  <Table.Td>
                    {KINDS[rule.kind]}
                    {rule.kind === 'recurring_invoice' &&
                      `: ${String(rule.config.frequency)}, next on ${formatDate(String(rule.config.next_date))}`}
                  </Table.Td>
                  <Table.Td>
                    <Text size="sm" role="status">
                      {ran[rule.id] ?? rule.last_result ?? 'Not run yet.'}
                    </Text>
                  </Table.Td>
                  <Table.Td>
                    <Group gap="xs" justify="flex-end" wrap="nowrap">
                      <Button
                        size="compact-sm"
                        variant="default"
                        aria-label={`Run ${rule.name} now`}
                        loading={run.isPending && run.variables === rule.id}
                        onClick={() => run.mutate(rule.id)}
                      >
                        Run now
                      </Button>
                      <DeleteButton
                        pending={remove.isPending}
                        onConfirm={() => remove.mutate(rule.id)}
                      />
                    </Group>
                  </Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </Table.ScrollContainer>
      )}
      <Modal opened={adding} onClose={() => setAdding(false)} title="New rule" size="lg">
        <RuleForm
          onDone={async () => {
            setAdding(false)
            await refresh()
          }}
        />
      </Modal>
    </Stack>
  )
}

function RuleForm({ onDone }: { onDone: () => Promise<void> }) {
  const [kind, setKind] = useState<keyof typeof KINDS>('invoice_reminder')
  const [name, setName] = useState('')
  const [days, setDays] = useState('7')
  const [repeat, setRepeat] = useState('14')
  const [message, setMessage] = useState('')
  const [sourceId, setSourceId] = useState('')
  const [frequency, setFrequency] = useState('monthly')
  const [nextDate, setNextDate] = useState(todayIso)
  const [post, setPost] = useState(false)
  const invoices = useQuery({
    queryKey: ['automation-invoices'],
    queryFn: () =>
      apiFetch<{ items: InvoiceSummary[] }>('/sales/invoices?kind=invoice&limit=100').then(
        (page) => page.items,
      ),
    enabled: kind === 'recurring_invoice',
  })
  const whole = (value: string) => /^\d{1,3}$/.test(value)
  const valid =
    name.trim() !== '' &&
    (kind === 'invoice_reminder'
      ? whole(days) && whole(repeat) && Number(repeat) > 0
      : sourceId !== '' && nextDate !== '')
  const create = useMutation({
    mutationFn: () =>
      apiFetch('/automation/rules', {
        method: 'POST',
        body: {
          name: name.trim(),
          config:
            kind === 'invoice_reminder'
              ? {
                  kind,
                  days_overdue: Number(days),
                  repeat_days: Number(repeat),
                  message: message.trim() || null,
                }
              : {
                  kind,
                  source_invoice_id: Number(sourceId),
                  frequency,
                  next_date: nextDate,
                  post,
                },
        },
      }),
    onSuccess: onDone,
  })

  return (
    <Stack>
      <FormError error={create.error ?? invoices.error} />
      <SimpleGrid cols={{ base: 1, sm: 2 }}>
        <TextInput label="Name" value={name} onChange={(event) => setName(event.currentTarget.value)} />
        <NativeSelect
          label="What it does"
          data={Object.entries(KINDS).map(([value, label]) => ({ value, label }))}
          value={kind}
          onChange={(event) => setKind(event.currentTarget.value as keyof typeof KINDS)}
        />
      </SimpleGrid>
      {kind === 'invoice_reminder' ? (
        <>
          <SimpleGrid cols={{ base: 1, sm: 2 }}>
            <TextInput
              label="Days after the due date"
              description="When an invoice is first reminded about."
              inputMode="numeric"
              value={days}
              onChange={(event) => setDays(event.currentTarget.value)}
            />
            <TextInput
              label="Days between reminders"
              description="Before the same invoice is reminded about again."
              inputMode="numeric"
              value={repeat}
              onChange={(event) => setRepeat(event.currentTarget.value)}
            />
          </SimpleGrid>
          <Textarea
            label="Message"
            description="Optional. Added to the email, above the figures."
            autosize
            minRows={2}
            value={message}
            onChange={(event) => setMessage(event.currentTarget.value)}
          />
        </>
      ) : (
        <>
          <NativeSelect
            label="Invoice to copy"
            description="Its customer, lines and currency are used for each copy."
            data={[
              { value: '', label: 'Choose an invoice' },
              ...(invoices.data ?? []).map((invoice) => ({
                value: String(invoice.id),
                label: `${documentLabel('invoice', invoice.number)} · ${invoice.customer_name} · ${invoice.total}`,
              })),
            ]}
            value={sourceId}
            onChange={(event) => setSourceId(event.currentTarget.value)}
          />
          <SimpleGrid cols={{ base: 1, sm: 2 }}>
            <NativeSelect
              label="How often"
              data={[
                { value: 'weekly', label: 'Every week' },
                { value: 'monthly', label: 'Every month' },
                { value: 'quarterly', label: 'Every quarter' },
                { value: 'yearly', label: 'Every year' },
              ]}
              value={frequency}
              onChange={(event) => setFrequency(event.currentTarget.value)}
            />
            <TextInput
              label="Date of the next copy"
              type="date"
              value={nextDate}
              onChange={(event) => setNextDate(event.currentTarget.value)}
            />
          </SimpleGrid>
          <Checkbox
            label="Post each copy"
            description="Otherwise each copy is left as a draft for you to check."
            checked={post}
            onChange={(event) => setPost(event.currentTarget.checked)}
          />
        </>
      )}
      <Group justify="flex-end">
        <Button disabled={!valid} loading={create.isPending} onClick={() => create.mutate()}>
          Save rule
        </Button>
      </Group>
    </Stack>
  )
}
