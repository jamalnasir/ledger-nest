import { zodResolver } from '@hookform/resolvers/zod'
import {
  Badge,
  Button,
  Checkbox,
  Group,
  Loader,
  Modal,
  SimpleGrid,
  Stack,
  Table,
  Text,
  TextInput,
} from '@mantine/core'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useForm } from 'react-hook-form'
import { z } from 'zod'

import { apiFetch } from '../../api/client.ts'
import type { Tag } from '../../api/ledger-types.ts'
import { can } from '../../api/types.ts'
import { DeleteButton } from '../../components/DeleteButton.tsx'
import { FormError } from '../../components/FormError.tsx'
import { useOrganisation } from '../auth/auth-context.ts'
import { useBranches, useDepartments, useLedgerKey } from './ledger-api.ts'

const schema = z.object({
  code: z
    .string()
    .trim()
    .min(1, 'Enter a code')
    .max(20)
    .regex(/^[\w.-]+$/, 'Use letters, numbers, dots and dashes'),
  name: z.string().trim().min(1, 'Enter a name').max(100),
  is_active: z.boolean(),
})
type FormValues = z.infer<typeof schema>

type Kind = 'branches' | 'departments'
const SINGULAR: Record<Kind, string> = { branches: 'branch', departments: 'department' }

/** Branches and departments: optional tags on entries, for reports by part of the company. */
export function DimensionsPage() {
  const branches = useBranches()
  const departments = useDepartments()
  return (
    <>
      <Text c="dimmed" maw={640}>
        Tag journal entries, invoices and bills with a branch or a department to see profit
        and loss for each one. Both are optional.
      </Text>
      <FormError error={branches.error ?? departments.error} />
      {(branches.isPending || departments.isPending) && <Loader aria-label="Loading" />}
      <SimpleGrid cols={{ base: 1, md: 2 }} spacing="xl">
        {branches.data && <TagList kind="branches" title="Branches" rows={branches.data} />}
        {departments.data && (
          <TagList kind="departments" title="Departments" rows={departments.data} />
        )}
      </SimpleGrid>
    </>
  )
}

function TagList({ kind, title, rows }: { kind: Kind; title: string; rows: Tag[] }) {
  const organisation = useOrganisation()
  const queryClient = useQueryClient()
  const key = useLedgerKey()
  const canEdit = can(organisation, 'ledger', 'post')
  // `null`: closed. `'new'`: adding. Otherwise the row being edited.
  const [editing, setEditing] = useState<Tag | 'new' | null>(null)
  const done = async () => {
    setEditing(null)
    await queryClient.invalidateQueries({ queryKey: key(kind) })
  }

  return (
    <Stack gap="xs">
      <Group justify="space-between">
        <Text fw={600}>{title}</Text>
        {canEdit && (
          <Button size="xs" onClick={() => setEditing('new')}>
            New {SINGULAR[kind]}
          </Button>
        )}
      </Group>
      {rows.length === 0 && <Text c="dimmed">None yet.</Text>}
      {rows.length > 0 && (
        <Table verticalSpacing="xs">
          <Table.Tbody>
            {rows.map((row) => (
              <Table.Tr key={row.id}>
                <Table.Td w={90}>{row.code}</Table.Td>
                <Table.Td>
                  <Group gap="xs">
                    {row.name}
                    {!row.is_active && (
                      <Badge color="gray" variant="light">
                        inactive
                      </Badge>
                    )}
                  </Group>
                </Table.Td>
                <Table.Td ta="right">
                  {canEdit && (
                    <Button
                      variant="subtle"
                      size="compact-sm"
                      aria-label={`Edit ${row.name}`}
                      onClick={() => setEditing(row)}
                    >
                      Edit
                    </Button>
                  )}
                </Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      )}
      <Modal
        opened={editing !== null}
        onClose={() => setEditing(null)}
        title={editing === 'new' ? `New ${SINGULAR[kind]}` : `Edit ${SINGULAR[kind]}`}
      >
        {editing !== null && (
          <TagForm kind={kind} row={editing === 'new' ? null : editing} onDone={done} />
        )}
      </Modal>
    </Stack>
  )
}

function TagForm({ kind, row, onDone }: { kind: Kind; row: Tag | null; onDone: () => Promise<void> }) {
  const form = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: { code: row?.code ?? '', name: row?.name ?? '', is_active: row?.is_active ?? true },
  })
  const save = useMutation({
    mutationFn: (values: FormValues) =>
      row
        ? apiFetch(`/ledger/${kind}/${row.id}`, { method: 'PUT', body: values })
        : apiFetch(`/ledger/${kind}`, { method: 'POST', body: values }),
    onSuccess: onDone,
  })
  const remove = useMutation({
    mutationFn: () => apiFetch(`/ledger/${kind}/${row?.id}`, { method: 'DELETE' }),
    onSuccess: onDone,
  })
  const errors = form.formState.errors

  return (
    <form onSubmit={form.handleSubmit((values) => save.mutate(values))} noValidate>
      <Stack>
        <FormError error={save.error ?? remove.error} />
        <TextInput label="Code" error={errors.code?.message} {...form.register('code')} />
        <TextInput label="Name" error={errors.name?.message} {...form.register('name')} />
        {row && (
          <Checkbox
            label="Active"
            description="An inactive one keeps its history but takes no new entries."
            {...form.register('is_active')}
          />
        )}
        <Group justify="space-between">
          {row ? (
            <DeleteButton pending={remove.isPending} onConfirm={() => remove.mutate()} />
          ) : (
            <span />
          )}
          <Button type="submit" loading={save.isPending}>
            Save
          </Button>
        </Group>
      </Stack>
    </form>
  )
}
