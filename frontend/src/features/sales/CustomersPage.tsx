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
import type { Customer } from '../../api/sales-types.ts'
import { can } from '../../api/types.ts'
import { FormError } from '../../components/FormError.tsx'
import { formatMoney } from '../../utils/money.ts'
import { useOrganisation } from '../auth/auth-context.ts'
import { useCustomers, useRefreshSales } from './sales-api.ts'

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

export function CustomersPage() {
  const organisation = useOrganisation()
  const canEdit = can(organisation, 'sales', 'draft')
  const customers = useCustomers()
  const refresh = useRefreshSales()
  // `null`: closed. `'new'`: adding. Otherwise the customer being edited.
  const [editing, setEditing] = useState<Customer | 'new' | null>(null)

  return (
    <>
      <Group justify="space-between">
        <Text c="dimmed">The people and businesses you send invoices to.</Text>
        {canEdit && <Button onClick={() => setEditing('new')}>New customer</Button>}
      </Group>

      <FormError error={customers.error} />
      {customers.isPending && <Loader aria-label="Loading customers" />}
      {customers.data?.length === 0 && <Text c="dimmed">No customers yet.</Text>}
      {customers.data && customers.data.length > 0 && (
        <Table.ScrollContainer minWidth={640}>
          <Table verticalSpacing="sm" highlightOnHover>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Name</Table.Th>
                <Table.Th>Email</Table.Th>
                <Table.Th>Terms</Table.Th>
                <Table.Th ta="right">Owes</Table.Th>
                <Table.Th w={170} />
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {customers.data.map((customer) => (
                <Table.Tr key={customer.id}>
                  <Table.Td>
                    <Group gap="xs">
                      <Anchor component={Link} to={`/sales?customer=${customer.id}`}>
                        {customer.name}
                      </Anchor>
                      {!customer.is_active && (
                        <Badge color="gray" variant="light">
                          inactive
                        </Badge>
                      )}
                    </Group>
                  </Table.Td>
                  <Table.Td>{customer.email}</Table.Td>
                  <Table.Td>{customer.payment_terms_days} days</Table.Td>
                  <Table.Td ta="right">
                    {formatMoney(customer.balance, organisation.base_currency)}
                  </Table.Td>
                  <Table.Td ta="right">
                    <Button
                      variant="subtle"
                      size="compact-sm"
                      component={Link}
                      to={`/sales/customers/${customer.id}/statement`}
                      aria-label={`Statement for ${customer.name}`}
                    >
                      Statement
                    </Button>
                    {canEdit && (
                      <Button
                        variant="subtle"
                        size="compact-sm"
                        aria-label={`Edit ${customer.name}`}
                        onClick={() => setEditing(customer)}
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
        title={editing === 'new' ? 'New customer' : 'Edit customer'}
      >
        {editing !== null && (
          <CustomerForm
            customer={editing === 'new' ? null : editing}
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

function CustomerForm({
  customer,
  onDone,
}: {
  customer: Customer | null
  onDone: () => Promise<void>
}) {
  const form = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: {
      name: customer?.name ?? '',
      email: customer?.email ?? '',
      phone: customer?.phone ?? '',
      address: customer?.address ?? '',
      tax_number: customer?.tax_number ?? '',
      country: customer?.country ?? '',
      payment_terms_days: String(customer?.payment_terms_days ?? 30),
      is_active: customer?.is_active ?? true,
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
      return customer
        ? apiFetch(`/sales/customers/${customer.id}`, { method: 'PUT', body })
        : apiFetch('/sales/customers', { method: 'POST', body })
    },
    onSuccess: onDone,
  })
  const remove = useMutation({
    mutationFn: () => apiFetch(`/sales/customers/${customer?.id}`, { method: 'DELETE' }),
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
          description="Optional. Two-letter code, such as AE, GB or US; used on electronic invoices."
          maxLength={2}
          error={errors.country?.message}
          {...form.register('country')}
        />
        <TextInput
          label="Payment terms (days)"
          description="An invoice is due this many days after its date."
          inputMode="numeric"
          error={errors.payment_terms_days?.message}
          {...form.register('payment_terms_days')}
        />
        {customer && (
          <Checkbox
            label="Active"
            description="Inactive customers keep their history but get no new invoices."
            {...form.register('is_active')}
          />
        )}
        <Group justify="space-between">
          {customer ? (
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
