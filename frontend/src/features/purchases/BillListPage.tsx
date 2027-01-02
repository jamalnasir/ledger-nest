import {
  Anchor,
  Badge,
  Button,
  Group,
  Loader,
  NativeSelect,
  Pagination,
  SegmentedControl,
  Table,
  Text,
} from '@mantine/core'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useSearchParams } from 'react-router'

import { apiFetch } from '../../api/client.ts'
import type { BillPage } from '../../api/purchases-types.ts'
import { can } from '../../api/types.ts'
import { FormError } from '../../components/FormError.tsx'
import { formatDate } from '../../utils/dates.ts'
import { formatMoney } from '../../utils/money.ts'
import { useOrganisation } from '../auth/auth-context.ts'
import type { BillKind } from '../../api/purchases-types.ts'
import { billLabel, billState, kindName, useVendors, usePurchasesKey } from './purchases-api.ts'

const PAGE_SIZE = 25
type Filter = 'all' | 'posted' | 'draft' | 'void'

export function BillListPage() {
  const organisation = useOrganisation()
  const key = usePurchasesKey()
  const vendors = useVendors()
  // The vendor filter lives in the address, so the Vendors page can link to it.
  const [params, setParams] = useSearchParams()
  const vendorId = params.get('vendor') ?? ''
  const [kind, setKind] = useState<BillKind>('bill')
  const [filter, setFilter] = useState<Filter>('all')
  const [page, setPage] = useState(1)

  const bills = useQuery({
    queryKey: key('bills', kind, filter, vendorId, page),
    queryFn: () => {
      const query = new URLSearchParams({
        kind,
        limit: String(PAGE_SIZE),
        offset: String((page - 1) * PAGE_SIZE),
      })
      if (filter !== 'all') query.set('status', filter)
      if (vendorId) query.set('vendor_id', vendorId)
      return apiFetch<BillPage>(`/purchases/bills?${query.toString()}`)
    },
    placeholderData: keepPreviousData,
  })
  const pages = Math.ceil((bills.data?.total ?? 0) / PAGE_SIZE)
  const money = (value: string, currency: string | null) =>
    formatMoney(value, currency ?? organisation.base_currency)

  return (
    <>
      <Group justify="space-between" align="flex-end">
        <Group align="flex-end">
          <SegmentedControl
            aria-label="Kind of document"
            value={kind}
            onChange={(value) => {
              setKind(value as BillKind)
              setPage(1)
            }}
            data={[
              { value: 'bill', label: 'Bills' },
              { value: 'vendor_credit', label: 'Vendor credits' },
            ]}
          />
          <SegmentedControl
            aria-label="Show bills"
            value={filter}
            onChange={(value) => {
              setFilter(value as Filter)
              setPage(1)
            }}
            data={[
              { value: 'all', label: 'All' },
              { value: 'posted', label: 'Posted' },
              { value: 'draft', label: 'Drafts' },
              { value: 'void', label: 'Void' },
            ]}
          />
          <NativeSelect
            aria-label="Vendor"
            value={vendorId}
            onChange={(event) => {
              const value = event.currentTarget.value
              setParams(value ? { vendor: value } : {}, { replace: true })
              setPage(1)
            }}
            data={[
              { value: '', label: 'All vendors' },
              ...(vendors.data ?? []).map((c) => ({ value: String(c.id), label: c.name })),
            ]}
          />
        </Group>
        {can(organisation, 'purchases', 'draft') && (
          <Button
            component={Link}
            to={kind === 'bill' ? '/purchases/bills/new' : '/purchases/vendor-credits/new'}
          >
            New {kindName(kind)}
          </Button>
        )}
      </Group>

      <FormError error={bills.error} />
      {bills.isPending && <Loader aria-label="Loading bills" />}
      {bills.data?.items.length === 0 && (
        <Text c="dimmed">
          {filter === 'all' && !vendorId ? `No ${kindName(kind)}s yet.` : 'Nothing matches.'}
        </Text>
      )}
      {bills.data && bills.data.items.length > 0 && (
        <Table.ScrollContainer minWidth={760}>
          <Table verticalSpacing="sm" highlightOnHover>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Number</Table.Th>
                <Table.Th>Vendor</Table.Th>
                <Table.Th>Date</Table.Th>
                {kind === 'bill' && <Table.Th>Due</Table.Th>}
                <Table.Th ta="right">Total</Table.Th>
                <Table.Th ta="right">{kind === 'bill' ? 'Owed' : 'Credit left'}</Table.Th>
                <Table.Th>Status</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {bills.data.items.map((bill) => {
                const state = billState(bill)
                return (
                  <Table.Tr key={bill.id}>
                    <Table.Td>
                      <Anchor component={Link} to={`/purchases/bills/${bill.id}`}>
                        {billLabel(bill)}
                      </Anchor>
                    </Table.Td>
                    <Table.Td>{bill.vendor_name}</Table.Td>
                    <Table.Td>{formatDate(bill.bill_date)}</Table.Td>
                    {kind === 'bill' && <Table.Td>{formatDate(bill.due_date)}</Table.Td>}
                    <Table.Td ta="right">{money(bill.total, bill.currency)}</Table.Td>
                    <Table.Td ta="right">
                      {bill.status === 'posted' ? money(bill.balance, bill.currency) : ''}
                    </Table.Td>
                    <Table.Td>
                      <Badge color={state.color} variant="light">
                        {state.label}
                      </Badge>
                    </Table.Td>
                  </Table.Tr>
                )
              })}
            </Table.Tbody>
          </Table>
        </Table.ScrollContainer>
      )}
      {pages > 1 && <Pagination total={pages} value={page} onChange={setPage} />}
    </>
  )
}
