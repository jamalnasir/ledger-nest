import { Alert, Anchor, Button, FileInput, Group, List, Loader, Stack, Table, Text } from '@mantine/core'
import { useMutation } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useNavigate } from 'react-router'

import type { DocumentProposal } from '../../api/ai-types.ts'
import { apiFetch } from '../../api/client.ts'
import { can } from '../../api/types.ts'
import { FormError } from '../../components/FormError.tsx'
import { todayIso } from '../../utils/dates.ts'
import { fromUnits, multiplyUnits, toUnits } from '../../utils/decimal.ts'
import { formatMoney } from '../../utils/money.ts'
import { useOrganisation } from '../auth/auth-context.ts'
import { useAccounts } from '../ledger/ledger-api.ts'
import { useTaxRates } from '../sales/sales-api.ts'
import { fileToBase64, useAiStatus } from './ai-api.ts'

const shown = (value: string) => fromUnits(toUnits(value))

/** Reads a vendor's bill or a receipt with AI and opens it as a draft to check. */
export function ReadDocumentPage() {
  const organisation = useOrganisation()
  const navigate = useNavigate()
  const status = useAiStatus()
  const accounts = useAccounts()
  const taxRates = useTaxRates()
  const [file, setFile] = useState<File | null>(null)
  const money = (value: string) => formatMoney(value, organisation.base_currency)

  const read = useMutation({
    mutationFn: async (chosen: File) =>
      apiFetch<DocumentProposal>('/ai/documents/read', {
        method: 'POST',
        body: {
          filename: chosen.name,
          media_type: chosen.type || 'application/pdf',
          data: await fileToBase64(chosen),
        },
      }),
  })
  const proposal = read.data

  if (status.isPending) return <Loader aria-label="Loading" />
  if (!status.data?.enabled) {
    return (
      <Alert color="blue" variant="light" title="AI is not on for this company" maw={640}>
        Reading documents needs an AI provider.{' '}
        {organisation.role === 'owner' || organisation.role === 'admin' ? (
          <>
            Connect one and allow it under <Anchor component={Link} to="/settings/ai">Settings, AI</Anchor>.
          </>
        ) : (
          'An admin can connect one and allow it under Settings, AI.'
        )}
      </Alert>
    )
  }

  const accountName = (id: number | null) => {
    const account = accounts.data?.find((a) => a.id === id)
    return account ? `${account.code} ${account.name}` : ''
  }
  const rateName = (id: number | null) => taxRates.data?.find((r) => r.id === id)?.name ?? ''
  const lines = (proposal?.lines ?? []).map((line) => ({
    description: line.description,
    quantity: shown(line.quantity).replace(/\.00$/, ''),
    unit_price: shown(line.unit_price),
    account_id: line.account_id === null ? '' : String(line.account_id),
    tax_rate_id: line.tax_rate_id === null ? '' : String(line.tax_rate_id),
    item_id: '',
    warehouse_id: '',
  }))
  const openAsBill = () =>
    navigate('/purchases/bills/new', {
      state: {
        prefill: {
          vendor_id: proposal?.vendor_id ? String(proposal.vendor_id) : '',
          bill_date: proposal?.document_date ?? todayIso(),
          due_date: proposal?.due_date ?? '',
          reference: proposal?.document_number ?? '',
          prices_include_tax: proposal?.prices_include_tax ?? false,
          ...(lines.length > 0 ? { lines } : {}),
        },
      },
    })
  const openAsExpense = () =>
    navigate('/purchases/expenses/new', {
      state: {
        prefill: {
          vendor_id: proposal?.vendor_id ? String(proposal.vendor_id) : '',
          payee: proposal?.vendor_id ? '' : (proposal?.vendor_name ?? ''),
          expense_date: proposal?.document_date ?? todayIso(),
          reference: proposal?.document_number ?? '',
          prices_include_tax: proposal?.prices_include_tax ?? true,
          ...(lines.length > 0
            ? {
                lines: (proposal?.lines ?? []).map((line, index) => ({
                  description: line.description,
                  account_id: lines[index].account_id,
                  tax_rate_id: lines[index].tax_rate_id,
                  // An expense line is one amount: quantity times price.
                  amount: fromUnits(multiplyUnits(toUnits(line.quantity), toUnits(line.unit_price), 4)),
                })),
              }
            : {}),
        },
      },
    })

  return (
    <Stack>
      <Text c="dimmed" maw={640}>
        Upload a vendor’s bill or a receipt. AI reads it and proposes what to enter; you check
        it in the usual form and save it yourself. The file is sent to{' '}
        {status.data.provider === 'fake' ? 'a stand-in that calls nobody' : 'your AI provider'} and
        is not kept here.
      </Text>
      <FormError error={read.error} />
      <Group align="flex-end">
        <FileInput
          label="Bill or receipt"
          description="A PDF, or a PNG, JPEG or WebP picture, up to 8 MB."
          placeholder="Choose a file"
          accept="application/pdf,image/png,image/jpeg,image/webp"
          w={320}
          value={file}
          onChange={(chosen) => {
            setFile(chosen)
            read.reset()
          }}
        />
        <Button disabled={!file} loading={read.isPending} onClick={() => file && read.mutate(file)}>
          Read it
        </Button>
      </Group>

      {proposal && (
        <Stack>
          <Text fw={600}>
            {proposal.vendor_name ?? 'Unknown vendor'}
            {proposal.document_number && ` · ${proposal.document_number}`}
            {proposal.document_date && ` · ${proposal.document_date}`}
            {proposal.total && ` · ${money(proposal.total)}`}
          </Text>
          {proposal.possible_duplicates.length > 0 && (
            <Alert color="red" variant="light" title="This may already be in your books">
              <List size="sm">
                {proposal.possible_duplicates.map((item) => (
                  <List.Item key={`${item.kind}-${item.id}`}>
                    <Anchor
                      component={Link}
                      to={`/purchases/${item.kind === 'bill' ? 'bills' : 'expenses'}/${item.id}`}
                    >
                      {item.label === 'draft' ? `A draft ${item.kind}` : item.label}
                    </Anchor>
                    : {item.reason}
                  </List.Item>
                ))}
              </List>
            </Alert>
          )}
          {proposal.warnings.length > 0 && (
            <Alert color="yellow" variant="light" title="Check before you save">
              <List size="sm">
                {proposal.warnings.map((warning) => (
                  <List.Item key={warning}>{warning}</List.Item>
                ))}
              </List>
            </Alert>
          )}
          {proposal.lines.length > 0 && (
            <Table.ScrollContainer minWidth={640}>
              <Table verticalSpacing="xs" aria-label="What was read">
                <Table.Thead>
                  <Table.Tr>
                    <Table.Th>Description</Table.Th>
                    <Table.Th>Account</Table.Th>
                    <Table.Th>Tax</Table.Th>
                    <Table.Th ta="right">Quantity</Table.Th>
                    <Table.Th ta="right">Unit price</Table.Th>
                  </Table.Tr>
                </Table.Thead>
                <Table.Tbody>
                  {proposal.lines.map((line, index) => (
                    <Table.Tr key={index}>
                      <Table.Td>{line.description}</Table.Td>
                      <Table.Td c={line.account_id === null ? 'dimmed' : undefined}>
                        {accountName(line.account_id) || 'Choose in the form'}
                      </Table.Td>
                      <Table.Td>{rateName(line.tax_rate_id)}</Table.Td>
                      <Table.Td ta="right">{shown(line.quantity).replace(/\.00$/, '')}</Table.Td>
                      <Table.Td ta="right">{money(line.unit_price)}</Table.Td>
                    </Table.Tr>
                  ))}
                </Table.Tbody>
              </Table>
            </Table.ScrollContainer>
          )}
          <Group>
            <Button
              variant={proposal.suggested_kind === 'bill' ? 'filled' : 'default'}
              onClick={() => void openAsBill()}
            >
              Open as a draft bill
            </Button>
            {can(organisation, 'purchases', 'post') && (
              <Button
                variant={proposal.suggested_kind === 'expense' ? 'filled' : 'default'}
                onClick={() => void openAsExpense()}
              >
                Open as an expense
              </Button>
            )}
          </Group>
          <Text c="dimmed" size="sm">
            {proposal.suggested_kind === 'expense'
              ? 'It looks already paid, so an expense fits. '
              : 'It looks still to pay, so a bill fits. '}
            Nothing is saved until you save it in the form.
          </Text>
        </Stack>
      )}
    </Stack>
  )
}
