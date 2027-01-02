import { zodResolver } from '@hookform/resolvers/zod'
import {
  Button,
  Group,
  Loader,
  Modal,
  NativeSelect,
  Stack,
  Table,
  Text,
  TextInput,
  Title,
} from '@mantine/core'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useForm } from 'react-hook-form'
import { z } from 'zod'

import { apiFetch } from '../../api/client.ts'
import {
  type CustomRole,
  LEVEL_LABELS,
  LEVELS,
  MODULE_LABELS,
  MODULES,
} from '../../api/types.ts'
import { FormError } from '../../components/FormError.tsx'
import { formatMoney } from '../../utils/money.ts'
import { useOrganisation } from '../auth/auth-context.ts'

const ROLES = '/organisations/current/roles'

const level = z.enum(LEVELS)
const schema = z.object({
  name: z.string().trim().min(1, 'Enter a name').max(100),
  permissions: z.object({
    ledger: level,
    sales: level,
    purchases: level,
    inventory: level,
    banking: level,
    reports: level,
  }),
  post_limit: z
    .string()
    .trim()
    .regex(/^(\d+(\.\d{1,4})?)?$/, 'Enter an amount, or leave it empty'),
})
type FormValues = z.infer<typeof schema>

const LEVEL_OPTIONS = LEVELS.map((value) => ({ value, label: LEVEL_LABELS[value] }))

/** Roles the organisation makes for itself, next to the five built-in ones. */
export function RolesPage() {
  const organisation = useOrganisation()
  const queryClient = useQueryClient()
  const queryKey = ['roles', organisation.id]
  const roles = useQuery({ queryKey, queryFn: () => apiFetch<CustomRole[]>(ROLES) })
  // `null`: closed. `'new'`: adding. Otherwise the role being edited.
  const [editing, setEditing] = useState<CustomRole | 'new' | null>(null)
  const done = async () => {
    setEditing(null)
    await queryClient.invalidateQueries({ queryKey })
    await queryClient.invalidateQueries({ queryKey: ['members', organisation.id] })
  }

  return (
    <Stack>
      <Group justify="space-between" align="flex-start">
        <div>
          <Title order={2}>Roles</Title>
          <Text c="dimmed" maw={640}>
            The built-in roles give the same rights everywhere. A role of your own sets a
            level for each part of the application, and can cap how much a person may post.
            Give a role to people on the Members page.
          </Text>
        </div>
        <Button onClick={() => setEditing('new')}>New role</Button>
      </Group>

      <FormError error={roles.error} />
      {roles.isPending && <Loader aria-label="Loading roles" />}
      {roles.data?.length === 0 && (
        <Text c="dimmed">
          No roles of your own yet. Make one for a sales desk that should not see the bank,
          or for juniors who may post only small amounts.
        </Text>
      )}
      {roles.data && roles.data.length > 0 && (
        <Table.ScrollContainer minWidth={760}>
          <Table verticalSpacing="sm">
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Role</Table.Th>
                {MODULES.map((module) => (
                  <Table.Th key={module}>{MODULE_LABELS[module]}</Table.Th>
                ))}
                <Table.Th ta="right">Posting limit</Table.Th>
                <Table.Th ta="right">Members</Table.Th>
                <Table.Th />
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {roles.data.map((role) => (
                <Table.Tr key={role.id}>
                  <Table.Td fw={600}>{role.name}</Table.Td>
                  {MODULES.map((module) => (
                    <Table.Td key={module} c={role.permissions[module] === 'none' ? 'dimmed' : undefined}>
                      {LEVEL_LABELS[role.permissions[module]]}
                    </Table.Td>
                  ))}
                  <Table.Td ta="right">
                    {role.post_limit === null
                      ? 'None'
                      : formatMoney(role.post_limit, organisation.base_currency)}
                  </Table.Td>
                  <Table.Td ta="right">{role.members}</Table.Td>
                  <Table.Td ta="right">
                    <Button
                      variant="subtle"
                      size="compact-sm"
                      aria-label={`Edit ${role.name}`}
                      onClick={() => setEditing(role)}
                    >
                      Edit
                    </Button>
                  </Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </Table.ScrollContainer>
      )}

      <Modal
        opened={editing !== null}
        onClose={() => setEditing(null)}
        title={editing === 'new' ? 'New role' : 'Edit role'}
      >
        {editing !== null && <RoleForm role={editing === 'new' ? null : editing} onDone={done} />}
      </Modal>
    </Stack>
  )
}

function RoleForm({ role, onDone }: { role: CustomRole | null; onDone: () => Promise<void> }) {
  const organisation = useOrganisation()
  const form = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: {
      name: role?.name ?? '',
      permissions: role?.permissions ?? {
        ledger: 'view',
        sales: 'view',
        purchases: 'view',
        inventory: 'view',
        banking: 'view',
        reports: 'view',
      },
      post_limit: role?.post_limit ? String(Number(role.post_limit)) : '',
    },
  })
  const save = useMutation({
    mutationFn: (values: FormValues) => {
      const body = { ...values, post_limit: values.post_limit || null }
      return role
        ? apiFetch(`${ROLES}/${role.id}`, { method: 'PUT', body })
        : apiFetch(ROLES, { method: 'POST', body })
    },
    onSuccess: onDone,
  })
  const remove = useMutation({
    mutationFn: () => apiFetch(`${ROLES}/${role?.id}`, { method: 'DELETE' }),
    onSuccess: onDone,
  })
  const errors = form.formState.errors

  return (
    <form onSubmit={form.handleSubmit((values) => save.mutate(values))} noValidate>
      <Stack>
        <FormError error={save.error ?? remove.error} />
        <TextInput label="Name" error={errors.name?.message} {...form.register('name')} />
        {MODULES.map((module) => (
          <NativeSelect
            key={module}
            label={MODULE_LABELS[module]}
            data={LEVEL_OPTIONS}
            {...form.register(`permissions.${module}`)}
          />
        ))}
        <TextInput
          label={`Posting limit (${organisation.base_currency})`}
          description="The largest amount a person with this role may post in one document. Empty: no limit."
          inputMode="decimal"
          error={errors.post_limit?.message}
          {...form.register('post_limit')}
        />
        <Group justify="space-between">
          {role ? (
            <Button
              variant="subtle"
              color="red"
              loading={remove.isPending}
              onClick={() => remove.mutate()}
            >
              Delete
            </Button>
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
