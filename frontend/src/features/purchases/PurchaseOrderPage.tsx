import { Anchor, Badge, Button, Group, Loader, Stack, Table, Text, Title } from '@mantine/core'
import { useMutation, useQuery } from '@tanstack/react-query'
import { Link, useNavigate, useParams } from 'react-router'

import { apiFetch } from '../../api/client.ts'
import type { PurchaseOrder } from '../../api/purchase-order-types.ts'
import type { Bill } from '../../api/purchases-types.ts'
import { roleAtLeast } from '../../api/types.ts'
import { FormError } from '../../components/FormError.tsx'
import { ReportActions } from '../../components/ReportActions.tsx'
import { formatDate } from '../../utils/dates.ts'
import { fromUnits, toUnits } from '../../utils/decimal.ts'
import { formatMoney } from '../../utils/money.ts'
import { useOrganisation } from '../auth/auth-context.ts'
import { useAccounts } from '../ledger/ledger-api.ts'
import { percentLabel } from '../sales/sales-api.ts'
import { ORDER_COLORS, orderLabel } from './orders.ts'
import { usePurchasesKey, useRefreshPurchases } from './purchases-api.ts'

export function PurchaseOrderPage() {
  const { orderId } = useParams()
  const organisation = useOrganisation()
  const navigate = useNavigate()
  const key = usePurchasesKey()
  const refresh = useRefreshPurchases()
  const accounts = useAccounts()
  const path = `/purchases/orders/${orderId}`
  const isClerk = roleAtLeast(organisation.role, 'clerk')
  const isAccountant = roleAtLeast(organisation.role, 'accountant')

  const order = useQuery({
    queryKey: key('order', orderId),
    queryFn: () => apiFetch<PurchaseOrder>(path),
  })
  const act = useMutation({
    mutationFn: (action: 'approve' | 'cancel') =>
      apiFetch<PurchaseOrder>(`${path}/${action}`, { method: 'POST' }),
    onSuccess: refresh,
  })
  const bill = useMutation({
    mutationFn: () => apiFetch<Bill>(`${path}/bill`, { method: 'POST' }),
    onSuccess: async (created) => {
      await refresh()
      await navigate(`/purchases/bills/${created.id}/edit`)
    },
  })
  const remove = useMutation({
    mutationFn: () => apiFetch(path, { method: 'DELETE' }),
    onSuccess: async () => {
      await navigate('/purchases/orders')
      await refresh()
    },
  })

  if (order.isPending) return <Loader aria-label="Loading purchase order" />
  if (order.error) return <FormError error={order.error} />
  const data = order.data
  const money = (value: string) => formatMoney(value, organisation.base_currency)
  const accountName = (id: number) => {
    const account = accounts.data?.find((a) => a.id === id)
    return account ? `${account.code} ${account.name}` : ''
  }

  return (
    <Stack>
      <Group justify="space-between" align="flex-start">
        <div>
          <Group gap="sm">
            <Title order={3}>
              {data.status === 'draft' ? 'Draft purchase order' : `Purchase order ${orderLabel(data)}`}
            </Title>
            <Badge color={ORDER_COLORS[data.status]} variant="light">
              {data.status}
            </Badge>
          </Group>
          <Text>
            {data.vendor_name} · {formatDate(data.order_date)}
            {data.expected_date && ` · expected ${formatDate(data.expected_date)}`}
          </Text>
          <Text c="dimmed">From {organisation.name}</Text>
          {data.reference && <Text c="dimmed">Reference: {data.reference}</Text>}
          {data.bill_id !== null && (
            <Text c="dimmed">
              Turned into{' '}
              <Anchor component={Link} to={`/purchases/bills/${data.bill_id}`}>
                a bill
              </Anchor>
              .
            </Text>
          )}
        </div>
        <Group className="no-print">
          {data.status === 'draft' && isClerk && (
            <>
              <Button variant="default" component={Link} to={`/purchases/orders/${data.id}/edit`}>
                Edit
              </Button>
              <Button
                variant="subtle"
                color="red"
                loading={remove.isPending}
                onClick={() => remove.mutate()}
              >
                Delete
              </Button>
            </>
          )}
          {data.status === 'draft' && isAccountant && (
            <Button loading={act.isPending} onClick={() => act.mutate('approve')}>
              Approve
            </Button>
          )}
          {data.status === 'approved' && isAccountant && (
            <Button
              variant="subtle"
              color="red"
              loading={act.isPending}
              onClick={() => act.mutate('cancel')}
            >
              Cancel order
            </Button>
          )}
          {data.status === 'approved' && isClerk && (
            <Button loading={bill.isPending} onClick={() => bill.mutate()}>
              Turn into a bill
            </Button>
          )}
        </Group>
      </Group>
      {data.status !== 'draft' && <ReportActions />}

      <FormError error={act.error ?? bill.error ?? remove.error} />

      <Table.ScrollContainer minWidth={680}>
        <Table verticalSpacing="sm">
          <Table.Thead>
            <Table.Tr>
              <Table.Th>Description</Table.Th>
              <Table.Th className="no-print">Account</Table.Th>
              <Table.Th ta="right">Quantity</Table.Th>
              <Table.Th ta="right">Unit price</Table.Th>
              <Table.Th ta="right">Tax</Table.Th>
              <Table.Th ta="right">Amount</Table.Th>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {data.lines.map((line) => (
              <Table.Tr key={line.id}>
                <Table.Td>{line.description}</Table.Td>
                <Table.Td className="no-print">{accountName(line.account_id)}</Table.Td>
                <Table.Td ta="right">
                  {fromUnits(toUnits(line.quantity)).replace(/\.00$/, '')}
                </Table.Td>
                <Table.Td ta="right">{money(line.unit_price)}</Table.Td>
                <Table.Td ta="right">
                  {line.tax_rate_id === null ? '' : percentLabel(line.tax_percent)}
                </Table.Td>
                <Table.Td ta="right">{money(line.amount)}</Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      </Table.ScrollContainer>
      <Group justify="flex-end">
        <Table w={280} withRowBorders={false} verticalSpacing={4} aria-label="Order totals">
          <Table.Tbody>
            <Table.Tr>
              <Table.Td>Subtotal</Table.Td>
              <Table.Td ta="right">{money(data.subtotal)}</Table.Td>
            </Table.Tr>
            <Table.Tr>
              <Table.Td>Tax</Table.Td>
              <Table.Td ta="right">{money(data.tax_total)}</Table.Td>
            </Table.Tr>
            <Table.Tr>
              <Table.Th>Total</Table.Th>
              <Table.Th ta="right">{money(data.total)}</Table.Th>
            </Table.Tr>
          </Table.Tbody>
        </Table>
      </Group>

      {data.notes && (
        <div>
          <Text fw={600}>Notes</Text>
          <Text style={{ whiteSpace: 'pre-wrap' }}>{data.notes}</Text>
        </div>
      )}
    </Stack>
  )
}
