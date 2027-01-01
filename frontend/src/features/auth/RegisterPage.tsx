import { zodResolver } from '@hookform/resolvers/zod'
import { Anchor, Button, NativeSelect, PasswordInput, Stack, Text, TextInput } from '@mantine/core'
import { useState } from 'react'
import { useForm } from 'react-hook-form'
import { Link } from 'react-router'
import { z } from 'zod'

import { FormError } from '../../components/FormError.tsx'
import { CURRENCIES } from '../../utils/currencies.ts'
import { useAuth } from './auth-context.ts'
import { AuthCard } from './AuthCard.tsx'

const schema = z.object({
  full_name: z.string().trim().min(1, 'Enter your name').max(200),
  email: z.email('Enter a valid email address'),
  password: z.string().min(10, 'Use at least 10 characters').max(128),
  organisation_name: z.string().trim().min(1, 'Enter the organisation name').max(200),
  base_currency: z.string().length(3),
})

export function RegisterPage() {
  const { register: signUp } = useAuth()
  const [error, setError] = useState<unknown>(null)
  const form = useForm({
    resolver: zodResolver(schema),
    defaultValues: {
      full_name: '',
      email: '',
      password: '',
      organisation_name: '',
      base_currency: 'USD',
    },
  })
  const errors = form.formState.errors

  const submit = form.handleSubmit(async (values) => {
    setError(null)
    await signUp(values).catch(setError)
  })

  return (
    <AuthCard title="Create your account">
      <form onSubmit={submit} noValidate>
        <Stack>
          <FormError error={error} />
          <TextInput
            label="Your name"
            autoComplete="name"
            autoFocus
            error={errors.full_name?.message}
            {...form.register('full_name')}
          />
          <TextInput
            label="Email"
            type="email"
            autoComplete="email"
            error={errors.email?.message}
            {...form.register('email')}
          />
          <PasswordInput
            label="Password"
            description="At least 10 characters. A long phrase works well."
            autoComplete="new-password"
            error={errors.password?.message}
            {...form.register('password')}
          />
          <TextInput
            label="Organisation name"
            description="The business whose books you will keep."
            autoComplete="organization"
            error={errors.organisation_name?.message}
            {...form.register('organisation_name')}
          />
          <NativeSelect
            label="Base currency"
            description="The currency of your accounts. It cannot be changed later."
            data={CURRENCIES}
            {...form.register('base_currency')}
          />
          <Button type="submit" loading={form.formState.isSubmitting}>
            Create account
          </Button>
          <Text size="sm" c="dimmed">
            Already have an account?{' '}
            <Anchor component={Link} to="/login">
              Sign in
            </Anchor>
          </Text>
        </Stack>
      </form>
    </AuthCard>
  )
}
