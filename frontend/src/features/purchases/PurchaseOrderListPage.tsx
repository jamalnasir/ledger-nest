import { Anchor, Badge, Button, Group, Loader, Pagination, Table, Text } from '@mantine/core'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router'

import { apiFetch } from '../../api/client.ts'
import type { PurchaseOrderPage } from '../../api/purchase-order-types.ts'
import { roleAtLeast } from '../../api/types.ts'
import { FormError } from '../../components/FormError.tsx'
import { formatDate } from '../../utils/dates.ts'
import { formatMoney } from '../../utils/money.ts'
import { useOrganisation } from '../auth/auth-context.ts'
import { ORDER_COLORS, orderLabel } from './orders.ts'
import { usePurchasesKey } from './purchases-api.ts'

const PAGE_SIZE = 25

export function PurchaseOrderListPage() {
  const organisation = useOrganisation()
  const key = usePurchasesKey()
  const [page, setPage] = useState(1)
  const orders = useQuery({
    queryKey: key('orders', page),
    queryFn: () =>
      apiFetch<PurchaseOrderPage>(
        `/purchases/orders?limit=${PAGE_SIZE}&offset=${(page - 1) * PAGE_SIZE}`,
      ),
    placeholderData: keepPreviousData,
  })
  const pages = Math.ceil((orders.data?.total ?? 0) / PAGE_SIZE)

  return (
    <>
      <Group justify="space-between">
        <Text c="dimmed" maw={560}>
          What you have ordered from vendors. An order records nothing in the books; when the
          vendor's bill arrives, turn the order into a bill.
        </Text>
        {roleAtLeast(organisation.role, 'clerk') && (
          <Button component={Link} to="/purchases/orders/new">
            New purchase order
          </Button>
        )}
      </Group>

      <FormError error={orders.error} />
      {orders.isPending && <Loader aria-label="Loading purchase orders" />}
      {orders.data?.items.length === 0 && <Text c="dimmed">No purchase orders yet.</Text>}
      {orders.data && orders.data.items.length > 0 && (
        <Table.ScrollContainer minWidth={640}>
          <Table verticalSpacing="sm" highlightOnHover>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Order</Table.Th>
                <Table.Th>Vendor</Table.Th>
                <Table.Th>Date</Table.Th>
                <Table.Th>Expected</Table.Th>
                <Table.Th ta="right">Total</Table.Th>
                <Table.Th>Status</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {orders.data.items.map((order) => (
                <Table.Tr key={order.id}>
                  <Table.Td>
                    <Anchor component={Link} to={`/purchases/orders/${order.id}`}>
                      {orderLabel(order)}
                    </Anchor>
                  </Table.Td>
                  <Table.Td>{order.vendor_name}</Table.Td>
                  <Table.Td>{formatDate(order.order_date)}</Table.Td>
                  <Table.Td>{order.expected_date ? formatDate(order.expected_date) : ''}</Table.Td>
                  <Table.Td ta="right">
                    {formatMoney(order.total, organisation.base_currency)}
                  </Table.Td>
                  <Table.Td>
                    <Badge color={ORDER_COLORS[order.status]} variant="light">
                      {order.status}
                    </Badge>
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
