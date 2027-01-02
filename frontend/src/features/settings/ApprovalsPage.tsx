import {
  Anchor,
  Badge,
  Button,
  Checkbox,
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
import { Link } from 'react-router'

import { apiFetch } from '../../api/client.ts'
import type { ApprovalRequest, ApprovalRule } from '../../api/workflow-types.ts'
import { FormError } from '../../components/FormError.tsx'
import { formatDate } from '../../utils/dates.ts'
import { fromUnits, isAmount, toUnits } from '../../utils/decimal.ts'
import { formatMoney } from '../../utils/money.ts'
import { useOrganisation } from '../auth/auth-context.ts'
import { useLedgerKey } from '../ledger/ledger-api.ts'

const PATHS: Record<string, string> = {
  invoice: '/sales/invoices',
  credit_note: '/sales/invoices',
  bill: '/purchases/bills',
  vendor_credit: '/purchases/bills',
  journal_entry: '/ledger/entries',
}
const COLORS = { pending: 'blue', approved: 'teal', rejected: 'red' } as const

/** Requests waiting for a decision, and the rules that say what needs approval. */
export function ApprovalsPage() {
  const organisation = useOrganisation()
  const queryClient = useQueryClient()
  const key = useLedgerKey()
  const isAdmin = organisation.role === 'admin' || organisation.role === 'owner'
  const money = (value: string) => formatMoney(value, organisation.base_currency)
  const [all, setAll] = useState(false)
  const requests = useQuery({
    queryKey: key('approval', 'requests', all),
    queryFn: () => apiFetch<ApprovalRequest[]>(`/approvals/requests?pending_only=${!all}`),
  })
  const rules = useQuery({
    queryKey: key('approval', 'rules'),
    queryFn: () => apiFetch<ApprovalRule[]>('/approvals/rules'),
  })
  const refresh = () => queryClient.invalidateQueries({ queryKey: key('approval') })
  const decide = useMutation({
    mutationFn: ({ id, approve }: { id: number; approve: boolean }) =>
      apiFetch(`/approvals/requests/${id}/${approve ? 'approve' : 'reject'}`, {
        method: 'POST',
        body: {},
      }),
    onSuccess: refresh,
  })

  return (
    <Stack gap="xl">
      <Stack>
        <Group justify="space-between" align="flex-start">
          <div>
            <Title order={2}>Approvals</Title>
            <Text c="dimmed" maw={640}>
              Documents that a rule says someone senior must agree to before they are posted.
              Nobody approves their own request.
            </Text>
          </div>
          <Checkbox
            label="Show decided requests too"
            checked={all}
            onChange={(event) => setAll(event.currentTarget.checked)}
          />
        </Group>
        <FormError error={requests.error ?? decide.error} />
        {requests.isPending && <Loader aria-label="Loading requests" />}
        {requests.data?.length === 0 && <Text c="dimmed">Nothing is waiting for approval.</Text>}
        {requests.data && requests.data.length > 0 && (
          <Table.ScrollContainer minWidth={760}>
            <Table verticalSpacing="sm" aria-label="Approval requests">
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>Document</Table.Th>
                  <Table.Th>Asked by</Table.Th>
                  <Table.Th>Note</Table.Th>
                  <Table.Th ta="right">Amount</Table.Th>
                  <Table.Th w={190} />
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {requests.data.map((request) => {
                  const path = PATHS[request.kind]
                  const name = `${request.label}: ${request.summary}`
                  return (
                    <Table.Tr key={request.id}>
                      <Table.Td>
                        {path ? (
                          <Anchor component={Link} to={`${path}/${request.document_id}`}>
                            {name}
                          </Anchor>
                        ) : (
                          name
                        )}
                      </Table.Td>
                      <Table.Td>
                        {request.requested_by} · {formatDate(request.requested_at.slice(0, 10))}
                      </Table.Td>
                      <Table.Td>{request.note}</Table.Td>
                      <Table.Td ta="right">{money(request.amount)}</Table.Td>
                      <Table.Td ta="right">
                        {request.can_decide ? (
                          <Group gap="xs" justify="flex-end" wrap="nowrap">
                            <Button
                              size="compact-sm"
                              loading={decide.isPending}
                              onClick={() => decide.mutate({ id: request.id, approve: true })}
                            >
                              Approve
                            </Button>
                            <Button
                              size="compact-sm"
                              variant="default"
                              onClick={() => decide.mutate({ id: request.id, approve: false })}
                            >
                              Reject
                            </Button>
                          </Group>
                        ) : (
                          <Badge color={COLORS[request.status]} variant="light">
                            {request.status === 'pending' ? 'waiting' : request.status}
                          </Badge>
                        )}
                      </Table.Td>
                    </Table.Tr>
                  )
                })}
              </Table.Tbody>
            </Table>
          </Table.ScrollContainer>
        )}
      </Stack>

      <Stack>
        <div>
          <Title order={3}>Rules</Title>
          <Text c="dimmed" maw={640}>
            For each kind of document: from what amount it needs approval, and who may give it.
            {!isAdmin && ' An admin sets these.'}
          </Text>
        </div>
        <FormError error={rules.error} />
        {rules.data && (
          <Table verticalSpacing="xs" maw={820} aria-label="Approval rules">
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Document</Table.Th>
                <Table.Th w={170}>From ({organisation.base_currency})</Table.Th>
                <Table.Th w={170}>Approved by</Table.Th>
                <Table.Th>On</Table.Th>
                <Table.Th w={90} />
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {rules.data.map((rule) => (
                <RuleRow key={rule.kind} rule={rule} canEdit={isAdmin} onSaved={refresh} />
              ))}
            </Table.Tbody>
          </Table>
        )}
      </Stack>
    </Stack>
  )
}

function RuleRow({ rule, canEdit, onSaved }: { rule: ApprovalRule; canEdit: boolean; onSaved: () => Promise<void> }) {
  const [amount, setAmount] = useState(fromUnits(toUnits(rule.min_amount)))
  const [role, setRole] = useState(rule.approver_role)
  const [active, setActive] = useState(rule.is_active)
  const save = useMutation({
    mutationFn: () =>
      apiFetch('/approvals/rules', {
        method: 'PUT',
        body: { kind: rule.kind, min_amount: amount || '0', approver_role: role, is_active: active },
      }),
    onSuccess: onSaved,
  })
  const label = rule.label.charAt(0).toUpperCase() + rule.label.slice(1)
  return (
    <Table.Tr>
      <Table.Td>
        {label}
        <FormError error={save.error} />
      </Table.Td>
      <Table.Td>
        <TextInput
          aria-label={`Amount for ${rule.label}`}
          inputMode="decimal"
          ta="right"
          disabled={!canEdit}
          value={amount}
          onChange={(event) => setAmount(event.currentTarget.value)}
          error={amount.trim() === '' || isAmount(amount) ? undefined : 'Use an amount like 5000'}
        />
      </Table.Td>
      <Table.Td>
        <NativeSelect
          aria-label={`Approver for ${rule.label}`}
          disabled={!canEdit}
          data={[
            { value: 'accountant', label: 'An accountant' },
            { value: 'admin', label: 'An admin' },
            { value: 'owner', label: 'An owner' },
          ]}
          value={role}
          onChange={(event) => setRole(event.currentTarget.value as typeof role)}
        />
      </Table.Td>
      <Table.Td>
        <Checkbox
          aria-label={`Rule for ${rule.label} is on`}
          disabled={!canEdit}
          checked={active}
          onChange={(event) => setActive(event.currentTarget.checked)}
        />
      </Table.Td>
      <Table.Td>
        {canEdit && (
          <Button
            size="compact-sm"
            variant="default"
            aria-label={`Save the rule for ${rule.label}`}
            disabled={amount.trim() !== '' && !isAmount(amount)}
            loading={save.isPending}
            onClick={() => save.mutate()}
          >
            Save
          </Button>
        )}
      </Table.Td>
    </Table.Tr>
  )
}
