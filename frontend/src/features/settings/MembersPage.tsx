import { zodResolver } from '@hookform/resolvers/zod'
import {
  Badge,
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
import { type Member, type Role, ROLES } from '../../api/types.ts'
import { FormError } from '../../components/FormError.tsx'
import { useAuth, useOrganisation } from '../auth/auth-context.ts'

const MEMBERS = '/organisations/current/members'

const addSchema = z.object({
  email: z.email('Enter a valid email address'),
  role: z.enum(ROLES),
})

export function MembersPage() {
  const organisation = useOrganisation()
  const { user, reloadOrganisations } = useAuth()
  const queryClient = useQueryClient()
  const queryKey = ['members', organisation.id]
  const isOwner = organisation.role === 'owner'
  // Only an owner may hand out the owner role.
  const assignableRoles = ROLES.filter((role) => isOwner || role !== 'owner')

  const [removing, setRemoving] = useState<Member | null>(null)
  const members = useQuery({ queryKey, queryFn: () => apiFetch<Member[]>(MEMBERS) })
  const refresh = () => queryClient.invalidateQueries({ queryKey })

  const addForm = useForm({
    resolver: zodResolver(addSchema),
    defaultValues: { email: '', role: 'viewer' as Role },
  })
  const add = useMutation({
    mutationFn: (values: z.infer<typeof addSchema>) =>
      apiFetch<Member>(MEMBERS, { method: 'POST', body: values }),
    onSuccess: () => {
      addForm.reset()
      return refresh()
    },
  })
  const changeRole = useMutation({
    mutationFn: ({ id, role }: { id: number; role: Role }) =>
      apiFetch<Member>(`${MEMBERS}/${id}`, { method: 'PATCH', body: { role } }),
    onSettled: refresh,
  })
  const remove = useMutation({
    mutationFn: (member: Member) => apiFetch(`${MEMBERS}/${member.id}`, { method: 'DELETE' }),
    onSuccess: async (_result, member) => {
      setRemoving(null)
      // After leaving, this organisation is gone from the user's list.
      if (member.user_id === user?.id) await reloadOrganisations()
      else await refresh()
    },
  })

  return (
    <Stack>
      <div>
        <Title order={2}>Members</Title>
        <Text c="dimmed">People who can work in {organisation.name}, and what they may do.</Text>
      </div>

      <form onSubmit={addForm.handleSubmit((values) => add.mutate(values))} noValidate>
        <Stack gap="xs">
          <FormError error={add.error} />
          <Group align="flex-start">
            <TextInput
              label="Add a person by email"
              description="They need a LedgerNest account first."
              type="email"
              w={300}
              error={addForm.formState.errors.email?.message}
              {...addForm.register('email')}
            />
            <NativeSelect label="Role" data={assignableRoles} {...addForm.register('role')} />
            <Button type="submit" mt={25} loading={add.isPending}>
              Add
            </Button>
          </Group>
        </Stack>
      </form>

      <FormError error={members.error ?? changeRole.error} />
      {members.isPending && <Loader aria-label="Loading members" />}
      {members.data && (
        <Table.ScrollContainer minWidth={560}>
          <Table verticalSpacing="sm">
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Name</Table.Th>
                <Table.Th>Email</Table.Th>
                <Table.Th>Role</Table.Th>
                <Table.Th>Joined</Table.Th>
                <Table.Th />
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {members.data.map((member) => {
                const isSelf = member.user_id === user?.id
                // Owners can be managed only by owners.
                const locked = member.role === 'owner' && !isOwner
                return (
                  <Table.Tr key={member.id}>
                    <Table.Td>
                      <Group gap="xs">
                        {member.full_name}
                        {isSelf && <Badge variant="light">You</Badge>}
                      </Group>
                    </Table.Td>
                    <Table.Td>{member.email}</Table.Td>
                    <Table.Td>
                      <NativeSelect
                        aria-label={`Role of ${member.full_name}`}
                        data={locked ? ROLES : assignableRoles}
                        value={member.role}
                        disabled={locked || changeRole.isPending}
                        onChange={(event) =>
                          changeRole.mutate({
                            id: member.id,
                            role: event.currentTarget.value as Role,
                          })
                        }
                      />
                    </Table.Td>
                    <Table.Td>{new Date(member.joined_at).toLocaleDateString()}</Table.Td>
                    <Table.Td>
                      <Button
                        variant="subtle"
                        color="red"
                        disabled={locked}
                        onClick={() => {
                          remove.reset()
                          setRemoving(member)
                        }}
                      >
                        {isSelf ? 'Leave' : 'Remove'}
                      </Button>
                    </Table.Td>
                  </Table.Tr>
                )
              })}
            </Table.Tbody>
          </Table>
        </Table.ScrollContainer>
      )}

      <Modal
        opened={removing !== null}
        onClose={() => setRemoving(null)}
        title={removing?.user_id === user?.id ? 'Leave organisation' : 'Remove member'}
      >
        <Stack>
          <Text>
            {removing?.user_id === user?.id
              ? `Leave ${organisation.name}? You will lose access to it.`
              : `Remove ${removing?.full_name} from ${organisation.name}? They will lose access.`}
          </Text>
          <FormError error={remove.error} />
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setRemoving(null)}>
              Cancel
            </Button>
            <Button
              color="red"
              loading={remove.isPending}
              onClick={() => removing && remove.mutate(removing)}
            >
              {removing?.user_id === user?.id ? 'Leave' : 'Remove'}
            </Button>
          </Group>
        </Stack>
      </Modal>
    </Stack>
  )
}
