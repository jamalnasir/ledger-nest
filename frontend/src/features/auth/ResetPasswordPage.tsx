import { zodResolver } from '@hookform/resolvers/zod'
import { Alert, Anchor, Button, PasswordInput, Stack } from '@mantine/core'
import { useMutation } from '@tanstack/react-query'
import { useForm } from 'react-hook-form'
import { Link, useSearchParams } from 'react-router'
import { z } from 'zod'

import { apiFetch } from '../../api/client.ts'
import { FormError } from '../../components/FormError.tsx'
import { AuthCard } from './AuthCard.tsx'

const schema = z.object({
  password: z.string().min(10, 'Use at least 10 characters').max(128),
})

/** Opened from the link in a password-reset email. */
export function ResetPasswordPage() {
  const [params] = useSearchParams()
  const token = params.get('token') ?? ''
  const form = useForm({ resolver: zodResolver(schema), defaultValues: { password: '' } })
  const reset = useMutation({
    mutationFn: (values: z.infer<typeof schema>) =>
      apiFetch('/auth/password-reset/confirm', {
        method: 'POST',
        body: { token, password: values.password },
        auth: false,
      }),
  })

  return (
    <AuthCard title="Set a new password">
      {token === '' && (
        <Alert color="red" variant="light">
          This link is incomplete. Open the link from the email again, or ask for a new one.
        </Alert>
      )}
      {reset.isSuccess && (
        <Alert color="green" variant="light">
          Your password is changed. You were signed out everywhere else.
        </Alert>
      )}
      {token !== '' && !reset.isSuccess && (
        <form onSubmit={form.handleSubmit((values) => reset.mutate(values))} noValidate>
          <Stack>
            <FormError error={reset.error} />
            <PasswordInput
              label="New password"
              description="At least 10 characters. A few words make a good one."
              autoComplete="new-password"
              autoFocus
              error={form.formState.errors.password?.message}
              {...form.register('password')}
            />
            <Button type="submit" loading={reset.isPending}>
              Set password
            </Button>
          </Stack>
        </form>
      )}
      <Anchor component={Link} to={reset.isSuccess ? '/login' : '/forgot-password'} size="sm">
        {reset.isSuccess ? 'Sign in' : 'Ask for a new link'}
      </Anchor>
    </AuthCard>
  )
}
