import { Anchor, Badge, Button, Group, Loader, Pagination, Stack, Table, Text, Title } from '@mantine/core'
import { keepPreviousData, useMutation, useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useParams } from 'react-router'

import { apiFetch } from '../../api/client.ts'
import type { Adjustment, AdjustmentSummary, Page } from '../../api/inventory-types.ts'
import { can } from '../../api/types.ts'
import { FormError } from '../../components/FormError.tsx'
import { VoidDialog } from '../../components/VoidDialog.tsx'
import { formatDate } from '../../utils/dates.ts'
import { formatMoney } from '../../utils/money.ts'
import { documentLabel } from '../../utils/numbering.ts'
import { useOrganisation } from '../auth/auth-context.ts'
import { useAccounts } from '../ledger/ledger-api.ts'
import { formatQuantity, useInventoryKey, useRefreshInventory } from './inventory-api.ts'

const PAGE_SIZE = 25

export function AdjustmentListPage() {
  const organisation = useOrganisation()
  const key = useInventoryKey()
  const [page, setPage] = useState(1)
  const adjustments = useQuery({
    queryKey: key('adjustments', page),
    queryFn: () =>
      apiFetch<Page<AdjustmentSummary>>(
        `/inventory/adjustments?limit=${PAGE_SIZE}&offset=${(page - 1) * PAGE_SIZE}`,
      ),
    placeholderData: keepPreviousData,
  })
  const pages = Math.ceil((adjustments.data?.total ?? 0) / PAGE_SIZE)

  return (
    <>
      <Group justify="space-between">
        <Text c="dimmed" maw={560}>
          Corrections to stock that no bill or invoice explains: the stock you start with,
          the result of a count, damage or loss.
        </Text>
        {can(organisation, 'inventory', 'post') && (
          <Button component={Link} to="/inventory/adjustments/new">
            New adjustment
          </Button>
        )}
      </Group>

      <FormError error={adjustments.error} />
      {adjustments.isPending && <Loader aria-label="Loading adjustments" />}
      {adjustments.data?.items.length === 0 && <Text c="dimmed">No adjustments yet.</Text>}
      {adjustments.data && adjustments.data.items.length > 0 && (
        <Table.ScrollContainer minWidth={680}>
          <Table verticalSpacing="sm" highlightOnHover>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Adjustment</Table.Th>
                <Table.Th>Date</Table.Th>
                <Table.Th>Warehouse</Table.Th>
                <Table.Th>Reason</Table.Th>
                <Table.Th ta="right">Value</Table.Th>
                <Table.Th />
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {adjustments.data.items.map((adjustment) => (
                <Table.Tr key={adjustment.id}>
                  <Table.Td>
                    <Anchor component={Link} to={`/inventory/adjustments/${adjustment.id}`}>
                      {documentLabel('stock_adjustment', adjustment.number)}
                    </Anchor>
                  </Table.Td>
                  <Table.Td>{formatDate(adjustment.adjustment_date)}</Table.Td>
                  <Table.Td>{adjustment.warehouse_name}</Table.Td>
                  <Table.Td>{adjustment.reason}</Table.Td>
                  <Table.Td ta="right">
                    {formatMoney(adjustment.value, organisation.base_currency)}
                  </Table.Td>
                  <Table.Td>
                    {adjustment.status === 'void' && (
                      <Badge color="red" variant="light">
                        void
                      </Badge>
                    )}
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

export function AdjustmentPage() {
  const { adjustmentId } = useParams()
  const organisation = useOrganisation()
  const key = useInventoryKey()
  const refresh = useRefreshInventory()
  const accounts = useAccounts()
  const path = `/inventory/adjustments/${adjustmentId}`
  const [voiding, setVoiding] = useState(false)

  const adjustment = useQuery({
    queryKey: key('adjustment', adjustmentId),
    queryFn: () => apiFetch<Adjustment>(path),
  })
  const voidAdjustment = useMutation({
    mutationFn: (entryDate: string) =>
      apiFetch<Adjustment>(`${path}/void`, { method: 'POST', body: { entry_date: entryDate } }),
    onSuccess: async () => {
      setVoiding(false)
      await refresh()
    },
  })

  if (adjustment.isPending) return <Loader aria-label="Loading adjustment" />
  if (adjustment.error) return <FormError error={adjustment.error} />
  const data = adjustment.data
  const money = (value: string) => formatMoney(value, organisation.base_currency)
  const label = documentLabel('stock_adjustment', data.number)
  const account = accounts.data?.find((candidate) => candidate.id === data.account_id)

  return (
    <Stack>
      <Group justify="space-between" align="flex-start">
        <div>
          <Group gap="sm">
            <Title order={3}>Stock adjustment {label}</Title>
            {data.status === 'void' && (
              <Badge color="red" variant="light">
                void
              </Badge>
            )}
          </Group>
          <Text>
            {formatDate(data.adjustment_date)} · {data.warehouse_name}
            {account && ` · against ${account.code} ${account.name}`}
          </Text>
          {data.reason && <Text c="dimmed">Reason: {data.reason}</Text>}
          {data.journal_entry_id !== null && (
            <Text c="dimmed">
              Posted as{' '}
              <Anchor component={Link} to={`/ledger/entries/${data.journal_entry_id}`}>
                a journal entry
              </Anchor>
              .
            </Text>
          )}
        </div>
        {data.status === 'posted' && can(organisation, 'inventory', 'post') && (
          <Button
            variant="subtle"
            color="red"
            onClick={() => {
              voidAdjustment.reset()
              setVoiding(true)
            }}
          >
            Void
          </Button>
        )}
      </Group>

      <Table.ScrollContainer minWidth={520}>
        <Table verticalSpacing="sm" maw={720}>
          <Table.Thead>
            <Table.Tr>
              <Table.Th>Item</Table.Th>
              <Table.Th ta="right">Change</Table.Th>
              <Table.Th ta="right">Value</Table.Th>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {data.lines.map((line) => (
              <Table.Tr key={line.id}>
                <Table.Td>
                  <Anchor component={Link} to={`/inventory/items/${line.item_id}`}>
                    {line.item_code} {line.item_name}
                  </Anchor>
                </Table.Td>
                <Table.Td ta="right">
                  {Number(line.quantity) > 0 ? '+' : ''}
                  {formatQuantity(line.quantity)}
                </Table.Td>
                <Table.Td ta="right">{money(line.value)}</Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
          <Table.Tfoot>
            <Table.Tr>
              <Table.Th colSpan={2}>Total</Table.Th>
              <Table.Th ta="right">{money(data.value)}</Table.Th>
            </Table.Tr>
          </Table.Tfoot>
        </Table>
      </Table.ScrollContainer>

      <VoidDialog
        opened={voiding}
        onClose={() => setVoiding(false)}
        title={`Void stock adjustment ${label}`}
        pending={voidAdjustment.isPending}
        error={voidAdjustment.error}
        onConfirm={(entryDate) => voidAdjustment.mutate(entryDate)}
      >
        Voiding moves the stock back and reverses the journal entry. Stock that was added
        can be taken back only while none of it has been sold or moved.
      </VoidDialog>
    </Stack>
  )
}
