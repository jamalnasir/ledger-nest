import { Anchor, Badge, Button, Group, Loader, Pagination, Table, Text } from '@mantine/core'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router'

import { apiFetch } from '../../api/client.ts'
import type { PaymentPage } from '../../api/sales-types.ts'
import { can } from '../../api/types.ts'
import { FormError } from '../../components/FormError.tsx'
import { formatDate } from '../../utils/dates.ts'
import { formatMoney } from '../../utils/money.ts'
import { useOrganisation } from '../auth/auth-context.ts'
import { paymentLabel, useSalesKey } from './sales-api.ts'

const PAGE_SIZE = 25

export function PaymentListPage() {
  const organisation = useOrganisation()
  const key = useSalesKey()
  const [page, setPage] = useState(1)

  const payments = useQuery({
    queryKey: key('payments', page),
    queryFn: () =>
      apiFetch<PaymentPage>(
        `/sales/payments?limit=${PAGE_SIZE}&offset=${(page - 1) * PAGE_SIZE}`,
      ),
    placeholderData: keepPreviousData,
  })
  const pages = Math.ceil((payments.data?.total ?? 0) / PAGE_SIZE)

  return (
    <>
      <Group justify="space-between">
        <Text c="dimmed">Money received from customers, each against one or more invoices.</Text>
        {can(organisation, 'sales', 'post') && (
          <Button component={Link} to="/sales/payments/new">
            Record payment
          </Button>
        )}
      </Group>

      <FormError error={payments.error} />
      {payments.isPending && <Loader aria-label="Loading payments" />}
      {payments.data?.items.length === 0 && <Text c="dimmed">No payments yet.</Text>}
      {payments.data && payments.data.items.length > 0 && (
        <Table.ScrollContainer minWidth={720}>
          <Table verticalSpacing="sm" highlightOnHover>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Payment</Table.Th>
                <Table.Th>Customer</Table.Th>
                <Table.Th>Date</Table.Th>
                <Table.Th>Reference</Table.Th>
                <Table.Th ta="right">Amount</Table.Th>
                <Table.Th ta="right">On account</Table.Th>
                <Table.Th>Status</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {payments.data.items.map((payment) => (
                <Table.Tr key={payment.id}>
                  <Table.Td>
                    <Anchor component={Link} to={`/sales/payments/${payment.id}`}>
                      {paymentLabel(payment)}
                    </Anchor>
                  </Table.Td>
                  <Table.Td>{payment.customer_name}</Table.Td>
                  <Table.Td>{formatDate(payment.payment_date)}</Table.Td>
                  <Table.Td>{payment.reference}</Table.Td>
                  <Table.Td ta="right">
                    {formatMoney(payment.amount, payment.currency ?? organisation.base_currency)}
                  </Table.Td>
                  <Table.Td ta="right">
                    {Number(payment.unallocated) > 0
                      ? formatMoney(payment.unallocated, payment.currency ?? organisation.base_currency)
                      : ''}
                  </Table.Td>
                  <Table.Td>
                    <Badge color={payment.status === 'posted' ? 'green' : 'red'} variant="light">
                      {payment.status === 'posted' ? 'received' : 'void'}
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
