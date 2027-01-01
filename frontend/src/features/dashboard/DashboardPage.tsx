import { Badge, Card, Group, Stack, Text, Title } from '@mantine/core'

import { useReadiness } from '../../api/health.ts'
import { useOrganisation } from '../auth/auth-context.ts'

export function DashboardPage() {
  const organisation = useOrganisation()
  const readiness = useReadiness()

  const status = readiness.isPending
    ? { color: 'gray', label: 'Checking' }
    : readiness.isSuccess
      ? { color: 'green', label: 'Connected' }
      : { color: 'red', label: 'Unavailable' }

  return (
    <Stack>
      <div>
        <Title order={2}>{organisation.name}</Title>
        <Text c="dimmed">
          Base currency {organisation.base_currency} · your role: {organisation.role}
        </Text>
      </div>
      <Card withBorder maw={420}>
        <Group justify="space-between">
          <Text fw={500}>API and database</Text>
          <Badge color={status.color}>{status.label}</Badge>
        </Group>
        {readiness.isError && (
          <Text c="dimmed" size="sm" mt="xs">
            {readiness.error.message}
          </Text>
        )}
      </Card>
    </Stack>
  )
}
