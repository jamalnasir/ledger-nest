import { Button, Card, Group, Loader, Stack, Table, Text, TextInput } from '@mantine/core'
import { useMutation, useQuery } from '@tanstack/react-query'
import { useState } from 'react'

import { apiFetch } from '../../api/client.ts'
import type { BillSummary } from '../../api/purchases-types.ts'
import { FormError } from '../../components/FormError.tsx'
import { formatDate } from '../../utils/dates.ts'
import { fromUnits, isAmount, toUnits } from '../../utils/decimal.ts'
import { formatMoney } from '../../utils/money.ts'
import { useOrganisation } from '../auth/auth-context.ts'
import { billLabel, useRefreshPurchases, usePurchasesKey } from './purchases-api.ts'

interface Props {
  vendorId: number
  /** The credit that can still be applied, as a decimal string. */
  available: string
  /** Where the allocations are sent: the vendor credit's or the payment's apply address. */
  applyPath: string
  /** The currency of the credit; `null` is the company's own. Only bills in it are offered. */
  currency?: string | null
}

/** Puts credit, from a vendor credit or a payment, against the vendor's open bills. */
export function ApplyCreditPanel({ vendorId, available, applyPath, currency = null }: Props) {
  const organisation = useOrganisation()
  const key = usePurchasesKey()
  const refresh = useRefreshPurchases()
  const [typed, setTyped] = useState<Record<number, string>>({})
  const money = (value: string) => formatMoney(value, currency ?? organisation.base_currency)

  const open = useQuery({
    queryKey: key('open-bills', String(vendorId)),
    queryFn: () => apiFetch<BillSummary[]>(`/purchases/vendors/${vendorId}/open-bills`),
  })
  // Credit settles bills in its own currency only.
  const bills = (open.data ?? []).filter((bill) => bill.currency === currency)
  const problemWith = (bill: BillSummary) => {
    const value = (typed[bill.id] ?? '').trim()
    if (value === '') return null
    if (!isAmount(value)) return 'Use an amount like 1250.00'
    return toUnits(value) > toUnits(bill.balance) ? 'More than is owed' : null
  }
  const total = bills.reduce((sum, bill) => sum + toUnits(typed[bill.id] ?? ''), 0n)
  const tooMuch = total > toUnits(available)
  const valid = total > 0n && !tooMuch && bills.every((i) => problemWith(i) === null)

  const apply = useMutation({
    mutationFn: () =>
      apiFetch(applyPath, {
        method: 'POST',
        body: {
          allocations: bills
            .filter((bill) => toUnits(typed[bill.id] ?? '') > 0n)
            .map((bill) => ({ bill_id: bill.id, amount: typed[bill.id].trim() })),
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
        <Text fw={600}>Apply {money(available)} of credit to bills</Text>
        <FormError error={open.error ?? apply.error} />
        {open.isPending && <Loader aria-label="Loading bills" />}
        {open.data?.length === 0 && (
          <Text c="dimmed">
            This vendor has no bills waiting for payment. The credit stays with the vendor
            until there is one.
          </Text>
        )}
        {bills.length > 0 && (
          <>
            <Table verticalSpacing="xs">
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>Bill</Table.Th>
                  <Table.Th>Due</Table.Th>
                  <Table.Th ta="right">Owed</Table.Th>
                  <Table.Th w={170}>Apply</Table.Th>
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {bills.map((bill) => (
                  <Table.Tr key={bill.id} style={{ verticalAlign: 'top' }}>
                    <Table.Td pt="md">{billLabel(bill)}</Table.Td>
                    <Table.Td pt="md">{formatDate(bill.due_date)}</Table.Td>
                    <Table.Td pt="md" ta="right">
                      {money(bill.balance)}
                    </Table.Td>
                    <Table.Td>
                      <TextInput
                        aria-label={`Credit for ${billLabel(bill)}`}
                        inputMode="decimal"
                        ta="right"
                        value={typed[bill.id] ?? ''}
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
