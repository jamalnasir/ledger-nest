import { zodResolver } from '@hookform/resolvers/zod'
import {
  Anchor,
  Badge,
  Button,
  Checkbox,
  Group,
  Loader,
  Modal,
  Stack,
  Table,
  Text,
  Textarea,
  TextInput,
} from '@mantine/core'
import { useMutation } from '@tanstack/react-query'
import { useState } from 'react'
import { useForm } from 'react-hook-form'
import { Link } from 'react-router'
import { z } from 'zod'

import { apiFetch } from '../../api/client.ts'
import type { Vendor } from '../../api/purchases-types.ts'
import { can } from '../../api/types.ts'
import { FormError } from '../../components/FormError.tsx'
import { formatMoney } from '../../utils/money.ts'
import { useOrganisation } from '../auth/auth-context.ts'
import { useVendors, useRefreshPurchases } from './purchases-api.ts'

const schema = z.object({
  name: z.string().trim().min(1, 'Enter a name').max(200),
  email: z.union([z.literal(''), z.email('Enter a valid email address')]),
  phone: z.string().trim().max(50),
  address: z.string().trim().max(500),
  tax_number: z.string().trim().max(50),
  country: z
    .string()
    .trim()
    .regex(/^([A-Za-z]{2})?$/, 'Use the two-letter code, such as AE or GB'),
  payment_terms_days: z
    .string()
    .trim()
    .regex(/^\d{1,3}$/, 'Enter a number of days')
    .refine((value) => Number(value) <= 365, 'At most 365 days'),
  is_active: z.boolean(),
})
type FormValues = z.infer<typeof schema>

export function VendorsPage() {
  const organisation = useOrganisation()
  const canEdit = can(organisation, 'purchases', 'draft')
  const vendors = useVendors()
  const refresh = useRefreshPurchases()
  // `null`: closed. `'new'`: adding. Otherwise the vendor being edited.
  const [editing, setEditing] = useState<Vendor | 'new' | null>(null)

  return (
    <>
      <Group justify="space-between">
        <Text c="dimmed">The people and businesses you buy from.</Text>
        {canEdit && <Button onClick={() => setEditing('new')}>New vendor</Button>}
      </Group>

      <FormError error={vendors.error} />
      {vendors.isPending && <Loader aria-label="Loading vendors" />}
      {vendors.data?.length === 0 && <Text c="dimmed">No vendors yet.</Text>}
      {vendors.data && vendors.data.length > 0 && (
        <Table.ScrollContainer minWidth={640}>
          <Table verticalSpacing="sm" highlightOnHover>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Name</Table.Th>
                <Table.Th>Email</Table.Th>
                <Table.Th>Terms</Table.Th>
                <Table.Th ta="right">You owe</Table.Th>
                <Table.Th w={80} />
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {vendors.data.map((vendor) => (
                <Table.Tr key={vendor.id}>
                  <Table.Td>
                    <Group gap="xs">
                      <Anchor component={Link} to={`/purchases?vendor=${vendor.id}`}>
                        {vendor.name}
                      </Anchor>
                      {!vendor.is_active && (
                        <Badge color="gray" variant="light">
                          inactive
                        </Badge>
                      )}
                    </Group>
                  </Table.Td>
                  <Table.Td>{vendor.email}</Table.Td>
                  <Table.Td>{vendor.payment_terms_days} days</Table.Td>
                  <Table.Td ta="right">
                    {formatMoney(vendor.balance, organisation.base_currency)}
                  </Table.Td>
                  <Table.Td ta="right">
                    {canEdit && (
                      <Button
                        variant="subtle"
                        size="compact-sm"
                        aria-label={`Edit ${vendor.name}`}
                        onClick={() => setEditing(vendor)}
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
        title={editing === 'new' ? 'New vendor' : 'Edit vendor'}
      >
        {editing !== null && (
          <VendorForm
            vendor={editing === 'new' ? null : editing}
            onDone={() => {
              setEditing(null)
              return refresh()
            }}
          />
        )}
      </Modal>
    </>
  )
}

function VendorForm({
  vendor,
  onDone,
}: {
  vendor: Vendor | null
  onDone: () => Promise<void>
}) {
  const form = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: {
      name: vendor?.name ?? '',
      email: vendor?.email ?? '',
      phone: vendor?.phone ?? '',
      address: vendor?.address ?? '',
      tax_number: vendor?.tax_number ?? '',
      country: vendor?.country ?? '',
      payment_terms_days: String(vendor?.payment_terms_days ?? 30),
      is_active: vendor?.is_active ?? true,
    },
  })

  const save = useMutation({
    mutationFn: (values: FormValues) => {
      const body = {
        name: values.name,
        email: values.email || null,
        phone: values.phone || null,
        address: values.address || null,
        tax_number: values.tax_number || null,
        country: values.country.toUpperCase() || null,
        payment_terms_days: Number(values.payment_terms_days),
        is_active: values.is_active,
      }
      return vendor
        ? apiFetch(`/purchases/vendors/${vendor.id}`, { method: 'PUT', body })
        : apiFetch('/purchases/vendors', { method: 'POST', body })
    },
    onSuccess: onDone,
  })
  const remove = useMutation({
    mutationFn: () => apiFetch(`/purchases/vendors/${vendor?.id}`, { method: 'DELETE' }),
    onSuccess: onDone,
  })
  const errors = form.formState.errors

  return (
    <form onSubmit={form.handleSubmit((values) => save.mutate(values))} noValidate>
      <Stack>
        <FormError error={save.error ?? remove.error} />
        <TextInput label="Name" error={errors.name?.message} {...form.register('name')} />
        <TextInput
          label="Email"
          type="email"
          description="Optional"
          error={errors.email?.message}
          {...form.register('email')}
        />
        <TextInput
          label="Phone"
          description="Optional"
          error={errors.phone?.message}
          {...form.register('phone')}
        />
        <Textarea
          label="Address"
          description="Optional"
          autosize
          minRows={2}
          error={errors.address?.message}
          {...form.register('address')}
        />
        <TextInput
          label="Tax number"
          description="Optional"
          error={errors.tax_number?.message}
          {...form.register('tax_number')}
        />
        <TextInput
          label="Country"
          description="Optional. Two-letter code, such as AE, GB or US; used on electronic bills."
          maxLength={2}
          error={errors.country?.message}
          {...form.register('country')}
        />
        <TextInput
          label="Payment terms (days)"
          description="A bill is due this many days after its date."
          inputMode="numeric"
          error={errors.payment_terms_days?.message}
          {...form.register('payment_terms_days')}
        />
        {vendor && (
          <Checkbox
            label="Active"
            description="Inactive vendors keep their history but get no new bills."
            {...form.register('is_active')}
          />
        )}
        <Group justify="space-between">
          {vendor ? (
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
