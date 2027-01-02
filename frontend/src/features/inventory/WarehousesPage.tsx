import { zodResolver } from '@hookform/resolvers/zod'
import {
  Badge,
  Button,
  Checkbox,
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
import { useMutation } from '@tanstack/react-query'
import { useState } from 'react'
import { useForm } from 'react-hook-form'
import { z } from 'zod'

import { apiFetch } from '../../api/client.ts'
import type { InventorySettings, Warehouse } from '../../api/inventory-types.ts'
import type { LedgerAccount } from '../../api/ledger-types.ts'
import { can } from '../../api/types.ts'
import { DeleteButton } from '../../components/DeleteButton.tsx'
import { FormError } from '../../components/FormError.tsx'
import { useOrganisation } from '../auth/auth-context.ts'
import { postableAccounts, useAccounts } from '../ledger/ledger-api.ts'
import { useInventorySettings, useRefreshInventory, useWarehouses } from './inventory-api.ts'

const schema = z.object({
  code: z.string().trim().min(1, 'Enter a code').max(20),
  name: z.string().trim().min(1, 'Enter a name').max(200),
  address: z.string().trim().max(500),
  is_default: z.boolean(),
  is_active: z.boolean(),
})
type FormValues = z.infer<typeof schema>

/** The places stock is kept, and how stock is costed and posted. */
export function WarehousesPage() {
  const organisation = useOrganisation()
  const refresh = useRefreshInventory()
  const warehouses = useWarehouses()
  const settings = useInventorySettings()
  const accounts = useAccounts()
  const canEdit = can(organisation, 'inventory', 'draft')
  // `null`: closed. `'new'`: adding. Otherwise the warehouse being edited.
  const [editing, setEditing] = useState<Warehouse | 'new' | null>(null)
  const done = async () => {
    setEditing(null)
    await refresh()
  }

  return (
    <Stack gap="xl">
      <Stack>
        <Group justify="space-between" align="flex-start">
          <Text c="dimmed" maw={560}>
            A warehouse is any place stock is kept: a store room, a shop, a van. With one
            warehouse you never have to choose it; the first is made for you when stock
            first arrives.
          </Text>
          {canEdit && <Button onClick={() => setEditing('new')}>New warehouse</Button>}
        </Group>
        <FormError error={warehouses.error} />
        {warehouses.isPending && <Loader aria-label="Loading warehouses" />}
        {warehouses.data?.length === 0 && <Text c="dimmed">No warehouses yet.</Text>}
        {warehouses.data && warehouses.data.length > 0 && (
          <Table.ScrollContainer minWidth={560}>
            <Table verticalSpacing="sm">
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>Code</Table.Th>
                  <Table.Th>Name</Table.Th>
                  <Table.Th>Address</Table.Th>
                  <Table.Th w={80} />
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {warehouses.data.map((warehouse) => (
                  <Table.Tr key={warehouse.id}>
                    <Table.Td>{warehouse.code}</Table.Td>
                    <Table.Td>
                      <Group gap="xs">
                        {warehouse.name}
                        {warehouse.is_default && <Badge variant="light">default</Badge>}
                        {!warehouse.is_active && (
                          <Badge color="gray" variant="light">
                            inactive
                          </Badge>
                        )}
                      </Group>
                    </Table.Td>
                    <Table.Td>{warehouse.address}</Table.Td>
                    <Table.Td ta="right">
                      {canEdit && (
                        <Button
                          variant="subtle"
                          size="compact-sm"
                          aria-label={`Edit ${warehouse.name}`}
                          onClick={() => setEditing(warehouse)}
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
      </Stack>

      <FormError error={settings.error ?? accounts.error} />
      {settings.data && accounts.data && (
        <SettingsForm
          settings={settings.data}
          accounts={postableAccounts(accounts.data)}
          canEdit={can(organisation, 'inventory', 'admin')}
          onDone={refresh}
        />
      )}

      <Modal
        opened={editing !== null}
        onClose={() => setEditing(null)}
        title={editing === 'new' ? 'New warehouse' : 'Edit warehouse'}
      >
        {editing !== null && (
          <WarehouseForm warehouse={editing === 'new' ? null : editing} onDone={done} />
        )}
      </Modal>
    </Stack>
  )
}

function WarehouseForm({
  warehouse,
  onDone,
}: {
  warehouse: Warehouse | null
  onDone: () => Promise<void>
}) {
  const form = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: {
      code: warehouse?.code ?? '',
      name: warehouse?.name ?? '',
      address: warehouse?.address ?? '',
      is_default: warehouse?.is_default ?? false,
      is_active: warehouse?.is_active ?? true,
    },
  })
  const save = useMutation({
    mutationFn: (values: FormValues) => {
      const body = { ...values, address: values.address || null }
      return warehouse
        ? apiFetch(`/inventory/warehouses/${warehouse.id}`, { method: 'PUT', body })
        : apiFetch('/inventory/warehouses', { method: 'POST', body })
    },
    onSuccess: onDone,
  })
  const remove = useMutation({
    mutationFn: () => apiFetch(`/inventory/warehouses/${warehouse?.id}`, { method: 'DELETE' }),
    onSuccess: onDone,
  })
  const errors = form.formState.errors

  return (
    <form onSubmit={form.handleSubmit((values) => save.mutate(values))} noValidate>
      <Stack>
        <FormError error={save.error ?? remove.error} />
        <SimpleGrid cols={{ base: 1, sm: 2 }}>
          <TextInput label="Code" error={errors.code?.message} {...form.register('code')} />
          <TextInput label="Name" error={errors.name?.message} {...form.register('name')} />
        </SimpleGrid>
        <TextInput
          label="Address"
          description="Optional"
          error={errors.address?.message}
          {...form.register('address')}
        />
        <Checkbox
          label="Default warehouse"
          description="Used on a line that names no warehouse."
          {...form.register('is_default')}
        />
        {warehouse && (
          <Checkbox
            label="Active"
            description="An inactive warehouse takes no more stock. It must be empty first."
            {...form.register('is_active')}
          />
        )}
        <Group justify="space-between">
          {warehouse ? (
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

interface SettingsProps {
  settings: InventorySettings
  accounts: LedgerAccount[]
  canEdit: boolean
  onDone: () => Promise<void>
}

function SettingsForm({ settings, accounts, canEdit, onDone }: SettingsProps) {
  const [method, setMethod] = useState(settings.costing_method)
  const [inventoryId, setInventoryId] = useState(String(settings.inventory_account_id ?? ''))
  const [cogsId, setCogsId] = useState(String(settings.cogs_account_id ?? ''))
  const save = useMutation({
    mutationFn: () =>
      apiFetch('/inventory/settings', {
        method: 'PUT',
        body: {
          costing_method: method,
          inventory_account_id: Number(inventoryId),
          cogs_account_id: Number(cogsId),
        },
      }),
    onSuccess: onDone,
  })
  const options = (type: LedgerAccount['type']) => [
    { value: '', label: 'Choose an account' },
    ...accounts
      .filter((account) => account.type === type)
      .map((account) => ({ value: String(account.id), label: `${account.code} ${account.name}` })),
  ]
  const locked = settings.method_locked

  return (
    <Stack maw={720}>
      <div>
        <Title order={3}>Costing and accounts</Title>
        <Text c="dimmed">
          How the cost of what you sell is worked out, and where stock is posted.
          {locked &&
            ' Stock has been received, so the method and the inventory account can no longer change.'}
        </Text>
      </div>
      <FormError error={save.error} />
      <SimpleGrid cols={{ base: 1, sm: 3 }}>
        <NativeSelect
          label="Costing method"
          description="Average: every unit on hand costs the same. First in, first out: what is sold takes the cost of the oldest stock."
          disabled={!canEdit || locked}
          data={[
            { value: 'average', label: 'Average cost' },
            { value: 'fifo', label: 'First in, first out' },
          ]}
          value={method}
          onChange={(event) => setMethod(event.currentTarget.value as typeof method)}
        />
        <NativeSelect
          label="Inventory account"
          description="The asset account that holds the value of stock."
          disabled={!canEdit || locked}
          data={options('asset')}
          value={inventoryId}
          onChange={(event) => setInventoryId(event.currentTarget.value)}
        />
        <NativeSelect
          label="Cost of goods sold account"
          description="The expense the cost of stock goes to when it is sold. An item with an expense account of its own uses that instead."
          disabled={!canEdit}
          data={options('expense')}
          value={cogsId}
          onChange={(event) => setCogsId(event.currentTarget.value)}
        />
      </SimpleGrid>
      {canEdit && (
        <Group>
          <Button
            disabled={!inventoryId || !cogsId}
            loading={save.isPending}
            onClick={() => save.mutate()}
          >
            Save settings
          </Button>
          {save.isSuccess && (
            <Text size="sm" c="dimmed" role="status">
              Saved.
            </Text>
          )}
        </Group>
      )}
    </Stack>
  )
}
