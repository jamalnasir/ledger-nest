import { zodResolver } from '@hookform/resolvers/zod'
import {
  Alert,
  Badge,
  Button,
  Group,
  Loader,
  Modal,
  MultiSelect,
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
  type Invitation,
  type InvitationCreated,
  type Member,
  type Role,
  ROLES,
} from '../../api/types.ts'
import { FormError } from '../../components/FormError.tsx'
import { useAuth, useOrganisation } from '../auth/auth-context.ts'

const MEMBERS = '/organisations/current/members'
const INVITATIONS = '/organisations/current/invitations'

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
  const invitationsKey = ['invitations', organisation.id]
  const invitations = useQuery({
    queryKey: invitationsKey,
    queryFn: () => apiFetch<Invitation[]>(INVITATIONS),
  })
  const refresh = () =>
    Promise.all([
      queryClient.invalidateQueries({ queryKey }),
      queryClient.invalidateQueries({ queryKey: invitationsKey }),
    ])

  const addForm = useForm({
    resolver: zodResolver(addSchema),
    defaultValues: { email: '', role: 'viewer' as Role },
  })
  const add = useMutation({
    // An invitation works whether or not the person has an account yet.
    mutationFn: (values: z.infer<typeof addSchema>) =>
      apiFetch<InvitationCreated>(INVITATIONS, { method: 'POST', body: values }),
    onSuccess: () => {
      addForm.reset()
      return refresh()
    },
  })
  const revoke = useMutation({
    mutationFn: (invitation: Invitation) =>
      apiFetch(`${INVITATIONS}/${invitation.id}`, { method: 'DELETE' }),
    onSuccess: refresh,
  })
  // A member has a built-in role or one the organisation made; the picker offers both.
  const customRoles = useQuery({
    queryKey: ['roles', organisation.id],
    queryFn: () => apiFetch<CustomRole[]>('/organisations/current/roles'),
  })
  const roleOptions = (builtIn: readonly Role[]) => [
    { group: 'Built-in', items: builtIn.map((role) => ({ value: role, label: role })) },
    {
      group: 'Your roles',
      items: (customRoles.data ?? []).map((role) => ({
        value: `custom:${role.id}`,
        label: role.name,
      })),
    },
  ]
  const changeRole = useMutation({
    mutationFn: ({ id, value }: { id: number; value: string }) =>
      apiFetch<Member>(`${MEMBERS}/${id}`, {
        method: 'PATCH',
        body: value.startsWith('custom:')
          ? { custom_role_id: Number(value.slice(7)) }
          : { role: value },
      }),
    onSettled: refresh,
  })
  const changeCompanies = useMutation({
    mutationFn: ({ id, company_ids }: { id: number; company_ids: number[] }) =>
      apiFetch<Member>(`${MEMBERS}/${id}`, { method: 'PATCH', body: { company_ids } }),
    onSettled: refresh,
  })
  const companyOptions = organisation.companies.map((company) => ({
    value: String(company.id),
    label: company.name,
  }))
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
              label="Invite a person by email"
              description="They get a link to join, with or without an account."
              type="email"
              w={300}
              error={addForm.formState.errors.email?.message}
              {...addForm.register('email')}
            />
            <NativeSelect label="Role" data={assignableRoles} {...addForm.register('role')} />
            <Button type="submit" mt={25} loading={add.isPending}>
              Send invitation
            </Button>
          </Group>
          {add.data && (
            <Alert color={add.data.delivery_configured ? 'green' : 'yellow'} variant="light">
              {add.data.delivery_configured
                ? `An invitation was sent to ${add.data.email}. You can also pass on this link yourself:`
                : `This server is not set up to send email, so nothing was sent to ${add.data.email}. Pass on this link yourself:`}
              <Text mt="xs" style={{ wordBreak: 'break-all' }} ff="monospace" size="sm">
                {add.data.accept_url}
              </Text>
              <Text size="sm" mt="xs">
                The link works for 7 days and is not shown again.
              </Text>
            </Alert>
          )}
        </Stack>
      </form>

      <FormError error={invitations.error ?? revoke.error} />
      {invitations.data && invitations.data.length > 0 && (
        <div>
          <Text fw={600}>Invitations not yet accepted</Text>
          <Table verticalSpacing="xs" maw={640}>
            <Table.Tbody>
              {invitations.data.map((invitation) => (
                <Table.Tr key={invitation.id}>
                  <Table.Td>{invitation.email}</Table.Td>
                  <Table.Td>{invitation.role}</Table.Td>
                  <Table.Td c="dimmed">
                    until {new Date(invitation.expires_at).toLocaleDateString()}
                  </Table.Td>
                  <Table.Td ta="right">
                    <Button
                      variant="subtle"
                      color="red"
                      size="compact-sm"
                      aria-label={`Revoke the invitation to ${invitation.email}`}
                      loading={revoke.isPending && revoke.variables?.id === invitation.id}
                      onClick={() => revoke.mutate(invitation)}
                    >
                      Revoke
                    </Button>
                  </Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </div>
      )}

      <FormError error={members.error ?? changeRole.error ?? changeCompanies.error} />
      {members.isPending && <Loader aria-label="Loading members" />}
      {members.data && (
        <Table.ScrollContainer minWidth={720}>
          <Table verticalSpacing="sm">
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Name</Table.Th>
                <Table.Th>Email</Table.Th>
                <Table.Th>Role</Table.Th>
                {companyOptions.length > 1 && <Table.Th>Companies</Table.Th>}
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
                        data={roleOptions(locked ? ROLES : assignableRoles)}
                        value={
                          member.custom_role_id === null
                            ? member.role
                            : `custom:${member.custom_role_id}`
                        }
                        disabled={locked || changeRole.isPending}
                        onChange={(event) =>
                          changeRole.mutate({ id: member.id, value: event.currentTarget.value })
                        }
                      />
                    </Table.Td>
                    {companyOptions.length > 1 && (
                      <Table.Td maw={260}>
                        {member.role === 'owner' ? (
                          <Text c="dimmed">All companies</Text>
                        ) : (
                          <MultiSelect
                            aria-label={`Companies of ${member.full_name}`}
                            placeholder={member.company_ids.length === 0 ? 'All companies' : ''}
                            data={companyOptions}
                            value={member.company_ids.map(String)}
                            disabled={locked || changeCompanies.isPending}
                            onChange={(values) =>
                              changeCompanies.mutate({
                                id: member.id,
                                company_ids: values.map(Number),
                              })
                            }
                          />
                        )}
                      </Table.Td>
                    )}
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
