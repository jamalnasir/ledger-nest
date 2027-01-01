import { Stack, Text, Title } from '@mantine/core'

interface Props {
  title: string
  summary: string
  note?: string
}

export function ComingSoon({ title, summary, note = 'This module is not built yet.' }: Props) {
  return (
    <Stack gap="xs">
      <Title order={2}>{title}</Title>
      <Text c="dimmed">{summary}</Text>
      {note && <Text>{note}</Text>}
    </Stack>
  )
}
