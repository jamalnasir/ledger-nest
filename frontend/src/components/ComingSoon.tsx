import { Stack, Text, Title } from '@mantine/core'

export function ComingSoon({ title, summary }: { title: string; summary: string }) {
  return (
    <Stack gap="xs">
      <Title order={2}>{title}</Title>
      <Text c="dimmed">{summary}</Text>
      <Text>This module is not built yet.</Text>
    </Stack>
  )
}
