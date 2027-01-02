import { Anchor, Badge, Button, Group, Loader, Pagination, Stack, Table, Text, Title } from '@mantine/core'
import { keepPreviousData, useMutation, useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useParams } from 'react-router'

import { apiFetch } from '../../api/client.ts'
import type { Page, Transfer, TransferSummary } from '../../api/inventory-types.ts'
import { can } from '../../api/types.ts'
import { FormError } from '../../components/FormError.tsx'
import { VoidDialog } from '../../components/VoidDialog.tsx'
import { formatDate } from '../../utils/dates.ts'
import { formatMoney } from '../../utils/money.ts'
import { documentLabel } from '../../utils/numbering.ts'
import { useOrganisation } from '../auth/auth-context.ts'
import { formatQuantity, useInventoryKey, useRefreshInventory } from './inventory-api.ts'

const PAGE_SIZE = 25

export function TransferListPage() {
  const organisation = useOrganisation()
  const key = useInventoryKey()
  const [page, setPage] = useState(1)
  const transfers = useQuery({
    queryKey: key('transfers', page),
    queryFn: () =>
      apiFetch<Page<TransferSummary>>(
        `/inventory/transfers?limit=${PAGE_SIZE}&offset=${(page - 1) * PAGE_SIZE}`,
      ),
    placeholderData: keepPreviousData,
  })
  const pages = Math.ceil((transfers.data?.total ?? 0) / PAGE_SIZE)

  return (
    <>
      <Group justify="space-between">
        <Text c="dimmed" maw={560}>
          Stock moved from one warehouse to another. It keeps its cost, and nothing is
          posted to the ledger.
        </Text>
        {can(organisation, 'inventory', 'post') && (
          <Button component={Link} to="/inventory/transfers/new">
            New transfer
          </Button>
        )}
      </Group>

      <FormError error={transfers.error} />
      {transfers.isPending && <Loader aria-label="Loading transfers" />}
      {transfers.data?.items.length === 0 && <Text c="dimmed">No transfers yet.</Text>}
      {transfers.data && transfers.data.items.length > 0 && (
        <Table.ScrollContainer minWidth={680}>
          <Table verticalSpacing="sm" highlightOnHover>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Transfer</Table.Th>
                <Table.Th>Date</Table.Th>
                <Table.Th>From</Table.Th>
                <Table.Th>To</Table.Th>
                <Table.Th ta="right">Value</Table.Th>
                <Table.Th />
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {transfers.data.items.map((transfer) => (
                <Table.Tr key={transfer.id}>
                  <Table.Td>
                    <Anchor component={Link} to={`/inventory/transfers/${transfer.id}`}>
                      {documentLabel('stock_transfer', transfer.number)}
                    </Anchor>
                  </Table.Td>
                  <Table.Td>{formatDate(transfer.transfer_date)}</Table.Td>
                  <Table.Td>{transfer.from_warehouse_name}</Table.Td>
                  <Table.Td>{transfer.to_warehouse_name}</Table.Td>
                  <Table.Td ta="right">
                    {formatMoney(transfer.value, organisation.base_currency)}
                  </Table.Td>
                  <Table.Td>
                    {transfer.status === 'void' && (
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

export function TransferPage() {
  const { transferId } = useParams()
  const organisation = useOrganisation()
  const key = useInventoryKey()
  const refresh = useRefreshInventory()
  const path = `/inventory/transfers/${transferId}`
  const [voiding, setVoiding] = useState(false)

  const transfer = useQuery({
    queryKey: key('transfer', transferId),
    queryFn: () => apiFetch<Transfer>(path),
  })
  const voidTransfer = useMutation({
    mutationFn: (entryDate: string) =>
      apiFetch<Transfer>(`${path}/void`, { method: 'POST', body: { entry_date: entryDate } }),
    onSuccess: async () => {
      setVoiding(false)
      await refresh()
    },
  })

  if (transfer.isPending) return <Loader aria-label="Loading transfer" />
  if (transfer.error) return <FormError error={transfer.error} />
  const data = transfer.data
  const money = (value: string) => formatMoney(value, organisation.base_currency)
  const label = documentLabel('stock_transfer', data.number)

  return (
    <Stack>
      <Group justify="space-between" align="flex-start">
        <div>
          <Group gap="sm">
            <Title order={3}>Stock transfer {label}</Title>
            {data.status === 'void' && (
              <Badge color="red" variant="light">
                void
              </Badge>
            )}
          </Group>
          <Text>
            {formatDate(data.transfer_date)} · from {data.from_warehouse_name} to{' '}
            {data.to_warehouse_name}
          </Text>
          {data.notes && <Text c="dimmed">{data.notes}</Text>}
        </div>
        {data.status === 'posted' && can(organisation, 'inventory', 'post') && (
          <Button
            variant="subtle"
            color="red"
            onClick={() => {
              voidTransfer.reset()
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
              <Table.Th ta="right">Quantity</Table.Th>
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
                <Table.Td ta="right">{formatQuantity(line.quantity)}</Table.Td>
                <Table.Td ta="right">{money(line.value)}</Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      </Table.ScrollContainer>

      <VoidDialog
        opened={voiding}
        onClose={() => setVoiding(false)}
        title={`Void stock transfer ${label}`}
        pending={voidTransfer.isPending}
        error={voidTransfer.error}
        onConfirm={(entryDate) => voidTransfer.mutate(entryDate)}
      >
        Voiding moves the stock back to {data.from_warehouse_name}. That is possible only
        while none of it has been sold or moved on from {data.to_warehouse_name}.
      </VoidDialog>
    </Stack>
  )
}
