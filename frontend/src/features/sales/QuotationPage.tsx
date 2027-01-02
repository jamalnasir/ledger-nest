import { Anchor, Badge, Button, Group, Loader, Stack, Table, Text, Title } from '@mantine/core'
import { useMutation, useQuery } from '@tanstack/react-query'
import { Link, useNavigate, useParams } from 'react-router'

import { apiDownload, apiFetch } from '../../api/client.ts'
import type { Quotation } from '../../api/quotation-types.ts'
import type { Invoice } from '../../api/sales-types.ts'
import { can } from '../../api/types.ts'
import { FormError } from '../../components/FormError.tsx'
import { formatDate, todayIso } from '../../utils/dates.ts'
import { fromUnits, toUnits } from '../../utils/decimal.ts'
import { formatMoney } from '../../utils/money.ts'
import { useOrganisation } from '../auth/auth-context.ts'
import { QUOTATION_COLORS, quotationLabel } from './quotations.ts'
import { percentLabel, useRefreshSales, useSalesKey } from './sales-api.ts'

/** One quotation: what was offered, where it stands, and the way on to an invoice. */
export function QuotationPage() {
  const { quotationId } = useParams()
  const organisation = useOrganisation()
  const navigate = useNavigate()
  const key = useSalesKey()
  const refresh = useRefreshSales()
  const path = `/sales/quotations/${quotationId}`
  const canEdit = can(organisation, 'sales', 'draft')

  const quotation = useQuery({
    queryKey: key('quotation', quotationId),
    queryFn: () => apiFetch<Quotation>(`${path}?today=${todayIso()}`),
  })
  const act = useMutation({
    mutationFn: (action: 'send' | 'accept' | 'decline') =>
      apiFetch<Quotation>(`${path}/${action}`, { method: 'POST' }),
    onSuccess: refresh,
  })
  const invoice = useMutation({
    mutationFn: () => apiFetch<Invoice>(`${path}/invoice`, { method: 'POST' }),
    onSuccess: async (created) => {
      await refresh()
      await navigate(`/sales/invoices/${created.id}/edit`)
    },
  })
  const pdf = useMutation({
    mutationFn: (name: string) => apiDownload(`${path}/pdf`, `${name}.pdf`),
  })
  const remove = useMutation({
    mutationFn: () => apiFetch(path, { method: 'DELETE' }),
    onSuccess: async () => {
      await navigate('/sales/quotations')
      await refresh()
    },
  })

  if (quotation.isPending) return <Loader aria-label="Loading quotation" />
  if (quotation.error) return <FormError error={quotation.error} />
  const data = quotation.data
  const money = (value: string) => formatMoney(value, organisation.base_currency)
  const label = quotationLabel(data)
  // With the customer, whatever they have answered so far.
  const open = ['sent', 'expired', 'accepted', 'declined'].includes(data.status)

  return (
    <Stack>
      <Group justify="space-between" align="flex-start">
        <div>
          <Group gap="sm">
            <Title order={3}>{data.status === 'draft' ? 'Draft quotation' : `Quotation ${label}`}</Title>
            <Badge color={QUOTATION_COLORS[data.status]} variant="light">
              {data.status}
            </Badge>
          </Group>
          <Text>
            {data.customer_name} · {formatDate(data.quotation_date)}
            {data.valid_until && ` · valid until ${formatDate(data.valid_until)}`}
          </Text>
          {data.reference && <Text c="dimmed">Reference: {data.reference}</Text>}
          {data.invoice_id !== null && (
            <Text c="dimmed">
              Turned into{' '}
              <Anchor component={Link} to={`/sales/invoices/${data.invoice_id}`}>
                an invoice
              </Anchor>
              .
            </Text>
          )}
        </div>
        <Group>
          <Button variant="default" loading={pdf.isPending} onClick={() => pdf.mutate(label)}>
            Download PDF
          </Button>
          {data.status === 'draft' && canEdit && (
            <>
              <Button variant="default" component={Link} to={`/sales/quotations/${data.id}/edit`}>
                Edit
              </Button>
              <Button
                variant="subtle"
                color="red"
                loading={remove.isPending}
                onClick={() => remove.mutate()}
              >
                Delete
              </Button>
              <Button loading={act.isPending} onClick={() => act.mutate('send')}>
                Mark as sent
              </Button>
            </>
          )}
          {open && canEdit && (
            <>
              {data.status !== 'declined' && (
                <Button
                  variant="subtle"
                  color="red"
                  loading={act.isPending}
                  onClick={() => act.mutate('decline')}
                >
                  Declined
                </Button>
              )}
              {data.status !== 'accepted' && (
                <Button variant="default" loading={act.isPending} onClick={() => act.mutate('accept')}>
                  Accepted
                </Button>
              )}
              {data.status !== 'declined' && (
                <Button loading={invoice.isPending} onClick={() => invoice.mutate()}>
                  Turn into an invoice
                </Button>
              )}
            </>
          )}
        </Group>
      </Group>

      <FormError error={act.error ?? invoice.error ?? pdf.error ?? remove.error} />

      <Table.ScrollContainer minWidth={620}>
        <Table verticalSpacing="sm">
          <Table.Thead>
            <Table.Tr>
              <Table.Th>Description</Table.Th>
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
                <Table.Td ta="right">{fromUnits(toUnits(line.quantity)).replace(/\.00$/, '')}</Table.Td>
                <Table.Td ta="right">{money(line.unit_price)}</Table.Td>
                <Table.Td ta="right">
                  {line.tax_rate_id === null ? '' : percentLabel(line.tax_percent)}
                </Table.Td>
                <Table.Td ta="right">{money(line.amount)}</Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      </Table.ScrollContainer>
      <Group justify="flex-end">
        <Table w={280} withRowBorders={false} verticalSpacing={4} aria-label="Quotation totals">
          <Table.Tbody>
            <Table.Tr>
              <Table.Td>Subtotal</Table.Td>
              <Table.Td ta="right">{money(data.subtotal)}</Table.Td>
            </Table.Tr>
            <Table.Tr>
              <Table.Td>Tax</Table.Td>
              <Table.Td ta="right">{money(data.tax_total)}</Table.Td>
            </Table.Tr>
            <Table.Tr>
              <Table.Th>Total</Table.Th>
              <Table.Th ta="right">{money(data.total)}</Table.Th>
            </Table.Tr>
          </Table.Tbody>
        </Table>
      </Group>

      {data.notes && (
        <div>
          <Text fw={600}>Notes</Text>
          <Text style={{ whiteSpace: 'pre-wrap' }}>{data.notes}</Text>
        </div>
      )}
    </Stack>
  )
}
