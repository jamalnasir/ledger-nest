import { Center, Paper, Stack, Title } from '@mantine/core'
import type { ReactNode } from 'react'

import { Logo } from '../../components/Logo.tsx'

export function AuthCard({ title, children }: { title: string; children: ReactNode }) {
  return (
    <Center mih="100vh" p="md">
      <Paper withBorder shadow="sm" p="xl" radius="md" w="100%" maw={420}>
        <Stack>
          <Logo size={36} />
          <Title order={2}>{title}</Title>
          {children}
        </Stack>
      </Paper>
    </Center>
  )
}
