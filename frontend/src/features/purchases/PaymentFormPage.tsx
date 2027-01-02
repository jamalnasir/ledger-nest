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
import type { BillSummary, Payment } from '../../api/purchases-types.ts'
import { FormError } from '../../components/FormError.tsx'
import { formatDate, todayIso } from '../../utils/dates.ts'
import { fromUnits, isAmount, toUnits } from '../../utils/decimal.ts'
import { formatMoney } from '../../utils/money.ts'
import { useOrganisation } from '../auth/auth-context.ts'
import { currencyOptions, isRate, useLastRate } from '../ledger/currency.ts'
import { postableAccounts, useAccounts } from '../ledger/ledger-api.ts'
import { billLabel, useVendors, useRefreshPurchases, usePurchasesKey } from './purchases-api.ts'

/** Records money paid to a vendor against their open bills. */
export function PaymentFormPage() {
  const organisation = useOrganisation()
  const navigate = useNavigate()
  const key = usePurchasesKey()
  const refresh = useRefreshPurchases()
  const accounts = useAccounts()
  const vendors = useVendors()
  // "Record payment" on a bill opens this page with that vendor and bill chosen.
  const [params] = useSearchParams()
  const preselected = params.get('bill')

  const [vendorId, setVendorId] = useState(params.get('vendor') ?? '')
  const [paymentDate, setPaymentDate] = useState(todayIso)
  const [sourceId, setSourceId] = useState('')
  // Empty: the payment is exactly what is put against the bills below.
  const [received, setReceived] = useState('')
  const [reference, setReference] = useState('')
  const [notes, setNotes] = useState('')
  // `null`: not chosen yet, so the currency of the bill the page was opened for.
  const [chosenCurrency, setChosenCurrency] = useState<string | null>(null)
  const [typedRate, setTypedRate] = useState('')
  // What the user typed against each bill, by bill id.
  const [typed, setTyped] = useState<Record<number, string>>({})
  // One key for the life of this form: pressing Save twice records one payment, not two.
  const [idempotencyKey] = useState(() => crypto.randomUUID())

  const open = useQuery({
    queryKey: key('open-bills', vendorId),
    queryFn: () => apiFetch<BillSummary[]>(`/purchases/vendors/${vendorId}/open-bills`),
    enabled: vendorId !== '',
  })

  const assetAccounts = postableAccounts(accounts.data ?? []).filter((a) => a.type === 'asset')
  // The bank account is 1010 in the default chart.
  const source = sourceId || String(assetAccounts.find((a) => a.code === '1010')?.id ?? '')
  // A payment is in one currency, and settles bills in that currency.
  const allOpen = open.data ?? []
  const currency =
    chosenCurrency ?? allOpen.find((i) => String(i.id) === preselected)?.currency ?? ''
  const lastRate = useLastRate(currency).data
  const rate = typedRate || lastRate || ''
  const money = (value: string) => formatMoney(value, currency || organisation.base_currency)

  const bills = allOpen.filter((bill) => (bill.currency ?? '') === currency)
  // The bill the page was opened for starts out paid in full.
  const amountFor = (bill: BillSummary) =>
    typed[bill.id] ??
    (String(bill.id) === preselected ? fromUnits(toUnits(bill.balance)) : '')
  const problemWith = (bill: BillSummary) => {
    const value = amountFor(bill).trim()
    if (value === '') return null
    if (!isAmount(value)) return 'Use an amount like 1250.00'
    return toUnits(value) > toUnits(bill.balance) ? 'More than is owed' : null
  }
  const total = bills.reduce((sum, bill) => sum + toUnits(amountFor(bill)), 0n)
  const receivedValid = received.trim() === '' || isAmount(received)
  const amount = received.trim() === '' ? total : toUnits(received)
  // What is not put against a bill stays with the vendor as credit: a prepayment.
  const onAccount = amount - total
  const valid =
    vendorId !== '' &&
    receivedValid &&
    amount > 0n &&
    onAccount >= 0n &&
    (currency === '' || isRate(rate)) &&
    bills.every((bill) => problemWith(bill) === null)

  const save = useMutation({
    mutationFn: () =>
      apiFetch<Payment>('/purchases/payments', {
        method: 'POST',
        headers: { 'Idempotency-Key': idempotencyKey },
        body: {
          vendor_id: Number(vendorId),
          payment_date: paymentDate,
          amount: fromUnits(amount),
          currency: currency || null,
          exchange_rate: currency ? rate.trim() : null,
          payment_account_id: Number(source),
          reference: reference.trim() || null,
          notes: notes.trim() || null,
          allocations: bills
            .filter((bill) => toUnits(amountFor(bill)) > 0n)
            .map((bill) => ({ bill_id: bill.id, amount: amountFor(bill).trim() })),
        },
      }),
    onSuccess: async (saved) => {
      await refresh()
      await navigate(`/purchases/payments/${saved.id}`)
    },
  })

  if (accounts.isPending || vendors.isPending) return <Loader aria-label="Loading" />
  if (accounts.error || vendors.error) {
    return <FormError error={accounts.error ?? vendors.error} />
  }

  return (
    <form
      noValidate
      onSubmit={(event) => {
        event.preventDefault()
        if (valid && source && paymentDate) save.mutate()
      }}
    >
      <Stack>
        <Title order={3}>Record a payment</Title>
        <FormError error={save.error ?? open.error} />
        <Group align="flex-start">
          <NativeSelect
            label="Vendor"
            miw={240}
            value={vendorId}
            onChange={(event) => {
              setVendorId(event.currentTarget.value)
              setTyped({})
            }}
            data={[
              { value: '', label: 'Choose a vendor' },
              ...vendors.data.map((c) => ({ value: String(c.id), label: c.name })),
            ]}
          />
          <TextInput
            label="Date paid"
            type="date"
            value={paymentDate}
            onChange={(event) => setPaymentDate(event.currentTarget.value)}
          />
          <NativeSelect
            label="Paid from"
            miw={220}
            value={source}
            onChange={(event) => setSourceId(event.currentTarget.value)}
            data={[
              { value: '', label: 'Choose an account' },
              ...assetAccounts.map((a) => ({ value: String(a.id), label: `${a.code} ${a.name}` })),
            ]}
          />
          <TextInput
            label="Amount paid"
            description="Empty: the total put against bills"
            inputMode="decimal"
            value={received}
            onChange={(event) => setReceived(event.currentTarget.value)}
            error={
              !receivedValid
                ? 'Use an amount like 1250.00'
                : onAccount < 0n
                  ? 'Less than is put against bills'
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
              allOpen.map((bill) => bill.currency),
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

        {vendorId === '' && <Text c="dimmed">Choose a vendor to see their open bills.</Text>}
        {vendorId !== '' && open.isPending && <Loader aria-label="Loading bills" />}
        {open.data && bills.length === 0 && (
          <Alert color="blue" variant="light">
            This vendor has no bills waiting for payment. Enter the amount paid to record a
            prepayment.
          </Alert>
        )}
        {bills.length > 0 && (
          <Table.ScrollContainer minWidth={640}>
            <Table verticalSpacing="xs">
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>Bill</Table.Th>
                  <Table.Th>Due</Table.Th>
                  <Table.Th ta="right">Total</Table.Th>
                  <Table.Th ta="right">Owed</Table.Th>
                  <Table.Th w={170}>This payment</Table.Th>
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {bills.map((bill) => (
                  <Table.Tr key={bill.id} style={{ verticalAlign: 'top' }}>
                    <Table.Td pt="md">
                      <Anchor component={Link} to={`/purchases/bills/${bill.id}`}>
                        {billLabel(bill)}
                      </Anchor>
                    </Table.Td>
                    <Table.Td pt="md">{formatDate(bill.due_date)}</Table.Td>
                    <Table.Td pt="md" ta="right">
                      {money(bill.total)}
                    </Table.Td>
                    <Table.Td pt="md" ta="right">
                      {money(bill.balance)}
                    </Table.Td>
                    <Table.Td>
                      <TextInput
                        aria-label={`Amount for ${billLabel(bill)}`}
                        inputMode="decimal"
                        ta="right"
                        value={amountFor(bill)}
                        error={problemWith(bill)}
                        onChange={(event) => {
                          const value = event.currentTarget.value
                          setTyped((current) => ({ ...current, [bill.id]: value }))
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
                            bills.map((i) => [i.id, fromUnits(toUnits(i.balance))]),
                          ),
                        )
                      }
                    >
                      Pay all in full
                    </Button>
                  </Table.Td>
                  <Table.Th ta="right">Against bills</Table.Th>
                  <Table.Th ta="right">{money(fromUnits(total))}</Table.Th>
                </Table.Tr>
              </Table.Tfoot>
            </Table>
          </Table.ScrollContainer>
        )}

        {vendorId !== '' && amount > 0n && (
          <Text role="status">
            Payment of <b>{money(fromUnits(amount))}</b>
            {onAccount > 0n &&
              `, of which ${money(fromUnits(onAccount))} stays with the vendor as credit`}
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
            disabled={!valid || !source || !paymentDate}
            loading={save.isPending}
          >
            Record payment
          </Button>
          <Button variant="subtle" component={Link} to="/purchases/payments">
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
