import { Anchor, Table } from '@mantine/core'
import { Link } from 'react-router'

import type { ReportLine } from '../../api/ledger-types.ts'

interface Props {
  title: string
  lines: ReportLine[]
  /** Extra rows that are not accounts, such as profit not yet closed. */
  extra?: { label: string; amount: string }[]
  totalLabel: string
  total: string
  money: (amount: string) => string
}

/** One block of a statement: a heading, its accounts, and a total. */
export function ReportSection({ title, lines, extra = [], totalLabel, total, money }: Props) {
  return (
    <Table.Tbody>
      <Table.Tr>
        <Table.Th colSpan={3} bg="var(--mantine-color-default-hover)">
          {title}
        </Table.Th>
      </Table.Tr>
      {lines.map((line) => (
        <Table.Tr key={line.account_id}>
          <Table.Td w={120}>{line.code}</Table.Td>
          <Table.Td>
            <Anchor component={Link} to={`/ledger/accounts/${line.account_id}`}>
              {line.name}
            </Anchor>
          </Table.Td>
          <Table.Td ta="right">{money(line.amount)}</Table.Td>
        </Table.Tr>
      ))}
      {extra.map((row) => (
        <Table.Tr key={row.label}>
          <Table.Td />
          <Table.Td>{row.label}</Table.Td>
          <Table.Td ta="right">{money(row.amount)}</Table.Td>
        </Table.Tr>
      ))}
      <Table.Tr>
        <Table.Th colSpan={2}>{totalLabel}</Table.Th>
        <Table.Th ta="right">{money(total)}</Table.Th>
      </Table.Tr>
    </Table.Tbody>
  )
}
