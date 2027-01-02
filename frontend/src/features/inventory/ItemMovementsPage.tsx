import { Anchor, Group, Loader, NativeSelect, Pagination, Stack, Table, Text, Title } from '@mantine/core'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useParams } from 'react-router'

import { apiFetch } from '../../api/client.ts'
import type { Movement, MovementPage } from '../../api/inventory-types.ts'
import { FormError } from '../../components/FormError.tsx'
import { formatDate } from '../../utils/dates.ts'
import { formatMoney } from '../../utils/money.ts'
import { useOrganisation } from '../auth/auth-context.ts'
import { useItems } from '../items/items-api.ts'
import {
  formatQuantity,
  useInventoryKey,
  useWarehouses,
  warehouseOptions,
} from './inventory-api.ts'

const PAGE_SIZE = 50

/** Where the document behind a movement can be opened. */
function sourcePath(movement: Movement): string | null {
  const paths: Record<string, string> = {
    invoice: '/sales/invoices',
    bill: '/purchases/bills',
    stock_adjustment: '/inventory/adjustments',
    stock_transfer: '/inventory/transfers',
  }
  const path = paths[movement.source_type]
  return path ? `${path}/${movement.source_id}` : null
}

/** Everything that happened to the stock of one item, the newest first. */
export function ItemMovementsPage() {
  const { itemId } = useParams()
  const organisation = useOrganisation()
  const key = useInventoryKey()
  const items = useItems()
  const warehouses = useWarehouses()
  const [warehouseId, setWarehouseId] = useState('')
  const [page, setPage] = useState(1)
  const query = new URLSearchParams({
    limit: String(PAGE_SIZE),
    offset: String((page - 1) * PAGE_SIZE),
    ...(warehouseId ? { warehouse_id: warehouseId } : {}),
  })
  const movements = useQuery({
    queryKey: key('movements', itemId, query.toString()),
    queryFn: () => apiFetch<MovementPage>(`/inventory/items/${itemId}/movements?${query}`),
    placeholderData: keepPreviousData,
  })
  const item = items.data?.find((candidate) => String(candidate.id) === itemId)
  const money = (value: string) => formatMoney(value, organisation.base_currency)
  const warehouseName = (id: number) => warehouses.data?.find((w) => w.id === id)?.name ?? ''
  const pages = Math.ceil((movements.data?.total ?? 0) / PAGE_SIZE)

  return (
    <Stack>
      <div>
        <Title order={3}>{item ? `${item.code} ${item.name}` : 'Stock movements'}</Title>
        <Text c="dimmed">
          Each time stock came in or went out, with what was on hand afterwards.
        </Text>
      </div>
      <Group>
        <NativeSelect
          label="Warehouse"
          data={warehouseOptions(warehouses.data ?? [], warehouseId, 'All warehouses')}
          value={warehouseId}
          onChange={(event) => {
            setWarehouseId(event.currentTarget.value)
            setPage(1)
          }}
        />
      </Group>
      <FormError error={movements.error ?? items.error} />
      {movements.isPending && <Loader aria-label="Loading movements" />}
      {movements.data?.items.length === 0 && <Text c="dimmed">Nothing has moved yet.</Text>}
      {movements.data && movements.data.items.length > 0 && (
        <Table.ScrollContainer minWidth={760}>
          <Table verticalSpacing="sm">
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Date</Table.Th>
                <Table.Th>What happened</Table.Th>
                <Table.Th>Warehouse</Table.Th>
                <Table.Th ta="right">Quantity</Table.Th>
                <Table.Th ta="right">Value</Table.Th>
                <Table.Th ta="right">In stock after</Table.Th>
                <Table.Th ta="right">Worth after</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {movements.data.items.map((movement) => {
                const path = sourcePath(movement)
                const label = movement.description ?? movement.source_type
                return (
                  <Table.Tr key={movement.id}>
                    <Table.Td>{formatDate(movement.movement_date)}</Table.Td>
                    <Table.Td>
                      {path ? (
                        <Anchor component={Link} to={path}>
                          {label}
                        </Anchor>
                      ) : (
                        label
                      )}
                    </Table.Td>
                    <Table.Td>{warehouseName(movement.warehouse_id)}</Table.Td>
                    <Table.Td ta="right">{formatQuantity(movement.quantity)}</Table.Td>
                    <Table.Td ta="right">{money(movement.value)}</Table.Td>
                    <Table.Td ta="right">{formatQuantity(movement.balance_quantity)}</Table.Td>
                    <Table.Td ta="right">{money(movement.balance_value)}</Table.Td>
                  </Table.Tr>
                )
              })}
            </Table.Tbody>
          </Table>
        </Table.ScrollContainer>
      )}
      {pages > 1 && <Pagination total={pages} value={page} onChange={setPage} />}
    </Stack>
  )
}
