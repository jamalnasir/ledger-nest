import { Button, Card, Group, Loader, Stack, Table, Text, TextInput } from '@mantine/core'
import { useMutation, useQuery } from '@tanstack/react-query'
import { useState } from 'react'

import { apiFetch } from '../../api/client.ts'
import type { InvoiceSummary } from '../../api/sales-types.ts'
import { FormError } from '../../components/FormError.tsx'
import { formatDate } from '../../utils/dates.ts'
import { fromUnits, isAmount, toUnits } from '../../utils/decimal.ts'
import { formatMoney } from '../../utils/money.ts'
import { useOrganisation } from '../auth/auth-context.ts'
import { invoiceLabel, useRefreshSales, useSalesKey } from './sales-api.ts'

interface Props {
  customerId: number
  /** The credit that can still be applied, as a decimal string. */
  available: string
  /** Where the allocations are sent: the credit note's or the payment's apply address. */
  applyPath: string
  /** The currency of the credit; `null` is the company's own. Only invoices in it are offered. */
  currency?: string | null
}

/** Puts credit, from a credit note or a payment, against the customer's open invoices. */
export function ApplyCreditPanel({ customerId, available, applyPath, currency = null }: Props) {
  const organisation = useOrganisation()
  const key = useSalesKey()
  const refresh = useRefreshSales()
  const [typed, setTyped] = useState<Record<number, string>>({})
  const money = (value: string) => formatMoney(value, currency ?? organisation.base_currency)

  const open = useQuery({
    queryKey: key('open-invoices', String(customerId)),
    queryFn: () => apiFetch<InvoiceSummary[]>(`/sales/customers/${customerId}/open-invoices`),
  })
  // Credit settles invoices in its own currency only.
  const invoices = (open.data ?? []).filter((invoice) => invoice.currency === currency)
  const problemWith = (invoice: InvoiceSummary) => {
    const value = (typed[invoice.id] ?? '').trim()
    if (value === '') return null
    if (!isAmount(value)) return 'Use an amount like 1250.00'
    return toUnits(value) > toUnits(invoice.balance) ? 'More than is owed' : null
  }
  const total = invoices.reduce((sum, invoice) => sum + toUnits(typed[invoice.id] ?? ''), 0n)
  const tooMuch = total > toUnits(available)
  const valid = total > 0n && !tooMuch && invoices.every((i) => problemWith(i) === null)

  const apply = useMutation({
    mutationFn: () =>
      apiFetch(applyPath, {
        method: 'POST',
        body: {
          allocations: invoices
            .filter((invoice) => toUnits(typed[invoice.id] ?? '') > 0n)
            .map((invoice) => ({ invoice_id: invoice.id, amount: typed[invoice.id].trim() })),
        },
      }),
    onSuccess: async () => {
      setTyped({})
      await refresh()
    },
  })

  return (
    <Card withBorder>
      <Stack gap="xs">
        <Text fw={600}>Apply {money(available)} of credit to invoices</Text>
        <FormError error={open.error ?? apply.error} />
        {open.isPending && <Loader aria-label="Loading invoices" />}
        {open.data?.length === 0 && (
          <Text c="dimmed">
            This customer has no invoices waiting for payment. The credit stays on their account
            until there is one.
          </Text>
        )}
        {invoices.length > 0 && (
          <>
            <Table verticalSpacing="xs">
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>Invoice</Table.Th>
                  <Table.Th>Due</Table.Th>
                  <Table.Th ta="right">Owed</Table.Th>
                  <Table.Th w={170}>Apply</Table.Th>
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {invoices.map((invoice) => (
                  <Table.Tr key={invoice.id} style={{ verticalAlign: 'top' }}>
                    <Table.Td pt="md">{invoiceLabel(invoice)}</Table.Td>
                    <Table.Td pt="md">{formatDate(invoice.due_date)}</Table.Td>
                    <Table.Td pt="md" ta="right">
                      {money(invoice.balance)}
                    </Table.Td>
                    <Table.Td>
                      <TextInput
                        aria-label={`Credit for ${invoiceLabel(invoice)}`}
                        inputMode="decimal"
                        ta="right"
                        value={typed[invoice.id] ?? ''}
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
            </Table>
            <Group justify="space-between">
              <Text c={tooMuch ? 'red' : 'dimmed'} size="sm" role="status">
                {tooMuch
                  ? `That is more than the ${money(available)} available.`
                  : `Applying ${money(fromUnits(total))}.`}
              </Text>
              <Button disabled={!valid} loading={apply.isPending} onClick={() => apply.mutate()}>
                Apply credit
              </Button>
            </Group>
          </>
        )}
      </Stack>
    </Card>
  )
}
