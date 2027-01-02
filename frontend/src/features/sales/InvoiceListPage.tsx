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
import type { InvoicePage } from '../../api/sales-types.ts'
import { can } from '../../api/types.ts'
import { FormError } from '../../components/FormError.tsx'
import { formatDate } from '../../utils/dates.ts'
import { formatMoney } from '../../utils/money.ts'
import { useOrganisation } from '../auth/auth-context.ts'
import type { InvoiceKind } from '../../api/sales-types.ts'
import { invoiceLabel, invoiceState, kindName, useCustomers, useSalesKey } from './sales-api.ts'

const PAGE_SIZE = 25
type Filter = 'all' | 'posted' | 'draft' | 'void'

export function InvoiceListPage() {
  const organisation = useOrganisation()
  const key = useSalesKey()
  const customers = useCustomers()
  // The customer filter lives in the address, so the Customers page can link to it.
  const [params, setParams] = useSearchParams()
  const customerId = params.get('customer') ?? ''
  const [kind, setKind] = useState<InvoiceKind>('invoice')
  const [filter, setFilter] = useState<Filter>('all')
  const [page, setPage] = useState(1)

  const invoices = useQuery({
    queryKey: key('invoices', kind, filter, customerId, page),
    queryFn: () => {
      const query = new URLSearchParams({
        kind,
        limit: String(PAGE_SIZE),
        offset: String((page - 1) * PAGE_SIZE),
      })
      if (filter !== 'all') query.set('status', filter)
      if (customerId) query.set('customer_id', customerId)
      return apiFetch<InvoicePage>(`/sales/invoices?${query.toString()}`)
    },
    placeholderData: keepPreviousData,
  })
  const pages = Math.ceil((invoices.data?.total ?? 0) / PAGE_SIZE)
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
              setKind(value as InvoiceKind)
              setPage(1)
            }}
            data={[
              { value: 'invoice', label: 'Invoices' },
              { value: 'credit_note', label: 'Credit notes' },
            ]}
          />
          <SegmentedControl
            aria-label="Show invoices"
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
            aria-label="Customer"
            value={customerId}
            onChange={(event) => {
              const value = event.currentTarget.value
              setParams(value ? { customer: value } : {}, { replace: true })
              setPage(1)
            }}
            data={[
              { value: '', label: 'All customers' },
              ...(customers.data ?? []).map((c) => ({ value: String(c.id), label: c.name })),
            ]}
          />
        </Group>
        {can(organisation, 'sales', 'draft') && (
          <Button
            component={Link}
            to={kind === 'invoice' ? '/sales/invoices/new' : '/sales/credit-notes/new'}
          >
            New {kindName(kind)}
          </Button>
        )}
      </Group>

      <FormError error={invoices.error} />
      {invoices.isPending && <Loader aria-label="Loading invoices" />}
      {invoices.data?.items.length === 0 && (
        <Text c="dimmed">
          {filter === 'all' && !customerId ? `No ${kindName(kind)}s yet.` : 'Nothing matches.'}
        </Text>
      )}
      {invoices.data && invoices.data.items.length > 0 && (
        <Table.ScrollContainer minWidth={760}>
          <Table verticalSpacing="sm" highlightOnHover>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Number</Table.Th>
                <Table.Th>Customer</Table.Th>
                <Table.Th>Date</Table.Th>
                {kind === 'invoice' && <Table.Th>Due</Table.Th>}
                <Table.Th ta="right">Total</Table.Th>
                <Table.Th ta="right">{kind === 'invoice' ? 'Owed' : 'Credit left'}</Table.Th>
                <Table.Th>Status</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {invoices.data.items.map((invoice) => {
                const state = invoiceState(invoice)
                return (
                  <Table.Tr key={invoice.id}>
                    <Table.Td>
                      <Anchor component={Link} to={`/sales/invoices/${invoice.id}`}>
                        {invoiceLabel(invoice)}
                      </Anchor>
                    </Table.Td>
                    <Table.Td>{invoice.customer_name}</Table.Td>
                    <Table.Td>{formatDate(invoice.invoice_date)}</Table.Td>
                    {kind === 'invoice' && <Table.Td>{formatDate(invoice.due_date)}</Table.Td>}
                    <Table.Td ta="right">{money(invoice.total, invoice.currency)}</Table.Td>
                    <Table.Td ta="right">
                      {invoice.status === 'posted' ? money(invoice.balance, invoice.currency) : ''}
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
