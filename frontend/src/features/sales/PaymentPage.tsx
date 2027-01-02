import { Anchor, Badge, Button, Group, Loader, Stack, Table, Text, Title } from '@mantine/core'
import { useMutation, useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useParams } from 'react-router'

import { apiFetch } from '../../api/client.ts'
import type { Payment } from '../../api/sales-types.ts'
import { can } from '../../api/types.ts'
import { FormError } from '../../components/FormError.tsx'
import { formatDate } from '../../utils/dates.ts'
import { formatMoney } from '../../utils/money.ts'
import { useOrganisation } from '../auth/auth-context.ts'
import { toUnits } from '../../utils/decimal.ts'
import { ApplyCreditPanel } from './ApplyCreditPanel.tsx'
import { invoiceLabel, paymentLabel, useRefreshSales, useSalesKey } from './sales-api.ts'
import { VoidDialog } from '../../components/VoidDialog.tsx'

export function PaymentPage() {
  const { paymentId } = useParams()
  const organisation = useOrganisation()
  const key = useSalesKey()
  const refresh = useRefreshSales()
  const path = `/sales/payments/${paymentId}`
  const [voiding, setVoiding] = useState(false)

  const payment = useQuery({
    queryKey: key('payment', paymentId),
    queryFn: () => apiFetch<Payment>(path),
  })
  const voidPayment = useMutation({
    mutationFn: (entryDate: string) =>
      apiFetch<Payment>(`${path}/void`, { method: 'POST', body: { entry_date: entryDate } }),
    onSuccess: async () => {
      setVoiding(false)
      await refresh()
    },
  })

  const unapply = useMutation({
    mutationFn: (invoiceId: number) =>
      apiFetch(`${path}/unapply`, { method: 'POST', body: { invoice_id: invoiceId } }),
    onSuccess: refresh,
  })

  if (payment.isPending) return <Loader aria-label="Loading payment" />
  if (payment.error) return <FormError error={payment.error} />
  const data = payment.data
  const money = (value: string) => formatMoney(value, data.currency ?? organisation.base_currency)
  const label = paymentLabel(data)
  const isAccountant = can(organisation, 'sales', 'post')
  const unallocated = toUnits(data.unallocated) > 0n

  return (
    <Stack>
      <Group justify="space-between" align="flex-start">
        <div>
          <Group gap="sm">
            <Title order={3}>Payment {label}</Title>
            <Badge color={data.status === 'posted' ? 'green' : 'red'} variant="light">
              {data.status === 'posted' ? 'received' : 'void'}
            </Badge>
          </Group>
          <Text>
            {money(data.amount)} from{' '}
            <Anchor component={Link} to={`/sales?customer=${data.customer_id}`}>
              {data.customer_name}
            </Anchor>{' '}
            on {formatDate(data.payment_date)}, into {data.deposit_account_name}
          </Text>
          {data.reference && <Text c="dimmed">Reference: {data.reference}</Text>}
          {data.journal_entry_id !== null && (
            <Text c="dimmed">
              Recorded in the ledger as{' '}
              <Anchor component={Link} to={`/ledger/entries/${data.journal_entry_id}`}>
                a journal entry
              </Anchor>
              {data.status === 'void' && ', which has been reversed'}.
            </Text>
          )}
        </div>
        {data.status === 'posted' && isAccountant && (
          <Button variant="default" onClick={() => setVoiding(true)}>
            Void
          </Button>
        )}
      </Group>

      <FormError error={unapply.error} />
      {data.allocations.length === 0 && (
        <Text c="dimmed">This payment is not against any invoice.</Text>
      )}
      <Table verticalSpacing="sm" maw={560} display={data.allocations.length === 0 ? 'none' : undefined}>
        <Table.Thead>
          <Table.Tr>
            <Table.Th>Invoice</Table.Th>
            <Table.Th ta="right">{data.status === 'posted' ? 'Paid' : 'Was paid'}</Table.Th>
            <Table.Th />
          </Table.Tr>
        </Table.Thead>
        <Table.Tbody>
          {data.allocations.map((allocation) => (
            <Table.Tr key={allocation.invoice_id}>
              <Table.Td>
                <Anchor component={Link} to={`/sales/invoices/${allocation.invoice_id}`}>
                  {invoiceLabel({ number: allocation.invoice_number })}
                </Anchor>
              </Table.Td>
              <Table.Td ta="right">{money(allocation.amount)}</Table.Td>
              <Table.Td ta="right">
                {data.status === 'posted' && isAccountant && (
                  <Button
                    variant="subtle"
                    size="compact-sm"
                    loading={unapply.isPending}
                    onClick={() => unapply.mutate(allocation.invoice_id)}
                  >
                    Remove
                  </Button>
                )}
              </Table.Td>
            </Table.Tr>
          ))}
        </Table.Tbody>
      </Table>

      {data.status === 'posted' && unallocated && (
        <Text>
          <b>{money(data.unallocated)}</b> of this payment is not against any invoice. It is
          credit on the customer’s account.
        </Text>
      )}
      {data.status === 'posted' && unallocated && isAccountant && (
        <ApplyCreditPanel
          customerId={data.customer_id}
          available={data.unallocated}
          applyPath={`${path}/apply`}
          currency={data.currency}
        />
      )}

      {data.notes && (
        <div>
          <Text fw={600}>Notes</Text>
          <Text style={{ whiteSpace: 'pre-wrap' }}>{data.notes}</Text>
        </div>
      )}

      <VoidDialog
        opened={voiding}
        onClose={() => setVoiding(false)}
        title={`Void payment ${label}`}
        pending={voidPayment.isPending}
        error={voidPayment.error}
        onConfirm={(entryDate) => voidPayment.mutate(entryDate)}
      >
        The payment stays on record as void, its journal entry is reversed, and the invoices it
        paid are owed again. This cannot be undone.
      </VoidDialog>
    </Stack>
  )
}
