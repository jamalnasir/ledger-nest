import {
  Anchor,
  Badge,
  Button,
  Group,
  Loader,
  Modal,
  Stack,
  Table,
  Text,
  Title,
} from '@mantine/core'
import { useMutation, useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router'

import { apiFetch } from '../../api/client.ts'
import type { Bill } from '../../api/purchases-types.ts'
import { can } from '../../api/types.ts'
import { ApprovalBar } from '../../components/ApprovalBar.tsx'
import { FormError } from '../../components/FormError.tsx'
import { formatDate } from '../../utils/dates.ts'
import { fromUnits, toUnits } from '../../utils/decimal.ts'
import { formatMoney } from '../../utils/money.ts'
import { useOrganisation } from '../auth/auth-context.ts'
import { useAccounts } from '../ledger/ledger-api.ts'
import { ApplyCreditPanel } from './ApplyCreditPanel.tsx'
import {
  billLabel,
  billState,
  kindName,
  paymentLabel,
  useRefreshPurchases,
  usePurchasesKey,
} from './purchases-api.ts'
import { percentLabel } from '../sales/sales-api.ts'
import { VoidDialog } from '../../components/VoidDialog.tsx'

export function BillPage() {
  const { billId } = useParams()
  const organisation = useOrganisation()
  const navigate = useNavigate()
  const key = usePurchasesKey()
  const refresh = useRefreshPurchases()
  const accounts = useAccounts()
  const path = `/purchases/bills/${billId}`
  const isClerk = can(organisation, 'purchases', 'draft')
  const isAccountant = can(organisation, 'purchases', 'post')
  const [dialog, setDialog] = useState<'void' | 'delete' | null>(null)

  const bill = useQuery({
    queryKey: key('bill', billId),
    queryFn: () => apiFetch<Bill>(path),
  })
  const post = useMutation({
    mutationFn: () => apiFetch<Bill>(`${path}/post`, { method: 'POST' }),
    onSuccess: refresh,
  })
  const voidBill = useMutation({
    mutationFn: (entryDate: string) =>
      apiFetch<Bill>(`${path}/void`, { method: 'POST', body: { entry_date: entryDate } }),
    onSuccess: async () => {
      setDialog(null)
      await refresh()
    },
  })
  // A vendor credit is taken off a bill through the vendor credit's own address.
  const unapply = useMutation({
    mutationFn: ({ from, bill }: { from: number; bill: number }) =>
      apiFetch(`/purchases/bills/${from}/unapply`, { method: 'POST', body: { bill_id: bill } }),
    onSuccess: refresh,
  })
  const remove = useMutation({
    mutationFn: () => apiFetch(path, { method: 'DELETE' }),
    onSuccess: async () => {
      await navigate('/purchases')
      await refresh()
    },
  })

  if (bill.isPending) return <Loader aria-label="Loading bill" />
  if (bill.error) return <FormError error={bill.error} />
  const data = bill.data
  const money = (value: string) => formatMoney(value, data.currency ?? organisation.base_currency)
  const state = billState(data)
  const label = billLabel(data)
  const noun = kindName(data.kind)
  const isCredit = data.kind === 'vendor_credit'
  const owed = toUnits(data.balance) > 0n
  // Nothing paid and no credit applied, so the document can still be voided.
  const untouched = toUnits(data.amount_paid) === 0n && toUnits(data.amount_credited) === 0n
  const removeCredit = (billId: number) =>
    unapply.mutate(isCredit ? { from: data.id, bill: billId } : { from: billId, bill: data.id })
  const accountName = (id: number) => {
    const account = accounts.data?.find((a) => a.id === id)
    return account ? `${account.code} ${account.name}` : ''
  }
  const quantity = (value: string) => fromUnits(toUnits(value)).replace(/\.00$/, '')

  return (
    <Stack>
      <Group justify="space-between" align="flex-start">
        <div>
          <Group gap="sm">
            <Title order={3}>
              {data.status === 'draft' ? `Draft ${noun}` : `${isCredit ? 'Vendor credit' : 'Bill'} ${label}`}
            </Title>
            <Badge color={state.color} variant="light">
              {state.label}
            </Badge>
          </Group>
          <Text>
            <Anchor component={Link} to={`/purchases?vendor=${data.vendor_id}`}>
              {data.vendor_name}
            </Anchor>{' '}
            · {formatDate(data.bill_date)}
            {!isCredit && ` · due ${formatDate(data.due_date)}`}
          </Text>
          {data.reference && <Text c="dimmed">Vendor reference: {data.reference}</Text>}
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
        <Group>
          {data.status === 'draft' && isClerk && (
            <>
              <Button variant="default" component={Link} to={`/purchases/bills/${data.id}/edit`}>
                Edit
              </Button>
              <Button variant="subtle" color="red" onClick={() => setDialog('delete')}>
                Delete
              </Button>
            </>
          )}
          {data.status === 'draft' && isAccountant && (
            <Button loading={post.isPending} onClick={() => post.mutate()}>
              Post {noun}
            </Button>
          )}
          {data.status === 'posted' && isAccountant && untouched && (
            <Button variant="default" onClick={() => setDialog('void')}>
              Void
            </Button>
          )}
          {data.status === 'posted' && isAccountant && owed && !isCredit && (
            <Button
              component={Link}
              to={`/purchases/payments/new?vendor=${data.vendor_id}&bill=${data.id}`}
            >
              Record payment
            </Button>
          )}
        </Group>
      </Group>

      <FormError error={post.error ?? unapply.error} />
      {data.status === 'draft' && <ApprovalBar kind={data.kind} documentId={data.id} />}

      <Table.ScrollContainer minWidth={680}>
        <Table verticalSpacing="sm">
          <Table.Thead>
            <Table.Tr>
              <Table.Th>Description</Table.Th>
              <Table.Th>Account</Table.Th>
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
                <Table.Td>{accountName(line.account_id)}</Table.Td>
                <Table.Td ta="right">{quantity(line.quantity)}</Table.Td>
                <Table.Td ta="right">{money(line.unit_price)}</Table.Td>
                <Table.Td ta="right">
                  {line.tax_rate_id === null ? '' : percentLabel(line.tax_percent)}
                </Table.Td>
                <Table.Td ta="right">{money(line.amount)}</Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
          <Table.Tfoot>
            {data.prices_include_tax && (
              <Table.Tr>
                <Table.Td colSpan={6} ta="right" c="dimmed">
                  Unit prices include tax
                </Table.Td>
              </Table.Tr>
            )}
            <Table.Tr>
              <Table.Td colSpan={5} ta="right">
                Subtotal
              </Table.Td>
              <Table.Td ta="right">{money(data.subtotal)}</Table.Td>
            </Table.Tr>
            <Table.Tr>
              <Table.Td colSpan={5} ta="right">
                Tax
              </Table.Td>
              <Table.Td ta="right">{money(data.tax_total)}</Table.Td>
            </Table.Tr>
            {Number(data.reverse_tax_total) !== 0 && (
              <Table.Tr>
                <Table.Td colSpan={6} ta="right" c="dimmed">
                  Reverse charge: {money(data.reverse_tax_total)} of tax is yours to account
                  for. It is not paid to the vendor.
                </Table.Td>
              </Table.Tr>
            )}
            <Table.Tr>
              <Table.Th colSpan={5} ta="right">
                Total
              </Table.Th>
              <Table.Th ta="right">{money(data.total)}</Table.Th>
            </Table.Tr>
            {data.status === 'posted' && (
              <>
                {!isCredit && (
                  <Table.Tr>
                    <Table.Td colSpan={5} ta="right">
                      Paid
                    </Table.Td>
                    <Table.Td ta="right">{money(data.amount_paid)}</Table.Td>
                  </Table.Tr>
                )}
                {(isCredit || toUnits(data.amount_credited) > 0n) && (
                  <Table.Tr>
                    <Table.Td colSpan={5} ta="right">
                      {isCredit ? 'Applied to bills' : 'Vendor credits applied'}
                    </Table.Td>
                    <Table.Td ta="right">{money(data.amount_credited)}</Table.Td>
                  </Table.Tr>
                )}
                <Table.Tr>
                  <Table.Th colSpan={5} ta="right">
                    {isCredit ? 'Credit left' : 'Still owed'}
                  </Table.Th>
                  <Table.Th ta="right">{money(data.balance)}</Table.Th>
                </Table.Tr>
              </>
            )}
          </Table.Tfoot>
        </Table>
      </Table.ScrollContainer>

      {data.notes && (
        <div>
          <Text fw={600}>Notes</Text>
          <Text style={{ whiteSpace: 'pre-wrap' }}>{data.notes}</Text>
        </div>
      )}

      {data.payments.length > 0 && (
        <div>
          <Text fw={600}>Payments</Text>
          <Table verticalSpacing="xs" maw={480}>
            <Table.Tbody>
              {data.payments.map((payment) => (
                <Table.Tr key={payment.payment_id}>
                  <Table.Td>
                    <Anchor component={Link} to={`/purchases/payments/${payment.payment_id}`}>
                      {paymentLabel(payment)}
                    </Anchor>
                  </Table.Td>
                  <Table.Td>{formatDate(payment.payment_date)}</Table.Td>
                  <Table.Td ta="right">{money(payment.amount)}</Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </div>
      )}

      {data.credits.length > 0 && (
        <div>
          <Text fw={600}>{isCredit ? 'Applied to' : 'Vendor credits applied'}</Text>
          <Table verticalSpacing="xs" maw={560}>
            <Table.Tbody>
              {data.credits.map((credit) => (
                <Table.Tr key={credit.bill_id}>
                  <Table.Td>
                    <Anchor component={Link} to={`/purchases/bills/${credit.bill_id}`}>
                      {billLabel({
                        number: credit.number,
                        kind: isCredit ? 'bill' : 'vendor_credit',
                      })}
                    </Anchor>
                  </Table.Td>
                  <Table.Td>{formatDate(credit.allocated_on)}</Table.Td>
                  <Table.Td ta="right">{money(credit.amount)}</Table.Td>
                  <Table.Td ta="right">
                    {isAccountant && (
                      <Button
                        variant="subtle"
                        size="compact-sm"
                        loading={unapply.isPending}
                        onClick={() => removeCredit(credit.bill_id)}
                      >
                        Remove
                      </Button>
                    )}
                  </Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </div>
      )}

      {isCredit && data.status === 'posted' && owed && isAccountant && (
        <ApplyCreditPanel
          vendorId={data.vendor_id}
          available={data.balance}
          applyPath={`/purchases/bills/${data.id}/apply`}
          currency={data.currency}
        />
      )}

      <VoidDialog
        opened={dialog === 'void'}
        onClose={() => setDialog(null)}
        title={`Void ${noun} ${label}`}
        pending={voidBill.isPending}
        error={voidBill.error}
        onConfirm={(entryDate) => voidBill.mutate(entryDate)}
      >
        The {noun} stays on record as void and its journal entry is reversed. The number{' '}
        {label} is not used again. This cannot be undone.
      </VoidDialog>

      <Modal opened={dialog === 'delete'} onClose={() => setDialog(null)} title="Delete draft">
        <Stack>
          <Text>Delete this draft {noun}? This cannot be undone.</Text>
          <FormError error={remove.error} />
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setDialog(null)}>
              Cancel
            </Button>
            <Button color="red" loading={remove.isPending} onClick={() => remove.mutate()}>
              Delete
            </Button>
          </Group>
        </Stack>
      </Modal>
    </Stack>
  )
}
