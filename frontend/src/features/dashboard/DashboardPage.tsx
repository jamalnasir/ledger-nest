import { Badge, Card, Group, Stack, Text, Title } from '@mantine/core'

import { useReadiness } from '../../api/health.ts'

export function DashboardPage() {
  const readiness = useReadiness()

  const status = readiness.isPending
    ? { color: 'gray', label: 'Checking' }
    : readiness.isSuccess
      ? { color: 'green', label: 'Connected' }
      : { color: 'red', label: 'Unavailable' }

  return (
    <Stack>
      <Title order={2}>Dashboard</Title>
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
