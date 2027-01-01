import { zodResolver } from '@hookform/resolvers/zod'
import { Anchor, Button, PasswordInput, Stack, Text, TextInput } from '@mantine/core'
import { useState } from 'react'
import { useForm } from 'react-hook-form'
import { Link } from 'react-router'
import { z } from 'zod'

import { FormError } from '../../components/FormError.tsx'
import { useAuth } from './auth-context.ts'
import { AuthCard } from './AuthCard.tsx'
import { DemoLogins } from './DemoLogins.tsx'

const schema = z.object({
  email: z.email('Enter a valid email address'),
  password: z.string().min(1, 'Enter your password'),
})

export function LoginPage() {
  const { login } = useAuth()
  const [error, setError] = useState<unknown>(null)
  const form = useForm({ resolver: zodResolver(schema), defaultValues: { email: '', password: '' } })

  const submit = form.handleSubmit(async ({ email, password }) => {
    setError(null)
    await login(email, password).catch(setError)
  })

  return (
    <AuthCard title="Sign in">
      <form onSubmit={submit} noValidate>
        <Stack>
          <FormError error={error} />
          <TextInput
            label="Email"
            type="email"
            autoComplete="email"
            autoFocus
            error={form.formState.errors.email?.message}
            {...form.register('email')}
          />
          <PasswordInput
            label="Password"
            autoComplete="current-password"
            error={form.formState.errors.password?.message}
            {...form.register('password')}
          />
          <Button type="submit" loading={form.formState.isSubmitting}>
            Sign in
          </Button>
          <Anchor component={Link} to="/forgot-password" size="sm">
            Forgot your password?
          </Anchor>
          <Text size="sm" c="dimmed">
            New here?{' '}
            <Anchor component={Link} to="/register">
              Create an account
            </Anchor>
          </Text>
        </Stack>
      </form>
      <DemoLogins onError={setError} />
    </AuthCard>
  )
}
