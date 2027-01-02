import { Alert, Button, Group, Modal, Stack, TextInput } from '@mantine/core'
import { IconAlertTriangle } from '@tabler/icons-react'
import { useState } from 'react'

import { FormError } from './FormError.tsx'
import { todayIso } from '../utils/dates.ts'

interface Props {
  opened: boolean
  onClose: () => void
  title: string
  /** What voiding does to this document, in a sentence or two. */
  children: React.ReactNode
  pending: boolean
  error: unknown
  onConfirm: (entryDate: string) => void
  /** What the red button says. Left out: Void. */
  confirmLabel?: string
}

/** Asks for the date of the reversing journal entry, then voids a document. */
export function VoidDialog(props: Props) {
  const [entryDate, setEntryDate] = useState(todayIso)

  return (
    <Modal opened={props.opened} onClose={props.onClose} title={props.title}>
      <Stack>
        <Alert color="red" variant="light" icon={<IconAlertTriangle size={18} aria-hidden />}>
          {props.children}
        </Alert>
        <TextInput
          label="Date of the reversal"
          description="It must fall in an open period."
          type="date"
          value={entryDate}
          onChange={(event) => setEntryDate(event.currentTarget.value)}
        />
        <FormError error={props.error} />
        <Group justify="flex-end">
          <Button variant="default" onClick={props.onClose} data-autofocus>
            Cancel
          </Button>
          <Button
            color="red"
            loading={props.pending}
            disabled={!entryDate}
            onClick={() => props.onConfirm(entryDate)}
          >
            {props.confirmLabel ?? 'Void'}
          </Button>
        </Group>
      </Stack>
    </Modal>
  )
}
