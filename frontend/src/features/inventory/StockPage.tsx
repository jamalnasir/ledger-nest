import { Alert, Anchor, Badge, Group, Loader, NativeSelect, Table, Text, TextInput } from '@mantine/core'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router'

import { apiFetch } from '../../api/client.ts'
import type { StockReport } from '../../api/inventory-types.ts'
import { FormError } from '../../components/FormError.tsx'
import { todayIso } from '../../utils/dates.ts'
import { formatMoney } from '../../utils/money.ts'
import { useOrganisation } from '../auth/auth-context.ts'
import {
  formatQuantity,
  useInventoryKey,
  useWarehouses,
  warehouseOptions,
} from './inventory-api.ts'

/** What there is of each stock item and what it is worth, now or on an earlier day. */
export function StockPage() {
  const organisation = useOrganisation()
  const key = useInventoryKey()
  const warehouses = useWarehouses()
  const [warehouseId, setWarehouseId] = useState('')
  const [asOf, setAsOf] = useState('')
  const today = todayIso()
  const query = new URLSearchParams({
    ...(warehouseId ? { warehouse_id: warehouseId } : {}),
    ...(asOf && asOf !== today ? { as_of: asOf } : {}),
  })
  const stock = useQuery({
    queryKey: key('stock', query.toString()),
    queryFn: () => apiFetch<StockReport>(`/inventory/stock?${query}`),
    placeholderData: keepPreviousData,
  })
  const money = (value: string) => formatMoney(value, organisation.base_currency)
  const data = stock.data
  const differs =
    data?.ledger_value != null && Number(data.ledger_value) !== Number(data.total_value)

  return (
    <>
      <Group align="flex-end">
        <NativeSelect
          label="Warehouse"
          data={warehouseOptions(warehouses.data ?? [], warehouseId, 'All warehouses')}
          value={warehouseId}
          onChange={(event) => setWarehouseId(event.currentTarget.value)}
        />
        <TextInput
          label="On"
          type="date"
          max={today}
          value={asOf || today}
          onChange={(event) => setAsOf(event.currentTarget.value)}
        />
      </Group>

      <FormError error={stock.error ?? warehouses.error} />
      {stock.isPending && <Loader aria-label="Loading stock" />}
      {data?.rows.length === 0 && (
        <Text c="dimmed">
          No stock items yet. Under Products and services, make a product and switch on
          “Track stock”. A bill for it then adds to stock, and an invoice takes from it.
        </Text>
      )}
      {differs && data && (
        <Alert color="yellow" title="The ledger and the stock differ">
          Stock is worth {money(data.total_value)}, but the inventory account holds{' '}
          {money(data.ledger_value ?? '0')}. A journal entry was probably posted straight
          to the inventory account. Use a stock adjustment to change stock instead.
        </Alert>
      )}
      {data && data.rows.length > 0 && (
        <Table.ScrollContainer minWidth={680}>
          <Table verticalSpacing="sm" highlightOnHover>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Item</Table.Th>
                <Table.Th>Name</Table.Th>
                <Table.Th ta="right">In stock</Table.Th>
                <Table.Th ta="right">Average cost</Table.Th>
                <Table.Th ta="right">Value</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {data.rows.map((row) => (
                <Table.Tr key={row.item_id}>
                  <Table.Td>
                    <Anchor component={Link} to={`/inventory/items/${row.item_id}`}>
                      {row.code}
                    </Anchor>
                  </Table.Td>
                  <Table.Td>
                    <Group gap="xs">
                      {row.name}
                      {row.is_low && (
                        <Badge color="orange" variant="light">
                          low
                        </Badge>
                      )}
                    </Group>
                  </Table.Td>
                  <Table.Td ta="right">
                    {formatQuantity(row.quantity)} {row.unit}
                  </Table.Td>
                  <Table.Td ta="right">{money(row.average_cost)}</Table.Td>
                  <Table.Td ta="right">{money(row.value)}</Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
            <Table.Tfoot>
              <Table.Tr>
                <Table.Th colSpan={4}>Total</Table.Th>
                <Table.Th ta="right">{money(data.total_value)}</Table.Th>
              </Table.Tr>
            </Table.Tfoot>
          </Table>
        </Table.ScrollContainer>
      )}
    </>
  )
}
