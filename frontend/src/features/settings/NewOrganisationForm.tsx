import { zodResolver } from '@hookform/resolvers/zod'
import { Button, NativeSelect, Stack, TextInput } from '@mantine/core'
import { useState } from 'react'
import { useForm } from 'react-hook-form'
import { z } from 'zod'

import { apiFetch } from '../../api/client.ts'
import type { Organisation } from '../../api/types.ts'
import { FormError } from '../../components/FormError.tsx'
import { CURRENCIES } from '../../utils/currencies.ts'
import { useAuth } from '../auth/auth-context.ts'

const schema = z.object({
  name: z.string().trim().min(1, 'Enter the organisation name').max(200),
  base_currency: z.string().length(3),
})

/** Creates an organisation and switches to it. */
export function NewOrganisationForm({ onCreated }: { onCreated?: () => void }) {
  const { reloadOrganisations } = useAuth()
  const [error, setError] = useState<unknown>(null)
  const form = useForm({
    resolver: zodResolver(schema),
    defaultValues: { name: '', base_currency: 'USD' },
  })

  const submit = form.handleSubmit(async (values) => {
    setError(null)
    try {
      const created = await apiFetch<Organisation>('/organisations', {
        method: 'POST',
        body: values,
      })
      await reloadOrganisations(created.id)
      onCreated?.()
    } catch (caught) {
      setError(caught)
    }
  })

  return (
    <form onSubmit={submit} noValidate>
      <Stack>
        <FormError error={error} />
        <TextInput
          label="Organisation name"
          autoFocus
          error={form.formState.errors.name?.message}
          {...form.register('name')}
        />
        <NativeSelect
          label="Base currency"
          description="It cannot be changed later."
          data={CURRENCIES}
          {...form.register('base_currency')}
        />
        <Button type="submit" loading={form.formState.isSubmitting}>
          Create organisation
        </Button>
      </Stack>
    </form>
  )
}
