import {
  Anchor,
  Badge,
  Button,
  Group,
  Loader,
  Pagination,
  SegmentedControl,
  Table,
  Text,
} from '@mantine/core'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router'

import { apiFetch } from '../../api/client.ts'
import type { JournalPage } from '../../api/ledger-types.ts'
import { roleAtLeast } from '../../api/types.ts'
import { FormError } from '../../components/FormError.tsx'
import { formatDate } from '../../utils/dates.ts'
import { formatMoney } from '../../utils/money.ts'
import { useOrganisation } from '../auth/auth-context.ts'
import { entryLabel, useLedgerKey } from './ledger-api.ts'

const PAGE_SIZE = 25
type Filter = 'all' | 'posted' | 'draft'

export function JournalListPage() {
  const organisation = useOrganisation()
  const key = useLedgerKey()
  const [filter, setFilter] = useState<Filter>('all')
  const [page, setPage] = useState(1)

  const entries = useQuery({
    queryKey: key('entries', filter, page),
    queryFn: () => {
      const params = new URLSearchParams({
        limit: String(PAGE_SIZE),
        offset: String((page - 1) * PAGE_SIZE),
      })
      if (filter !== 'all') params.set('status', filter)
      return apiFetch<JournalPage>(`/ledger/journal-entries?${params.toString()}`)
    },
    placeholderData: keepPreviousData,
  })
  const pages = Math.ceil((entries.data?.total ?? 0) / PAGE_SIZE)

  return (
    <>
      <Group justify="space-between">
        <SegmentedControl
          aria-label="Show entries"
          value={filter}
          onChange={(value) => {
            setFilter(value as Filter)
            setPage(1)
          }}
          data={[
            { value: 'all', label: 'All' },
            { value: 'posted', label: 'Posted' },
            { value: 'draft', label: 'Drafts' },
          ]}
        />
        {roleAtLeast(organisation.role, 'clerk') && (
          <Button component={Link} to="/ledger/entries/new">
            New entry
          </Button>
        )}
      </Group>

      <FormError error={entries.error} />
      {entries.isPending && <Loader aria-label="Loading journal entries" />}
      {entries.data?.items.length === 0 && (
        <Text c="dimmed">
          {filter === 'all' ? 'No journal entries yet.' : `No ${filter} entries.`}
        </Text>
      )}
      {entries.data && entries.data.items.length > 0 && (
        <Table.ScrollContainer minWidth={640}>
          <Table verticalSpacing="sm" highlightOnHover>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Date</Table.Th>
                <Table.Th>Entry</Table.Th>
                <Table.Th>Description</Table.Th>
                <Table.Th>Reference</Table.Th>
                <Table.Th ta="right">Amount</Table.Th>
                <Table.Th>Status</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {entries.data.items.map((entry) => (
                <Table.Tr key={entry.id}>
                  <Table.Td>{formatDate(entry.entry_date)}</Table.Td>
                  <Table.Td>
                    <Anchor component={Link} to={`/ledger/entries/${entry.id}`}>
                      {entryLabel(entry)}
                    </Anchor>
                  </Table.Td>
                  <Table.Td>{entry.description}</Table.Td>
                  <Table.Td>{entry.reference}</Table.Td>
                  <Table.Td ta="right">
                    {formatMoney(entry.total, organisation.base_currency)}
                  </Table.Td>
                  <Table.Td>
                    <Group gap="xs">
                      <Badge color={entry.status === 'posted' ? 'green' : 'gray'} variant="light">
                        {entry.status}
                      </Badge>
                      {entry.reversed_by_id !== null && (
                        <Badge color="orange" variant="light">
                          reversed
                        </Badge>
                      )}
                      {entry.reverses_id !== null && (
                        <Badge color="orange" variant="light">
                          reversal
                        </Badge>
                      )}
                      {entry.is_closing && (
                        <Badge color="blue" variant="light">
                          year-end
                        </Badge>
                      )}
                    </Group>
                  </Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </Table.ScrollContainer>
      )}
      {pages > 1 && <Pagination total={pages} value={page} onChange={setPage} />}
    </>
  )
}
