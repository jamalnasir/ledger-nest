import { Button, Group, Loader, Stack, Table, Text, Title } from '@mantine/core'
import { useInfiniteQuery } from '@tanstack/react-query'

import { apiFetch } from '../../api/client.ts'
import type { AuditPage } from '../../api/types.ts'
import { FormError } from '../../components/FormError.tsx'
import { useOrganisation } from '../auth/auth-context.ts'
import { actionLabel, describeChanges } from './audit-format.ts'

const PAGE_SIZE = 50

export function AuditLogPage() {
  const organisation = useOrganisation()
  const log = useInfiniteQuery({
    queryKey: ['audit-log', organisation.id],
    initialPageParam: null as number | null,
    queryFn: ({ pageParam }) =>
      apiFetch<AuditPage>(
        `/organisations/current/audit-log?limit=${PAGE_SIZE}` +
          (pageParam === null ? '' : `&before_id=${pageParam}`),
      ),
    getNextPageParam: (lastPage) => lastPage.next_before_id,
  })
  const entries = log.data?.pages.flatMap((page) => page.items) ?? []

  return (
    <Stack>
      <div>
        <Title order={2}>Audit log</Title>
        <Text c="dimmed">
          Every change in {organisation.name}, newest first. Entries cannot be edited or deleted.
        </Text>
      </div>

      <FormError error={log.error} />
      {log.isPending && <Loader aria-label="Loading audit log" />}
      {log.data && (
        <Table.ScrollContainer minWidth={640}>
          <Table verticalSpacing="sm">
            <Table.Thead>
              <Table.Tr>
                <Table.Th>When</Table.Th>
                <Table.Th>Who</Table.Th>
                <Table.Th>What</Table.Th>
                <Table.Th>Details</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {entries.map((entry) => (
                <Table.Tr key={entry.id}>
                  <Table.Td style={{ whiteSpace: 'nowrap' }}>
                    {new Date(entry.created_at).toLocaleString()}
                  </Table.Td>
                  <Table.Td>{entry.actor_email ?? 'System'}</Table.Td>
                  <Table.Td>{actionLabel(entry.action)}</Table.Td>
                  <Table.Td>
                    {describeChanges(entry.changes).map((line) => (
                      <Text key={line} size="sm">
                        {line}
                      </Text>
                    ))}
                  </Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </Table.ScrollContainer>
      )}
      {log.hasNextPage && (
        <Group>
          <Button
            variant="default"
            loading={log.isFetchingNextPage}
            onClick={() => void log.fetchNextPage()}
          >
            Load older entries
          </Button>
        </Group>
      )}
    </Stack>
  )
}
