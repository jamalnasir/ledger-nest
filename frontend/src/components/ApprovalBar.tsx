import { Alert, Button, Group, Text, TextInput } from '@mantine/core'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'

import { apiFetch } from '../api/client.ts'
import type { ApprovalStatus } from '../api/workflow-types.ts'
import { useLedgerKey } from '../features/ledger/ledger-api.ts'
import { FormError } from './FormError.tsx'

interface Props {
  /** invoice, credit_note, bill, vendor_credit, journal_entry or payroll. */
  kind: string
  documentId: number
}

/**
 * On a draft that a rule says needs approval: where its approval stands, and a way to
 * ask for it. Shows nothing for a draft no rule covers.
 */
export function ApprovalBar({ kind, documentId }: Props) {
  const queryClient = useQueryClient()
  const key = useLedgerKey()
  const [note, setNote] = useState('')
  const status = useQuery({
    queryKey: key('approval', kind, documentId),
    queryFn: () =>
      apiFetch<ApprovalStatus>(`/approvals/status?kind=${kind}&document_id=${documentId}`),
  })
  const ask = useMutation({
    mutationFn: () =>
      apiFetch('/approvals/requests', {
        method: 'POST',
        body: { kind, document_id: documentId, note: note.trim() || null },
      }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: key('approval') }),
  })
  const data = status.data
  if (!data || !data.required) return null
  const request = data.request
  if (data.approved) {
    return (
      <Alert color="teal" variant="light" title="Approved">
        {request?.decided_by ?? 'Someone'} approved this. It can be posted.
      </Alert>
    )
  }
  const waiting = request?.status === 'pending'
  return (
    <Alert
      color={waiting ? 'blue' : 'yellow'}
      variant="light"
      title={waiting ? 'Waiting for approval' : 'Needs approval before posting'}
    >
      <FormError error={ask.error} />
      {waiting ? (
        <Text size="sm">
          Approval was asked for{request?.requested_by ? ` by ${request.requested_by}` : ''}. An{' '}
          {data.approver_role} can decide on the Approvals page.
        </Text>
      ) : (
        <>
          <Text size="sm" mb="xs">
            {request?.status === 'rejected'
              ? `The last request was rejected${request.decision_note ? `: ${request.decision_note}` : '.'}`
              : request
                ? 'It has changed since it was approved.'
                : `A rule asks for an ${data.approver_role} to approve a document of this size.`}
          </Text>
          <Group align="flex-end">
            <TextInput
              label="Note for the approver"
              description="Optional"
              miw={280}
              value={note}
              onChange={(event) => setNote(event.currentTarget.value)}
            />
            <Button loading={ask.isPending} onClick={() => ask.mutate()}>
              Ask for approval
            </Button>
          </Group>
        </>
      )}
    </Alert>
  )
}
