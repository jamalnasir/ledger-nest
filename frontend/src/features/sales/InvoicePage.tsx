import {
  Alert,
  Anchor,
  Badge,
  Button,
  Group,
  Loader,
  Modal,
  Stack,
  Table,
  Text,
  Textarea,
  TextInput,
  Title,
} from '@mantine/core'
import { useMutation, useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router'

import { apiDownload, apiFetch } from '../../api/client.ts'
import type { Invoice } from '../../api/sales-types.ts'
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
  invoiceLabel,
  invoiceState,
  kindName,
  paymentLabel,
  percentLabel,
  useRefreshSales,
  useSalesKey,
} from './sales-api.ts'
import { VoidDialog } from '../../components/VoidDialog.tsx'

export function InvoicePage() {
  const { invoiceId } = useParams()
  const organisation = useOrganisation()
  const navigate = useNavigate()
  const key = useSalesKey()
  const refresh = useRefreshSales()
  const accounts = useAccounts()
  const path = `/sales/invoices/${invoiceId}`
  const isClerk = can(organisation, 'sales', 'draft')
  const isAccountant = can(organisation, 'sales', 'post')
  const [dialog, setDialog] = useState<'void' | 'delete' | 'send' | null>(null)

  const invoice = useQuery({
    queryKey: key('invoice', invoiceId),
    queryFn: () => apiFetch<Invoice>(path),
  })
  const post = useMutation({
    mutationFn: () => apiFetch<Invoice>(`${path}/post`, { method: 'POST' }),
    onSuccess: refresh,
  })
  const voidInvoice = useMutation({
    mutationFn: (entryDate: string) =>
      apiFetch<Invoice>(`${path}/void`, { method: 'POST', body: { entry_date: entryDate } }),
    onSuccess: async () => {
      setDialog(null)
      await refresh()
    },
  })
  const pdf = useMutation({
    mutationFn: (name: string) => apiDownload(`${path}/pdf`, `${name}.pdf`),
  })
  // The same invoice as a file other accounting systems read (UBL 2.1).
  const xml = useMutation({
    mutationFn: (name: string) => apiDownload(`${path}/ubl`, `${name}.xml`),
  })
  // A credit note is taken off an invoice through the credit note's own address.
  const unapply = useMutation({
    mutationFn: ({ from, invoice }: { from: number; invoice: number }) =>
      apiFetch(`/sales/invoices/${from}/unapply`, { method: 'POST', body: { invoice_id: invoice } }),
    onSuccess: refresh,
  })
  const remove = useMutation({
    mutationFn: () => apiFetch(path, { method: 'DELETE' }),
    onSuccess: async () => {
      await navigate('/sales')
      await refresh()
    },
  })

  if (invoice.isPending) return <Loader aria-label="Loading invoice" />
  if (invoice.error) return <FormError error={invoice.error} />
  const data = invoice.data
  const money = (value: string) => formatMoney(value, data.currency ?? organisation.base_currency)
  const state = invoiceState(data)
  const label = invoiceLabel(data)
  const noun = kindName(data.kind)
  const isCredit = data.kind === 'credit_note'
  const owed = toUnits(data.balance) > 0n
  // Nothing paid and no credit applied, so the document can still be voided.
  const untouched = toUnits(data.amount_paid) === 0n && toUnits(data.amount_credited) === 0n
  const removeCredit = (invoiceId: number) =>
    unapply.mutate(isCredit ? { from: data.id, invoice: invoiceId } : { from: invoiceId, invoice: data.id })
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
              {data.status === 'draft' ? `Draft ${noun}` : `${isCredit ? 'Credit note' : 'Invoice'} ${label}`}
            </Title>
            <Badge color={state.color} variant="light">
              {state.label}
            </Badge>
          </Group>
          <Text>
            <Anchor component={Link} to={`/sales?customer=${data.customer_id}`}>
              {data.customer_name}
            </Anchor>{' '}
            · {formatDate(data.invoice_date)}
            {!isCredit && ` · due ${formatDate(data.due_date)}`}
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
        <Group>
          <Button variant="default" loading={pdf.isPending} onClick={() => pdf.mutate(label)}>
            Download PDF
          </Button>
          {data.status === 'posted' && (
            <Button variant="default" loading={xml.isPending} onClick={() => xml.mutate(label)}>
              E-invoice (XML)
            </Button>
          )}
          {data.status === 'posted' && isClerk && (
            <Button variant="default" onClick={() => setDialog('send')}>
              Email
            </Button>
          )}
          {data.status === 'draft' && isClerk && (
            <>
              <Button variant="default" component={Link} to={`/sales/invoices/${data.id}/edit`}>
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
              to={`/sales/payments/new?customer=${data.customer_id}&invoice=${data.id}`}
            >
              Record payment
            </Button>
          )}
        </Group>
      </Group>

      <FormError error={post.error ?? unapply.error ?? pdf.error ?? xml.error} />
      {data.status === 'draft' && <ApprovalBar kind={data.kind} documentId={data.id} />}
      {data.sent_at && (
        <Text c="dimmed" size="sm">
          Last emailed to the customer on {new Date(data.sent_at).toLocaleDateString()}.
        </Text>
      )}

      <Table.ScrollContainer minWidth={680}>
        <Table verticalSpacing="sm">
          <Table.Thead>
            <Table.Tr>
              <Table.Th>Description</Table.Th>
              <Table.Th>Income account</Table.Th>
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
                      {isCredit ? 'Applied to invoices' : 'Credit notes applied'}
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
                    <Anchor component={Link} to={`/sales/payments/${payment.payment_id}`}>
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
          <Text fw={600}>{isCredit ? 'Applied to' : 'Credit notes applied'}</Text>
          <Table verticalSpacing="xs" maw={560}>
            <Table.Tbody>
              {data.credits.map((credit) => (
                <Table.Tr key={credit.invoice_id}>
                  <Table.Td>
                    <Anchor component={Link} to={`/sales/invoices/${credit.invoice_id}`}>
                      {invoiceLabel({
                        number: credit.number,
                        kind: isCredit ? 'invoice' : 'credit_note',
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
                        onClick={() => removeCredit(credit.invoice_id)}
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
          customerId={data.customer_id}
          available={data.balance}
          applyPath={`/sales/invoices/${data.id}/apply`}
          currency={data.currency}
        />
      )}

      <Modal opened={dialog === 'send'} onClose={() => setDialog(null)} title={`Email ${noun} ${label}`}>
        {dialog === 'send' && (
          <SendForm path={path} noun={noun} onDone={refresh} onClose={() => setDialog(null)} />
        )}
      </Modal>

      <VoidDialog
        opened={dialog === 'void'}
        onClose={() => setDialog(null)}
        title={`Void ${noun} ${label}`}
        pending={voidInvoice.isPending}
        error={voidInvoice.error}
        onConfirm={(entryDate) => voidInvoice.mutate(entryDate)}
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

interface SendFormProps {
  path: string
  noun: string
  onDone: () => Promise<void>
  onClose: () => void
}

interface SendResult {
  to: string
  delivery_configured: boolean
}

/** Emails the document to the customer as a PDF. */
function SendForm({ path, noun, onDone, onClose }: SendFormProps) {
  const [to, setTo] = useState('')
  const [message, setMessage] = useState('')
  const send = useMutation({
    mutationFn: () =>
      apiFetch<SendResult>(`${path}/send`, {
        method: 'POST',
        body: { to: to.trim() || null, message: message.trim() || null },
      }),
    onSuccess: onDone,
  })

  if (send.data) {
    return (
      <Stack>
        <Alert color={send.data.delivery_configured ? 'green' : 'yellow'} variant="light">
          {send.data.delivery_configured
            ? `The ${noun} is on its way to ${send.data.to}.`
            : `This server is not set up to send email, so nothing was sent to ${send.data.to}. The message was written to the server log. Download the PDF and send it yourself.`}
        </Alert>
        <Group justify="flex-end">
          <Button onClick={onClose}>Done</Button>
        </Group>
      </Stack>
    )
  }
  return (
    <Stack>
      <FormError error={send.error} />
      <TextInput
        label="To"
        type="email"
        description="Empty: the customer's email address"
        value={to}
        onChange={(event) => setTo(event.currentTarget.value)}
      />
      <Textarea
        label="Message"
        description={`Optional. Added above the standard text; the ${noun} is attached as a PDF.`}
        autosize
        minRows={3}
        maxLength={2000}
        value={message}
        onChange={(event) => setMessage(event.currentTarget.value)}
      />
      <Group justify="flex-end">
        <Button variant="default" onClick={onClose}>
          Cancel
        </Button>
        <Button loading={send.isPending} onClick={() => send.mutate()}>
          Send
        </Button>
      </Group>
    </Stack>
  )
}
