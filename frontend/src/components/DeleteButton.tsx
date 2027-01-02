import { Button, Group, Text } from '@mantine/core'
import { useState } from 'react'

interface Props {
  /** True while the delete request is running. */
  pending: boolean
  onConfirm: () => void
  /** What the first button says. */
  label?: string
}

/**
 * A delete button that asks once before it acts, in place: the first press turns it
 * into "Yes, delete" and "Cancel", so nothing is lost to a slip of the hand.
 */
export function DeleteButton({ pending, onConfirm, label = 'Delete' }: Props) {
  const [asking, setAsking] = useState(false)
  if (!asking) {
    return (
      <Button variant="subtle" color="red" onClick={() => setAsking(true)}>
        {label}
      </Button>
    )
  }
  return (
    <Group gap="xs" role="group" aria-label="Confirm delete">
      <Text size="sm" c="dimmed">
        This cannot be undone.
      </Text>
      <Button color="red" loading={pending} onClick={onConfirm}>
        Yes, delete
      </Button>
      <Button variant="default" disabled={pending} onClick={() => setAsking(false)}>
        Cancel
      </Button>
    </Group>
  )
}
