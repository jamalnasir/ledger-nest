import { Button, Divider, Group, Stack, Text } from '@mantine/core'
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'

import { apiFetch } from '../../api/client.ts'
import type { DemoAccount } from '../../api/types.ts'
import { useAuth } from './auth-context.ts'

/**
 * One-click sign-in as each demo role. The server returns demo accounts only when
 * DEMO_MODE is on, so on a normal installation this renders nothing.
 */
export function DemoLogins({ onError }: { onError: (error: unknown) => void }) {
  const { login } = useAuth()
  const [signingInAs, setSigningInAs] = useState<string | null>(null)
  const accounts = useQuery({
    queryKey: ['demo-accounts'],
    queryFn: () => apiFetch<DemoAccount[]>('/auth/demo-accounts', { auth: false }),
    staleTime: Infinity,
  })

  if (!accounts.data?.length) return null

  const signIn = async (account: DemoAccount) => {
    onError(null)
    setSigningInAs(account.email)
    try {
      await login(account.email, account.password)
    } catch (error) {
      onError(error)
      setSigningInAs(null)
    }
  }

  return (
    <Stack gap="xs">
      <Divider label="Demo logins" labelPosition="center" />
      <Text size="sm" c="dimmed">
        Try LedgerNest as each role. Demo data is shared and may be reset.
      </Text>
      {accounts.data.map((account) => (
        <Button
          key={account.email}
          variant="default"
          fullWidth
          justify="space-between"
          loading={signingInAs === account.email}
          disabled={signingInAs !== null && signingInAs !== account.email}
          onClick={() => void signIn(account)}
          rightSection={
            <Text size="xs" c="dimmed">
              {account.email}
            </Text>
          }
        >
          <Group gap={6}>
            <Text span fw={600} tt="capitalize">
              {account.role}
            </Text>
          </Group>
        </Button>
      ))}
    </Stack>
  )
}
