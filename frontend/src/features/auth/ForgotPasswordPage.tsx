import { zodResolver } from '@hookform/resolvers/zod'
import { Alert, Anchor, Button, Stack, Text, TextInput } from '@mantine/core'
import { useMutation } from '@tanstack/react-query'
import { useForm } from 'react-hook-form'
import { Link } from 'react-router'
import { z } from 'zod'

import { apiFetch } from '../../api/client.ts'
import { FormError } from '../../components/FormError.tsx'
import { AuthCard } from './AuthCard.tsx'

const schema = z.object({ email: z.email('Enter a valid email address') })

export function ForgotPasswordPage() {
  const form = useForm({ resolver: zodResolver(schema), defaultValues: { email: '' } })
  const request = useMutation({
    mutationFn: (values: z.infer<typeof schema>) =>
      apiFetch('/auth/password-reset/request', { method: 'POST', body: values, auth: false }),
  })

  return (
    <AuthCard title="Forgot your password?">
      {request.isSuccess ? (
        <Alert color="green" variant="light">
          If that address has an account, a link to set a new password is on its way. It works
          for one hour.
        </Alert>
      ) : (
        <form onSubmit={form.handleSubmit((values) => request.mutate(values))} noValidate>
          <Stack>
            <Text c="dimmed">Enter your email address and we will send you a link.</Text>
            <FormError error={request.error} />
            <TextInput
              label="Email"
              type="email"
              autoComplete="email"
              autoFocus
              error={form.formState.errors.email?.message}
              {...form.register('email')}
            />
            <Button type="submit" loading={request.isPending}>
              Send the link
            </Button>
          </Stack>
        </form>
      )}
      <Anchor component={Link} to="/login" size="sm">
        Back to sign in
      </Anchor>
    </AuthCard>
  )
}
