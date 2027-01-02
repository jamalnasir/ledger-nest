import { Button, Group, Loader, NumberInput, Stack, Table, Text, TextInput, Title } from '@mantine/core'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'

import { apiFetch } from '../../api/client.ts'
import type { Numbering } from '../../api/ledger-types.ts'
import { can } from '../../api/types.ts'
import { FormError } from '../../components/FormError.tsx'
import { formatNumber } from '../../utils/numbering.ts'
import { useAuth, useOrganisation } from '../auth/auth-context.ts'
import { useLedgerKey } from '../ledger/ledger-api.ts'

/** How the company's invoices, bills, payments and orders are numbered. */
export function NumberingPage() {
  const organisation = useOrganisation()
  const { company, reloadOrganisations } = useAuth()
  const queryClient = useQueryClient()
  const queryKey = useLedgerKey()('numbering')
  const canEdit = can(organisation, 'ledger', 'admin')
  const numbering = useQuery({
    queryKey,
    queryFn: () => apiFetch<Numbering[]>('/ledger/numbering'),
  })
  // Only the rows that were changed; the rest come from the server.
  const [edits, setEdits] = useState<Record<string, Partial<Numbering>>>({})
  const rows = (numbering.data ?? []).map((row) => ({ ...row, ...edits[row.name] }))
  const edit = (name: string, change: Partial<Numbering>) =>
    setEdits((current) => ({ ...current, [name]: { ...current[name], ...change } }))

  const save = useMutation({
    mutationFn: () =>
      apiFetch<Numbering[]>('/ledger/numbering', {
        method: 'PUT',
        body: rows
          .filter((row) => edits[row.name])
          .map(({ name, prefix, padding, next_number }) => ({ name, prefix, padding, next_number })),
      }),
    onSuccess: async (data) => {
      setEdits({})
      queryClient.setQueryData(queryKey, data)
      // The company carries the formats that every label on screen is drawn with.
      await reloadOrganisations()
    },
  })

  return (
    <Stack>
      <div>
        <Title order={2}>Document numbers</Title>
        <Text c="dimmed" maw={640}>
          How documents of {company?.name ?? organisation.name} are numbered. A next number
          can only go up, so that no two documents ever share one. Numbers already given
          are shown in the new style too.
        </Text>
      </div>
      <FormError error={numbering.error ?? save.error} />
      {numbering.isPending && <Loader aria-label="Loading" />}
      {numbering.data && (
        <form
          onSubmit={(event) => {
            event.preventDefault()
            save.mutate()
          }}
        >
          <Stack>
            <Table.ScrollContainer minWidth={620}>
              <Table verticalSpacing="xs" maw={760}>
                <Table.Thead>
                  <Table.Tr>
                    <Table.Th>Document</Table.Th>
                    <Table.Th w={130}>Prefix</Table.Th>
                    <Table.Th w={110}>Digits</Table.Th>
                    <Table.Th w={150}>Next number</Table.Th>
                    <Table.Th>Next one will be</Table.Th>
                  </Table.Tr>
                </Table.Thead>
                <Table.Tbody>
                  {rows.map((row) => (
                    <Table.Tr key={row.name}>
                      <Table.Td>{row.label}</Table.Td>
                      <Table.Td>
                        <TextInput
                          aria-label={`Prefix for ${row.label.toLowerCase()}`}
                          value={row.prefix}
                          maxLength={10}
                          disabled={!canEdit}
                          onChange={(event) =>
                            edit(row.name, { prefix: event.currentTarget.value.toUpperCase() })
                          }
                        />
                      </Table.Td>
                      <Table.Td>
                        <NumberInput
                          aria-label={`Digits for ${row.label.toLowerCase()}`}
                          value={row.padding}
                          min={1}
                          max={10}
                          allowDecimal={false}
                          disabled={!canEdit}
                          onChange={(value) => edit(row.name, { padding: Number(value) || 1 })}
                        />
                      </Table.Td>
                      <Table.Td>
                        <NumberInput
                          aria-label={`Next number for ${row.label.toLowerCase()}`}
                          value={row.next_number}
                          min={1}
                          allowDecimal={false}
                          disabled={!canEdit}
                          onChange={(value) => edit(row.name, { next_number: Number(value) || 1 })}
                        />
                      </Table.Td>
                      <Table.Td ff="monospace">
                        {formatNumber(row.prefix, row.padding, row.next_number)}
                      </Table.Td>
                    </Table.Tr>
                  ))}
                </Table.Tbody>
              </Table>
            </Table.ScrollContainer>
            {canEdit && (
              <Group>
                <Button
                  type="submit"
                  disabled={Object.keys(edits).length === 0}
                  loading={save.isPending}
                >
                  Save numbering
                </Button>
              </Group>
            )}
          </Stack>
        </form>
      )}
    </Stack>
  )
}
