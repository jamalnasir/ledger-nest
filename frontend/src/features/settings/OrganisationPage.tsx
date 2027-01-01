import { zodResolver } from '@hookform/resolvers/zod'
import { Alert, Button, Group, Stack, Text, TextInput, Title } from '@mantine/core'
import { useState } from 'react'
import { useForm } from 'react-hook-form'
import { z } from 'zod'

import { apiFetch } from '../../api/client.ts'
import { type Organisation, roleAtLeast } from '../../api/types.ts'
import { FormError } from '../../components/FormError.tsx'
import { useAuth, useOrganisation } from '../auth/auth-context.ts'

const schema = z.object({
  name: z.string().trim().min(1, 'Enter the organisation name').max(200),
})

export function OrganisationPage() {
  const organisation = useOrganisation()
  const { reloadOrganisations } = useAuth()
  const canEdit = roleAtLeast(organisation.role, 'admin')
  const [error, setError] = useState<unknown>(null)
  const [saved, setSaved] = useState(false)
  const form = useForm({
    resolver: zodResolver(schema),
    defaultValues: { name: organisation.name },
  })

  const submit = form.handleSubmit(async (values) => {
    setError(null)
    setSaved(false)
    try {
      await apiFetch<Organisation>('/organisations/current', { method: 'PATCH', body: values })
      await reloadOrganisations(organisation.id)
      setSaved(true)
    } catch (caught) {
      setError(caught)
    }
  })

  return (
    <Stack maw={480}>
      <Title order={2}>Organisation</Title>
      <form onSubmit={submit} noValidate>
        <Stack>
          <FormError error={error} />
          {saved && (
            <Alert color="green" variant="light" role="status">
              Saved.
            </Alert>
          )}
          <TextInput
            label="Name"
            disabled={!canEdit}
            error={form.formState.errors.name?.message}
            {...form.register('name')}
          />
          <TextInput
            label="Base currency"
            description="Set when the organisation was created. It cannot be changed."
            value={organisation.base_currency}
            readOnly
            disabled
          />
          <Text size="sm" c="dimmed">
            Your role here: {organisation.role}
          </Text>
          {canEdit && (
            <Group>
              <Button
                type="submit"
                loading={form.formState.isSubmitting}
                disabled={!form.formState.isDirty}
              >
                Save
              </Button>
            </Group>
          )}
        </Stack>
      </form>
    </Stack>
  )
}
