import {
  Anchor,
  Group,
  Loader,
  NativeSelect,
  Stack,
  Table,
  Text,
  TextInput,
  Title,
} from '@mantine/core'
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useParams } from 'react-router'

import { apiFetch } from '../../api/client.ts'
import type { CustomerStatement, CustomerStatementLine } from '../../api/sales-types.ts'
import { FormError } from '../../components/FormError.tsx'
import { ReportActions } from '../../components/ReportActions.tsx'
import { csvAmount, downloadCsv } from '../../utils/csv.ts'
import { formatDate, todayIso } from '../../utils/dates.ts'
import { formatMoney } from '../../utils/money.ts'
import { useOrganisation } from '../auth/auth-context.ts'
import { invoiceLabel, paymentLabel, useSalesKey } from './sales-api.ts'

function describe(line: CustomerStatementLine): { label: string; path: string } {
  if (line.kind === 'payment') {
    return {
      label: `Payment ${paymentLabel(line)}`,
      path: `/sales/payments/${line.document_id}`,
    }
  }
  const name = line.kind === 'credit_note' ? 'Credit note' : 'Invoice'
  return {
    label: `${name} ${invoiceLabel({ number: line.number, kind: line.kind })}`,
    path: `/sales/invoices/${line.document_id}`,
  }
}

/** A customer's account between two dates, to print or send to them. */
export function CustomerStatementPage() {
  const { customerId } = useParams()
  const organisation = useOrganisation()
  const key = useSalesKey()
  const [from, setFrom] = useState(() => `${todayIso().slice(0, 4)}-01-01`)
  const [to, setTo] = useState(todayIso)
  const valid = from !== '' && to !== '' && from <= to
  // Empty: the company's own currency, or the customer's only one.
  const [currency, setCurrency] = useState('')

  const statement = useQuery({
    queryKey: key('statement', customerId, from, to, currency),
    queryFn: () =>
      apiFetch<CustomerStatement>(
        `/sales/customers/${customerId}/statement?date_from=${from}&date_to=${to}${currency ? `&currency=${currency}` : ''}`,
      ),
    enabled: valid,
  })
  const data = statement.data
  const money = (value: string) =>
    formatMoney(value, data?.currency ?? organisation.base_currency)

  const download = () => {
    if (!data) return
    downloadCsv(`statement-${data.customer_name}-${from}-to-${to}.csv`, [
      ['Date', 'Document', 'Reference', 'Amount', 'Balance'],
      [from, 'Opening balance', '', '', csvAmount(data.opening_balance)],
      ...data.lines.map((line) => [
        line.line_date,
        describe(line).label,
        line.reference,
        csvAmount(line.amount),
        csvAmount(line.balance),
      ]),
      [to, 'Closing balance', '', '', csvAmount(data.closing_balance)],
    ])
  }

  return (
    <Stack>
      <Group justify="space-between" align="flex-end">
        <div>
          <Anchor component={Link} to="/sales/customers" size="sm" className="no-print">
            All customers
          </Anchor>
          <Title order={3}>Statement{data ? ` for ${data.customer_name}` : ''}</Title>
          <Text c="dimmed">
            From {organisation.name}
            {valid && ` · ${formatDate(from)} to ${formatDate(to)}`}
          </Text>
        </div>
        <Group align="flex-end" className="no-print">
          {data && data.currencies.length > 1 && (
            <NativeSelect
              label="Currency"
              data={data.currencies}
              value={data.currency}
              onChange={(event) => setCurrency(event.currentTarget.value)}
            />
          )}
          <TextInput
            label="From"
            type="date"
            value={from}
            onChange={(event) => setFrom(event.currentTarget.value)}
          />
          <TextInput
            label="To"
            type="date"
            value={to}
            error={from !== '' && to !== '' && from > to ? 'Before the start date' : undefined}
            onChange={(event) => setTo(event.currentTarget.value)}
          />
        </Group>
      </Group>
      <ReportActions onDownload={download} disabled={!data} />

      <FormError error={statement.error} />
      {statement.isPending && valid && <Loader aria-label="Loading statement" />}
      {data && (
        <Table.ScrollContainer minWidth={560}>
          <Table verticalSpacing="sm">
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Date</Table.Th>
                <Table.Th>Document</Table.Th>
                <Table.Th>Reference</Table.Th>
                <Table.Th ta="right">Amount</Table.Th>
                <Table.Th ta="right">Balance</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              <Table.Tr>
                <Table.Td>{formatDate(data.date_from)}</Table.Td>
                <Table.Td colSpan={3}>Opening balance</Table.Td>
                <Table.Td ta="right">{money(data.opening_balance)}</Table.Td>
              </Table.Tr>
              {data.lines.map((line) => {
                const { label, path } = describe(line)
                return (
                  <Table.Tr key={`${line.kind}-${line.document_id}`}>
                    <Table.Td>{formatDate(line.line_date)}</Table.Td>
                    <Table.Td>
                      <Anchor component={Link} to={path}>
                        {label}
                      </Anchor>
                    </Table.Td>
                    <Table.Td>{line.reference}</Table.Td>
                    <Table.Td ta="right">{money(line.amount)}</Table.Td>
                    <Table.Td ta="right">{money(line.balance)}</Table.Td>
                  </Table.Tr>
                )
              })}
            </Table.Tbody>
            <Table.Tfoot>
              <Table.Tr>
                <Table.Th colSpan={4}>
                  {data.closing_balance.startsWith('-')
                    ? 'In credit on ' + formatDate(data.date_to)
                    : 'Owed on ' + formatDate(data.date_to)}
                </Table.Th>
                <Table.Th ta="right">{money(data.closing_balance.replace('-', ''))}</Table.Th>
              </Table.Tr>
            </Table.Tfoot>
          </Table>
        </Table.ScrollContainer>
      )}
    </Stack>
  )
}
