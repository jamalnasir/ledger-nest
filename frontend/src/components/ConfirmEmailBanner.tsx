import { Alert, Button, Group, Text } from '@mantine/core'
import { useMutation } from '@tanstack/react-query'

import { apiFetch } from '../api/client.ts'
import { useAuth } from '../features/auth/auth-context.ts'

/** Reminds a signed-in user to confirm their email address, and can send the link again. */
export function ConfirmEmailBanner() {
  const { user } = useAuth()
  const resend = useMutation({
    mutationFn: () => apiFetch('/auth/verify-email/request', { method: 'POST' }),
  })
  if (!user || user.email_verified) return null

  return (
    <Alert color="yellow" variant="light" mb="md" className="no-print">
      <Group justify="space-between">
        <Text size="sm">
          {resend.isSuccess
            ? `A new link is on its way to ${user.email}.`
            : resend.error instanceof Error
              ? resend.error.message
              : `Confirm your email address: open the link we sent to ${user.email}.`}
        </Text>
        {!resend.isSuccess && (
          <Button
            variant="default"
            size="compact-sm"
            loading={resend.isPending}
            onClick={() => resend.mutate()}
          >
            Send the link again
          </Button>
        )}
      </Group>
    </Alert>
  )
}
