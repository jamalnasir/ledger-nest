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
  Textarea,
  TextInput,
  Title,
} from '@mantine/core'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useForm } from 'react-hook-form'
import { z } from 'zod'

import { apiFetch } from '../../api/client.ts'
import { type Company, roleAtLeast } from '../../api/types.ts'
import { FormError } from '../../components/FormError.tsx'
import { CURRENCIES } from '../../utils/currencies.ts'
import { useAuth, useOrganisation } from '../auth/auth-context.ts'

const COMPANIES = '/organisations/current/companies'

const schema = z.object({
  name: z.string().trim().min(1, 'Enter a name').max(200),
  legal_name: z.string().trim().max(200),
  base_currency: z.string().length(3),
  tax_number: z.string().trim().max(50),
  tax_name: z.string().trim().max(30),
  tax_number_label: z.string().trim().max(50),
  address: z.string().trim().max(500),
  city: z.string().trim().max(100),
  country: z
    .string()
    .trim()
    .regex(/^([A-Za-z]{2})?$/, 'Use the two-letter country code, such as AE'),
  phone: z.string().trim().max(50),
  email: z.union([z.literal(''), z.email('Enter a valid email address')]),
  website: z.string().trim().max(255),
  is_active: z.boolean(),
  require_second_person: z.boolean(),
})
type FormValues = z.infer<typeof schema>

/** The organisation's companies. Each is a legal entity with its own set of books. */
export function CompaniesPage() {
  const organisation = useOrganisation()
  const { company: active, reloadOrganisations, switchCompany } = useAuth()
  const queryClient = useQueryClient()
  const canEdit = roleAtLeast(organisation.role, 'admin')
  const queryKey = ['companies', organisation.id]
  const companies = useQuery({ queryKey, queryFn: () => apiFetch<Company[]>(COMPANIES) })
  // `null`: closed. `'new'`: adding. Otherwise the company being edited.
  const [editing, setEditing] = useState<Company | 'new' | null>(null)

  const done = async () => {
    setEditing(null)
    await queryClient.invalidateQueries({ queryKey })
    // The switcher in the header lists companies from the signed-in user's details.
    await reloadOrganisations(organisation.id)
  }

  return (
    <Stack>
      <Group justify="space-between" align="flex-start">
        <div>
          <Title order={2}>Companies</Title>
          <Text c="dimmed" maw={620}>
            Each company is a legal entity with its own chart of accounts, customers, invoices
            and reports. Choose the company you are working in at the top of the page.
          </Text>
        </div>
        {canEdit && <Button onClick={() => setEditing('new')}>New company</Button>}
      </Group>

      <FormError error={companies.error} />
      {companies.isPending && <Loader aria-label="Loading companies" />}
      {companies.data && (
        <Table.ScrollContainer minWidth={640}>
          <Table verticalSpacing="sm">
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Company</Table.Th>
                <Table.Th>Currency</Table.Th>
                <Table.Th>Tax registration number</Table.Th>
                <Table.Th>Country</Table.Th>
                <Table.Th w={170} />
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {companies.data.map((company) => (
                <Table.Tr key={company.id}>
                  <Table.Td>
                    <Group gap="xs">
                      {company.name}
                      {company.id === active?.id && <Badge variant="light">Working in</Badge>}
                      {!company.is_active && (
                        <Badge color="gray" variant="light">
                          not in use
                        </Badge>
                      )}
                    </Group>
                    {company.legal_name && (
                      <Text size="sm" c="dimmed">
                        {company.legal_name}
                      </Text>
                    )}
                  </Table.Td>
                  <Table.Td>{company.base_currency}</Table.Td>
                  <Table.Td>{company.tax_number}</Table.Td>
                  <Table.Td>{company.country}</Table.Td>
                  <Table.Td ta="right">
                    {company.is_active && company.id !== active?.id && (
                      <Button
                        variant="subtle"
                        size="compact-sm"
                        aria-label={`Work in ${company.name}`}
                        onClick={() => switchCompany(company.id)}
                      >
                        Work in
                      </Button>
                    )}
                    {canEdit && (
                      <Button
                        variant="subtle"
                        size="compact-sm"
                        aria-label={`Edit ${company.name}`}
                        onClick={() => setEditing(company)}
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
        title={editing === 'new' ? 'New company' : 'Company details'}
        size="lg"
      >
        {editing !== null && (
          <CompanyForm
            company={editing === 'new' ? null : editing}
            defaultCurrency={organisation.base_currency}
            onDone={done}
          />
        )}
      </Modal>
    </Stack>
  )
}

interface FormProps {
  company: Company | null
  defaultCurrency: string
  onDone: () => Promise<void>
}

function CompanyForm({ company, defaultCurrency, onDone }: FormProps) {
  const form = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: {
      name: company?.name ?? '',
      legal_name: company?.legal_name ?? '',
      base_currency: company?.base_currency ?? defaultCurrency,
      tax_number: company?.tax_number ?? '',
      tax_name: company?.tax_name ?? '',
      tax_number_label: company?.tax_number_label ?? '',
      address: company?.address ?? '',
      city: company?.city ?? '',
      country: company?.country ?? '',
      phone: company?.phone ?? '',
      email: company?.email ?? '',
      website: company?.website ?? '',
      is_active: company?.is_active ?? true,
      require_second_person: company?.require_second_person ?? false,
    },
  })
  const save = useMutation({
    mutationFn: (values: FormValues) => {
      const body = {
        ...values,
        legal_name: values.legal_name || null,
        tax_number: values.tax_number || null,
        tax_name: values.tax_name || null,
        tax_number_label: values.tax_number_label || null,
        address: values.address || null,
        city: values.city || null,
        country: values.country.toUpperCase() || null,
        phone: values.phone || null,
        email: values.email || null,
        website: values.website || null,
      }
      return company
        ? apiFetch(`${COMPANIES}/${company.id}`, { method: 'PUT', body })
        : apiFetch(COMPANIES, { method: 'POST', body })
    },
    onSuccess: onDone,
  })
  const errors = form.formState.errors
  const currencies = CURRENCIES.includes(form.getValues('base_currency'))
    ? CURRENCIES
    : [form.getValues('base_currency'), ...CURRENCIES]

  return (
    <form onSubmit={form.handleSubmit((values) => save.mutate(values))} noValidate>
      <Stack>
        {!company && (
          <Text c="dimmed" size="sm">
            The new company starts with the default chart of accounts and a financial year for
            this calendar year. Its books are separate from every other company.
          </Text>
        )}
        <FormError error={save.error} />
        <SimpleGrid cols={{ base: 1, sm: 2 }}>
          <TextInput label="Name" error={errors.name?.message} {...form.register('name')} />
          <TextInput
            label="Registered name"
            description="Optional. Printed on invoices instead of the name."
            error={errors.legal_name?.message}
            {...form.register('legal_name')}
          />
          <NativeSelect
            label="Currency"
            description="The currency the books are kept in. Fixed once entries are posted."
            data={currencies}
            {...form.register('base_currency')}
          />
          <TextInput
            label="Tax registration number"
            description="Optional"
            error={errors.tax_number?.message}
            {...form.register('tax_number')}
          />
          <TextInput
            label="What the tax is called"
            description="VAT, GST, Sales tax. Printed on invoices."
            placeholder="Tax"
            error={errors.tax_name?.message}
            {...form.register('tax_name')}
          />
          <TextInput
            label="What the tax number is called"
            description="TRN, VAT number, ABN, GSTIN, EIN."
            placeholder="Tax number"
            error={errors.tax_number_label?.message}
            {...form.register('tax_number_label')}
          />
        </SimpleGrid>
        <Textarea
          label="Address"
          description="Optional"
          autosize
          minRows={2}
          error={errors.address?.message}
          {...form.register('address')}
        />
        <SimpleGrid cols={{ base: 1, sm: 2 }}>
          <TextInput label="City" error={errors.city?.message} {...form.register('city')} />
          <TextInput
            label="Country code"
            placeholder="AE"
            maxLength={2}
            error={errors.country?.message}
            {...form.register('country')}
          />
          <TextInput label="Phone" error={errors.phone?.message} {...form.register('phone')} />
          <TextInput
            label="Email"
            type="email"
            error={errors.email?.message}
            {...form.register('email')}
          />
        </SimpleGrid>
        <TextInput label="Website" error={errors.website?.message} {...form.register('website')} />
        <Checkbox
          label="A second person posts"
          description="Whoever prepares an entry, an invoice or a bill cannot be the one who posts it."
          {...form.register('require_second_person')}
        />
        {company && (
          <Checkbox
            label="In use"
            description="A company that is not in use keeps its books but cannot be worked in."
            {...form.register('is_active')}
          />
        )}
        <Group justify="flex-end">
          <Button type="submit" loading={save.isPending}>
            {company ? 'Save' : 'Add company'}
          </Button>
        </Group>
      </Stack>
    </form>
  )
}
