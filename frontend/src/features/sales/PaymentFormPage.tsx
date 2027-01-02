import {
  Alert,
  Anchor,
  Button,
  Group,
  Loader,
  NativeSelect,
  Stack,
  Table,
  Text,
  Textarea,
  TextInput,
  Title,
} from '@mantine/core'
import { useMutation, useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router'

import { apiFetch } from '../../api/client.ts'
import type { InvoiceSummary, Payment } from '../../api/sales-types.ts'
import { FormError } from '../../components/FormError.tsx'
import { formatDate, todayIso } from '../../utils/dates.ts'
import { fromUnits, isAmount, toUnits } from '../../utils/decimal.ts'
import { formatMoney } from '../../utils/money.ts'
import { useOrganisation } from '../auth/auth-context.ts'
import { currencyOptions, isRate, useLastRate } from '../ledger/currency.ts'
import { postableAccounts, useAccounts } from '../ledger/ledger-api.ts'
import { invoiceLabel, useCustomers, useRefreshSales, useSalesKey } from './sales-api.ts'

/** Records money received from a customer against their open invoices. */
export function PaymentFormPage() {
  const organisation = useOrganisation()
  const navigate = useNavigate()
  const key = useSalesKey()
  const refresh = useRefreshSales()
  const accounts = useAccounts()
  const customers = useCustomers()
  // "Record payment" on an invoice opens this page with that customer and invoice chosen.
  const [params] = useSearchParams()
  const preselected = params.get('invoice')

  const [customerId, setCustomerId] = useState(params.get('customer') ?? '')
  const [paymentDate, setPaymentDate] = useState(todayIso)
  const [depositId, setDepositId] = useState('')
  // Empty: the payment is exactly what is put against the invoices below.
  const [received, setReceived] = useState('')
  const [reference, setReference] = useState('')
  const [notes, setNotes] = useState('')
  // `null`: not chosen yet, so the currency of the invoice the page was opened for.
  const [chosenCurrency, setChosenCurrency] = useState<string | null>(null)
  const [typedRate, setTypedRate] = useState('')
  // What the user typed against each invoice, by invoice id.
  const [typed, setTyped] = useState<Record<number, string>>({})
  // One key for the life of this form: pressing Save twice records one payment, not two.
  const [idempotencyKey] = useState(() => crypto.randomUUID())

  const open = useQuery({
    queryKey: key('open-invoices', customerId),
    queryFn: () => apiFetch<InvoiceSummary[]>(`/sales/customers/${customerId}/open-invoices`),
    enabled: customerId !== '',
  })

  const assetAccounts = postableAccounts(accounts.data ?? []).filter((a) => a.type === 'asset')
  // The bank account is 1010 in the default chart.
  const deposit = depositId || String(assetAccounts.find((a) => a.code === '1010')?.id ?? '')
  // A payment is in one currency, and settles invoices in that currency.
  const allOpen = open.data ?? []
  const currency =
    chosenCurrency ?? allOpen.find((i) => String(i.id) === preselected)?.currency ?? ''
  const lastRate = useLastRate(currency).data
  const rate = typedRate || lastRate || ''
  const money = (value: string) => formatMoney(value, currency || organisation.base_currency)

  const invoices = allOpen.filter((invoice) => (invoice.currency ?? '') === currency)
  // The invoice the page was opened for starts out paid in full.
  const amountFor = (invoice: InvoiceSummary) =>
    typed[invoice.id] ??
    (String(invoice.id) === preselected ? fromUnits(toUnits(invoice.balance)) : '')
  const problemWith = (invoice: InvoiceSummary) => {
    const value = amountFor(invoice).trim()
    if (value === '') return null
    if (!isAmount(value)) return 'Use an amount like 1250.00'
    return toUnits(value) > toUnits(invoice.balance) ? 'More than is owed' : null
  }
  const total = invoices.reduce((sum, invoice) => sum + toUnits(amountFor(invoice)), 0n)
  const receivedValid = received.trim() === '' || isAmount(received)
  const amount = received.trim() === '' ? total : toUnits(received)
  // What is not put against an invoice stays on the customer's account as credit.
  const onAccount = amount - total
  const valid =
    customerId !== '' &&
    receivedValid &&
    amount > 0n &&
    onAccount >= 0n &&
    (currency === '' || isRate(rate)) &&
    invoices.every((invoice) => problemWith(invoice) === null)

  const save = useMutation({
    mutationFn: () =>
      apiFetch<Payment>('/sales/payments', {
        method: 'POST',
        headers: { 'Idempotency-Key': idempotencyKey },
        body: {
          customer_id: Number(customerId),
          payment_date: paymentDate,
          amount: fromUnits(amount),
          currency: currency || null,
          exchange_rate: currency ? rate.trim() : null,
          deposit_account_id: Number(deposit),
          reference: reference.trim() || null,
          notes: notes.trim() || null,
          allocations: invoices
            .filter((invoice) => toUnits(amountFor(invoice)) > 0n)
            .map((invoice) => ({ invoice_id: invoice.id, amount: amountFor(invoice).trim() })),
        },
      }),
    onSuccess: async (saved) => {
      await refresh()
      await navigate(`/sales/payments/${saved.id}`)
    },
  })

  if (accounts.isPending || customers.isPending) return <Loader aria-label="Loading" />
  if (accounts.error || customers.error) {
    return <FormError error={accounts.error ?? customers.error} />
  }

  return (
    <form
      noValidate
      onSubmit={(event) => {
        event.preventDefault()
        if (valid && deposit && paymentDate) save.mutate()
      }}
    >
      <Stack>
        <Title order={3}>Record a payment</Title>
        <FormError error={save.error ?? open.error} />
        <Group align="flex-start">
          <NativeSelect
            label="Customer"
            miw={240}
            value={customerId}
            onChange={(event) => {
              setCustomerId(event.currentTarget.value)
              setTyped({})
            }}
            data={[
              { value: '', label: 'Choose a customer' },
              ...customers.data.map((c) => ({ value: String(c.id), label: c.name })),
            ]}
          />
          <TextInput
            label="Date received"
            type="date"
            value={paymentDate}
            onChange={(event) => setPaymentDate(event.currentTarget.value)}
          />
          <NativeSelect
            label="Paid into"
            miw={220}
            value={deposit}
            onChange={(event) => setDepositId(event.currentTarget.value)}
            data={[
              { value: '', label: 'Choose an account' },
              ...assetAccounts.map((a) => ({ value: String(a.id), label: `${a.code} ${a.name}` })),
            ]}
          />
          <TextInput
            label="Amount received"
            description="Empty: the total put against invoices"
            inputMode="decimal"
            value={received}
            onChange={(event) => setReceived(event.currentTarget.value)}
            error={
              !receivedValid
                ? 'Use an amount like 1250.00'
                : onAccount < 0n
                  ? 'Less than is put against invoices'
                  : undefined
            }
          />
          <NativeSelect
            label="Currency"
            value={currency}
            onChange={(event) => {
              setChosenCurrency(event.currentTarget.value)
              setTypedRate('')
              setTyped({})
            }}
            data={currencyOptions(
              organisation.base_currency,
              allOpen.map((invoice) => invoice.currency),
            )}
          />
          {currency !== '' && (
            <TextInput
              label="Exchange rate"
              description={`What 1 ${currency} is worth in ${organisation.base_currency}`}
              inputMode="decimal"
              w={170}
              value={rate}
              onChange={(event) => setTypedRate(event.currentTarget.value)}
              error={rate !== '' && !isRate(rate) ? 'Enter a rate like 1.0850' : undefined}
            />
          )}
          <TextInput
            label="Reference"
            description="Optional, such as a bank reference"
            maxLength={100}
            value={reference}
            onChange={(event) => setReference(event.currentTarget.value)}
          />
        </Group>

        {customerId === '' && <Text c="dimmed">Choose a customer to see their open invoices.</Text>}
        {customerId !== '' && open.isPending && <Loader aria-label="Loading invoices" />}
        {open.data && invoices.length === 0 && (
          <Alert color="blue" variant="light">
            This customer has no invoices waiting for payment. Enter the amount received to
            record the money on their account.
          </Alert>
        )}
        {invoices.length > 0 && (
          <Table.ScrollContainer minWidth={640}>
            <Table verticalSpacing="xs">
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>Invoice</Table.Th>
                  <Table.Th>Due</Table.Th>
                  <Table.Th ta="right">Total</Table.Th>
                  <Table.Th ta="right">Owed</Table.Th>
                  <Table.Th w={170}>This payment</Table.Th>
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {invoices.map((invoice) => (
                  <Table.Tr key={invoice.id} style={{ verticalAlign: 'top' }}>
                    <Table.Td pt="md">
                      <Anchor component={Link} to={`/sales/invoices/${invoice.id}`}>
                        {invoiceLabel(invoice)}
                      </Anchor>
                    </Table.Td>
                    <Table.Td pt="md">{formatDate(invoice.due_date)}</Table.Td>
                    <Table.Td pt="md" ta="right">
                      {money(invoice.total)}
                    </Table.Td>
                    <Table.Td pt="md" ta="right">
                      {money(invoice.balance)}
                    </Table.Td>
                    <Table.Td>
                      <TextInput
                        aria-label={`Amount for ${invoiceLabel(invoice)}`}
                        inputMode="decimal"
                        ta="right"
                        value={amountFor(invoice)}
                        error={problemWith(invoice)}
                        onChange={(event) => {
                          const value = event.currentTarget.value
                          setTyped((current) => ({ ...current, [invoice.id]: value }))
                        }}
                      />
                    </Table.Td>
                  </Table.Tr>
                ))}
              </Table.Tbody>
              <Table.Tfoot>
                <Table.Tr>
                  <Table.Td colSpan={3}>
                    <Button
                      variant="subtle"
                      onClick={() =>
                        setTyped(
                          Object.fromEntries(
                            invoices.map((i) => [i.id, fromUnits(toUnits(i.balance))]),
                          ),
                        )
                      }
                    >
                      Pay all in full
                    </Button>
                  </Table.Td>
                  <Table.Th ta="right">Against invoices</Table.Th>
                  <Table.Th ta="right">{money(fromUnits(total))}</Table.Th>
                </Table.Tr>
              </Table.Tfoot>
            </Table>
          </Table.ScrollContainer>
        )}

        {customerId !== '' && amount > 0n && (
          <Text role="status">
            Payment of <b>{money(fromUnits(amount))}</b>
            {onAccount > 0n &&
              `, of which ${money(fromUnits(onAccount))} stays on the customer’s account as credit`}
            .
          </Text>
        )}

        <Textarea
          label="Notes"
          description="Optional"
          autosize
          minRows={2}
          maw={560}
          maxLength={1000}
          value={notes}
          onChange={(event) => setNotes(event.currentTarget.value)}
        />

        <Group>
          <Button
            type="submit"
            disabled={!valid || !deposit || !paymentDate}
            loading={save.isPending}
          >
            Record payment
          </Button>
          <Button variant="subtle" component={Link} to="/sales/payments">
            Cancel
          </Button>
        </Group>
        <Text c="dimmed" size="sm">
          The payment is recorded in the ledger straight away. It cannot be changed afterwards,
          only voided.
        </Text>
      </Stack>
    </form>
  )
}
