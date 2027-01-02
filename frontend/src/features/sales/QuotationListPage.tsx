import { Anchor, Badge, Button, Group, Loader, Pagination, Table, Text } from '@mantine/core'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router'

import { apiFetch } from '../../api/client.ts'
import type { QuotationPage } from '../../api/quotation-types.ts'
import { can } from '../../api/types.ts'
import { FormError } from '../../components/FormError.tsx'
import { formatDate, todayIso } from '../../utils/dates.ts'
import { formatMoney } from '../../utils/money.ts'
import { useOrganisation } from '../auth/auth-context.ts'
import { QUOTATION_COLORS, quotationLabel } from './quotations.ts'
import { useSalesKey } from './sales-api.ts'

const PAGE_SIZE = 25

export function QuotationListPage() {
  const organisation = useOrganisation()
  const key = useSalesKey()
  const [page, setPage] = useState(1)
  const quotations = useQuery({
    queryKey: key('quotations', page),
    queryFn: () =>
      apiFetch<QuotationPage>(
        `/sales/quotations?limit=${PAGE_SIZE}&offset=${(page - 1) * PAGE_SIZE}&today=${todayIso()}`,
      ),
    placeholderData: keepPreviousData,
  })
  const pages = Math.ceil((quotations.data?.total ?? 0) / PAGE_SIZE)

  return (
    <>
      <Group justify="space-between">
        <Text c="dimmed" maw={560}>
          Prices you have offered to customers. A quotation records nothing in the books; when
          the customer agrees, turn it into an invoice.
        </Text>
        {can(organisation, 'sales', 'draft') && (
          <Button component={Link} to="/sales/quotations/new">
            New quotation
          </Button>
        )}
      </Group>

      <FormError error={quotations.error} />
      {quotations.isPending && <Loader aria-label="Loading quotations" />}
      {quotations.data?.items.length === 0 && <Text c="dimmed">No quotations yet.</Text>}
      {quotations.data && quotations.data.items.length > 0 && (
        <Table.ScrollContainer minWidth={640}>
          <Table verticalSpacing="sm" highlightOnHover>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Quotation</Table.Th>
                <Table.Th>Customer</Table.Th>
                <Table.Th>Date</Table.Th>
                <Table.Th>Valid until</Table.Th>
                <Table.Th ta="right">Total</Table.Th>
                <Table.Th>Status</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {quotations.data.items.map((quotation) => (
                <Table.Tr key={quotation.id}>
                  <Table.Td>
                    <Anchor component={Link} to={`/sales/quotations/${quotation.id}`}>
                      {quotationLabel(quotation)}
                    </Anchor>
                  </Table.Td>
                  <Table.Td>{quotation.customer_name}</Table.Td>
                  <Table.Td>{formatDate(quotation.quotation_date)}</Table.Td>
                  <Table.Td>{quotation.valid_until ? formatDate(quotation.valid_until) : ''}</Table.Td>
                  <Table.Td ta="right">
                    {formatMoney(quotation.total, organisation.base_currency)}
                  </Table.Td>
                  <Table.Td>
                    <Badge color={QUOTATION_COLORS[quotation.status]} variant="light">
                      {quotation.status}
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
