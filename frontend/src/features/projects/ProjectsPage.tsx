import {
  Anchor,
  Badge,
  Button,
  Group,
  Loader,
  Modal,
  NativeSelect,
  SimpleGrid,
  Stack,
  Table,
  Text,
  TextInput,
  Title,
} from '@mantine/core'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router'

import { apiFetch } from '../../api/client.ts'
import type { Project } from '../../api/planning-types.ts'
import { can } from '../../api/types.ts'
import { DeleteButton } from '../../components/DeleteButton.tsx'
import { FormError } from '../../components/FormError.tsx'
import { fromUnits, isAmount, toUnits } from '../../utils/decimal.ts'
import { formatMoney } from '../../utils/money.ts'
import { useOrganisation } from '../auth/auth-context.ts'
import { formatQuantity } from '../inventory/inventory-api.ts'
import { useLedgerKey } from '../ledger/ledger-api.ts'
import { useCustomers } from '../sales/sales-api.ts'
import { useProjects } from './projects-api.ts'

/** Jobs done for customers: what each has earned and cost, and its unbilled time. */
export function ProjectsPage() {
  const organisation = useOrganisation()
  const queryClient = useQueryClient()
  const key = useLedgerKey()
  const canEdit = can(organisation, 'sales', 'draft')
  const projects = useProjects()
  const money = (value: string) => formatMoney(value, organisation.base_currency)
  const [editing, setEditing] = useState<Project | 'new' | null>(null)
  const done = async () => {
    setEditing(null)
    await queryClient.invalidateQueries({ queryKey: key('projects') })
  }

  return (
    <Stack>
      <Group justify="space-between" align="flex-start">
        <div>
          <Title order={2}>Projects</Title>
          <Text c="dimmed" maw={640}>
            A project gathers the invoices, bills, expenses and hours of one job, so you can
            see what it earned and what it cost. Choose the project on a document to count it.
          </Text>
        </div>
        {canEdit && <Button onClick={() => setEditing('new')}>New project</Button>}
      </Group>
      <FormError error={projects.error} />
      {projects.isPending && <Loader aria-label="Loading projects" />}
      {projects.data?.length === 0 && <Text c="dimmed">No projects yet.</Text>}
      {projects.data && projects.data.length > 0 && (
        <Table.ScrollContainer minWidth={820}>
          <Table verticalSpacing="sm" highlightOnHover>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Project</Table.Th>
                <Table.Th>Customer</Table.Th>
                <Table.Th ta="right">Income</Table.Th>
                <Table.Th ta="right">Costs</Table.Th>
                <Table.Th ta="right">Profit</Table.Th>
                <Table.Th ta="right">Unbilled time</Table.Th>
                <Table.Th w={70} />
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {projects.data.map((project) => (
                <Table.Tr key={project.id}>
                  <Table.Td>
                    <Group gap="xs">
                      <Anchor component={Link} to={`/projects/${project.id}`}>
                        {project.code} {project.name}
                      </Anchor>
                      {project.status === 'closed' && (
                        <Badge color="gray" variant="light">
                          closed
                        </Badge>
                      )}
                    </Group>
                  </Table.Td>
                  <Table.Td>{project.customer_name}</Table.Td>
                  <Table.Td ta="right">{money(project.income)}</Table.Td>
                  <Table.Td ta="right">{money(project.costs)}</Table.Td>
                  <Table.Td ta="right">{money(project.profit)}</Table.Td>
                  <Table.Td ta="right">
                    {Number(project.unbilled_hours) > 0
                      ? `${formatQuantity(project.unbilled_hours)} h · ${money(project.unbilled_amount)}`
                      : ''}
                  </Table.Td>
                  <Table.Td ta="right">
                    {canEdit && (
                      <Button
                        variant="subtle"
                        size="compact-sm"
                        aria-label={`Edit ${project.name}`}
                        onClick={() => setEditing(project)}
                      >
                        Edit
                      </Button>
                    )}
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
        title={editing === 'new' ? 'New project' : 'Edit project'}
        size="lg"
      >
        {editing !== null && (
          <ProjectForm project={editing === 'new' ? null : editing} onDone={done} />
        )}
      </Modal>
    </Stack>
  )
}

function ProjectForm({ project, onDone }: { project: Project | null; onDone: () => Promise<void> }) {
  const customers = useCustomers()
  const shown = (value: string | null | undefined) => (value ? fromUnits(toUnits(value)) : '')
  const [values, setValues] = useState({
    code: project?.code ?? '',
    name: project?.name ?? '',
    customer_id: project?.customer_id ? String(project.customer_id) : '',
    status: project?.status ?? 'active',
    hourly_rate: shown(project?.hourly_rate),
    budget: shown(project?.budget),
  })
  const set = (field: keyof typeof values) => (event: { currentTarget: { value: string } }) =>
    setValues({ ...values, [field]: event.currentTarget.value })
  const amountOk = (value: string) => value.trim() === '' || isAmount(value)
  const valid =
    values.code.trim() !== '' &&
    values.name.trim() !== '' &&
    amountOk(values.hourly_rate) &&
    amountOk(values.budget)
  const save = useMutation({
    mutationFn: () => {
      const body = {
        code: values.code.trim(),
        name: values.name.trim(),
        customer_id: values.customer_id ? Number(values.customer_id) : null,
        status: values.status,
        hourly_rate: values.hourly_rate.trim() || null,
        budget: values.budget.trim() || null,
        notes: project?.notes ?? null,
      }
      return project
        ? apiFetch(`/projects/${project.id}`, { method: 'PUT', body })
        : apiFetch('/projects', { method: 'POST', body })
    },
    onSuccess: onDone,
  })
  const remove = useMutation({
    mutationFn: () => apiFetch(`/projects/${project?.id}`, { method: 'DELETE' }),
    onSuccess: onDone,
  })
  return (
    <Stack>
      <FormError error={save.error ?? remove.error ?? customers.error} />
      <SimpleGrid cols={{ base: 1, sm: 2 }}>
        <TextInput label="Code" value={values.code} onChange={set('code')} />
        <TextInput label="Name" value={values.name} onChange={set('name')} />
        <NativeSelect
          label="Customer"
          description="Who the work is for. Needed to invoice its time."
          data={[
            { value: '', label: 'None: an internal project' },
            ...(customers.data ?? []).map((c) => ({ value: String(c.id), label: c.name })),
          ]}
          value={values.customer_id}
          onChange={set('customer_id')}
        />
        <TextInput
          label="Rate for an hour"
          description="Optional. What time on the project is charged at."
          inputMode="decimal"
          value={values.hourly_rate}
          onChange={set('hourly_rate')}
          error={amountOk(values.hourly_rate) ? undefined : 'Use an amount like 120.00'}
        />
        <TextInput
          label="Cost budget"
          description="Optional. What the whole job should cost."
          inputMode="decimal"
          value={values.budget}
          onChange={set('budget')}
          error={amountOk(values.budget) ? undefined : 'Use an amount like 5000'}
        />
        {project && (
          <NativeSelect
            label="Status"
            description="A closed project takes no more time or documents."
            data={[
              { value: 'active', label: 'Active' },
              { value: 'closed', label: 'Closed' },
            ]}
            value={values.status}
            onChange={set('status')}
          />
        )}
      </SimpleGrid>
      <Group justify="space-between">
        {project ? (
          <DeleteButton pending={remove.isPending} onConfirm={() => remove.mutate()} />
        ) : (
          <span />
        )}
        <Button disabled={!valid} loading={save.isPending} onClick={() => save.mutate()}>
          Save
        </Button>
      </Group>
    </Stack>
  )
}
