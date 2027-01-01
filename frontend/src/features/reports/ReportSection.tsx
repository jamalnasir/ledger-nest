import { Anchor, Table } from '@mantine/core'
import { Link } from 'react-router'

import type { ReportLine } from '../../api/ledger-types.ts'
import { mergeLines } from './report-lines.ts'

interface Props {
  title: string
  lines: ReportLine[]
  /** The same section for a comparison period. Given: a second amount column is shown. */
  previous?: ReportLine[]
  /** Extra rows that are not accounts, such as profit not yet closed. */
  extra?: { label: string; amount: string; previous?: string }[]
  totalLabel: string
  total: string
  previousTotal?: string
  money: (amount: string) => string
}

/** One block of a statement: a heading, its accounts, and a total. */
export function ReportSection(props: Props) {
  const { title, lines, previous, extra = [], totalLabel, total, previousTotal, money } = props
  const compared = previous !== undefined
  return (
    <Table.Tbody>
      <Table.Tr>
        <Table.Th colSpan={compared ? 4 : 3} bg="var(--mantine-color-default-hover)">
          {title}
        </Table.Th>
      </Table.Tr>
      {mergeLines(lines, previous).map((line) => (
        <Table.Tr key={line.account_id}>
          <Table.Td w={120}>{line.code}</Table.Td>
          <Table.Td>
            <Anchor component={Link} to={`/ledger/accounts/${line.account_id}`}>
              {line.name}
            </Anchor>
          </Table.Td>
          <Table.Td ta="right">{money(line.amount)}</Table.Td>
          {compared && (
            <Table.Td ta="right" c="dimmed">
              {money(line.previous)}
            </Table.Td>
          )}
        </Table.Tr>
      ))}
      {extra.map((row) => (
        <Table.Tr key={row.label}>
          <Table.Td />
          <Table.Td>{row.label}</Table.Td>
          <Table.Td ta="right">{money(row.amount)}</Table.Td>
          {compared && (
            <Table.Td ta="right" c="dimmed">
              {money(row.previous ?? '0')}
            </Table.Td>
          )}
        </Table.Tr>
      ))}
      <Table.Tr>
        <Table.Th colSpan={2}>{totalLabel}</Table.Th>
        <Table.Th ta="right">{money(total)}</Table.Th>
        {compared && (
          <Table.Th ta="right" c="dimmed">
            {money(previousTotal ?? '0')}
          </Table.Th>
        )}
      </Table.Tr>
    </Table.Tbody>
  )
}
