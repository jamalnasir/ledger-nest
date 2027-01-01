import { Alert, Anchor, Button, Group, Loader, Stack, Table, Text, TextInput } from '@mantine/core'
import { useMutation, useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router'

import { apiFetch } from '../../api/client.ts'
import type { BankAccount, Reconciliation, ReconciliationReport } from '../../api/banking-types.ts'
import { roleAtLeast } from '../../api/types.ts'
import { FormError } from '../../components/FormError.tsx'
import { formatDate, todayIso } from '../../utils/dates.ts'
import { formatMoney } from '../../utils/money.ts'
import { useOrganisation } from '../auth/auth-context.ts'
import { entryLabel } from '../ledger/ledger-api.ts'
import { useBankingKey, useRefreshBanking } from './banking-api.ts'

const SIGNED = /^-?\d{1,15}(\.\d{1,4})?$/

/** Compares a statement's closing balance with the books, and records that they agree. */
export function ReconcilePanel({ bank }: { bank: BankAccount }) {
  const organisation = useOrganisation()
  const key = useBankingKey()
  const refresh = useRefreshBanking()
  const canFinish = roleAtLeast(organisation.role, 'accountant')
  const isAdmin = roleAtLeast(organisation.role, 'admin')
  const [statementDate, setStatementDate] = useState(todayIso)
  const [closing, setClosing] = useState('')
  const money = (value: string) => formatMoney(value, organisation.base_currency)
  const base = `/banking/accounts/${bank.id}`

  const report = useQuery({
    queryKey: key('reconciliation-report', bank.id, statementDate),
    queryFn: () =>
      apiFetch<ReconciliationReport>(`${base}/reconciliation-report?as_of=${statementDate}`),
    enabled: statementDate !== '',
  })
  const history = useQuery({
    queryKey: key('reconciliations', bank.id),
    queryFn: () => apiFetch<Reconciliation[]>(`${base}/reconciliations`),
  })
  const finish = useMutation({
    mutationFn: () =>
      apiFetch(`${base}/reconciliations`, {
        method: 'POST',
        body: { statement_date: statementDate, statement_balance: closing.trim() },
      }),
    onSuccess: async () => {
      setClosing('')
      await refresh()
    },
  })
  const undo = useMutation({
    mutationFn: () => apiFetch(`${base}/reconciliations/latest`, { method: 'DELETE' }),
    onSuccess: refresh,
  })

  const data = report.data
  const closingValid = SIGNED.test(closing.trim())
  // Compared as numbers, so "897" and "897.0000" are the same.
  const agrees =
    data !== undefined && closingValid && Number(closing) === Number(data.statement_balance)
  const ready = agrees && data.not_in_ledger.length === 0

  return (
    <Stack>
      <Text c="dimmed" maw={640}>
        Enter the date and closing balance printed on a bank statement. When every statement
        line up to that date is matched and the lines add up to the closing balance, the
        reconciliation can be finished, which locks those lines.
      </Text>
      <Group align="flex-end">
        <TextInput
          label="Statement date"
          type="date"
          value={statementDate}
          onChange={(event) => setStatementDate(event.currentTarget.value)}
        />
        <TextInput
          label="Closing balance on the statement"
          inputMode="decimal"
          value={closing}
          onChange={(event) => setClosing(event.currentTarget.value)}
          error={closing !== '' && !closingValid ? 'Use an amount like 1250.00' : undefined}
        />
        {canFinish && (
          <Button disabled={!ready} loading={finish.isPending} onClick={() => finish.mutate()}>
            Finish reconciliation
          </Button>
        )}
      </Group>
      <FormError error={report.error ?? finish.error ?? undo.error} />
      {report.isPending && statementDate !== '' && <Loader aria-label="Loading reconciliation" />}

      {data && (
        <>
          {closingValid && !agrees && (
            <Alert color="yellow" variant="light">
              The statement lines up to this date add up to {money(data.statement_balance)}, not
              the closing balance you entered. Lines are missing, or the first line does not
              carry the opening balance.
            </Alert>
          )}
          {data.not_in_ledger.length > 0 && (
            <Alert color="yellow" variant="light">
              {data.not_in_ledger.length} statement{' '}
              {data.not_in_ledger.length === 1 ? 'line is' : 'lines are'} not in the books by
              this date. Match them on the Statement lines tab.
            </Alert>
          )}
          {ready && (
            <Alert color="green" variant="light">
              The statement and the books agree. The reconciliation can be finished.
            </Alert>
          )}

          <Table verticalSpacing="xs" maw={560}>
            <Table.Tbody>
              <Table.Tr>
                <Table.Td>Statement lines up to {formatDate(data.as_of)}</Table.Td>
                <Table.Td ta="right">{money(data.statement_balance)}</Table.Td>
              </Table.Tr>
              <Table.Tr>
                <Table.Td>Add: in the books, not yet on the statement</Table.Td>
                <Table.Td ta="right">{money(data.outstanding_total)}</Table.Td>
              </Table.Tr>
              <Table.Tr>
                <Table.Td>Less: on the statement, not yet in the books</Table.Td>
                <Table.Td ta="right">{money(data.not_in_ledger_total)}</Table.Td>
              </Table.Tr>
              <Table.Tr>
                <Table.Th>Balance in the books</Table.Th>
                <Table.Th ta="right">{money(data.ledger_balance)}</Table.Th>
              </Table.Tr>
            </Table.Tbody>
          </Table>

          {data.outstanding.length > 0 && (
            <div>
              <Text fw={600}>In the books, not yet on the statement</Text>
              <Text c="dimmed" size="sm">
                Usually payments that have not cleared yet. They stay here until a statement
                line is matched to them.
              </Text>
              <Table verticalSpacing="xs">
                <Table.Tbody>
                  {data.outstanding.map((item) => (
                    <Table.Tr key={item.journal_line_id}>
                      <Table.Td>{formatDate(item.entry_date)}</Table.Td>
                      <Table.Td>
                        <Anchor component={Link} to={`/ledger/entries/${item.entry_id}`}>
                          {entryLabel({ number: item.entry_number })}
                        </Anchor>{' '}
                        {item.description}
                      </Table.Td>
                      <Table.Td ta="right">{money(item.amount)}</Table.Td>
                    </Table.Tr>
                  ))}
                </Table.Tbody>
              </Table>
            </div>
          )}
        </>
      )}

      <div>
        <Text fw={600}>Finished reconciliations</Text>
        {history.data?.length === 0 && <Text c="dimmed">None yet.</Text>}
        {history.data && history.data.length > 0 && (
          <Table verticalSpacing="xs" maw={640}>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Statement date</Table.Th>
                <Table.Th ta="right">Statement balance</Table.Th>
                <Table.Th ta="right">Balance in the books</Table.Th>
                <Table.Th />
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {history.data.map((item, index) => (
                <Table.Tr key={item.id}>
                  <Table.Td>{formatDate(item.statement_date)}</Table.Td>
                  <Table.Td ta="right">{money(item.statement_balance)}</Table.Td>
                  <Table.Td ta="right">{money(item.ledger_balance)}</Table.Td>
                  <Table.Td ta="right">
                    {index === 0 && isAdmin && (
                      <Button
                        variant="subtle"
                        color="red"
                        size="compact-sm"
                        loading={undo.isPending}
                        onClick={() => undo.mutate()}
                      >
                        Undo
                      </Button>
                    )}
                  </Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        )}
      </div>
    </Stack>
  )
}
