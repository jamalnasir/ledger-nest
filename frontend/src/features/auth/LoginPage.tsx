import { zodResolver } from '@hookform/resolvers/zod'
import { Anchor, Button, PasswordInput, Stack, Text, TextInput } from '@mantine/core'
import { useState } from 'react'
import { useForm } from 'react-hook-form'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'
import { z } from 'zod'

import { ApiError } from '../../api/client.ts'
import { FormError } from '../../components/FormError.tsx'
import { useAuth } from './auth-context.ts'
import { AuthCard } from './AuthCard.tsx'
import { DemoLogins } from './DemoLogins.tsx'

const schema = z.object({
  email: z.email('Enter a valid email address'),
  password: z.string().min(1, 'Enter your password'),
  code: z.string().trim(),
})

export function LoginPage() {
  const { login } = useAuth()
  const { t } = useTranslation()
  const [error, setError] = useState<unknown>(null)
  // Set once the password is accepted for an account with two-factor sign-in.
  const [needsCode, setNeedsCode] = useState(false)
  const form = useForm({
    resolver: zodResolver(schema),
    defaultValues: { email: '', password: '', code: '' },
  })

  const submit = form.handleSubmit(async ({ email, password, code }) => {
    setError(null)
    await login(email, password, code).catch((failure: unknown) => {
      if (failure instanceof ApiError && failure.code === 'two_factor_required') {
        setNeedsCode(true)
        setTimeout(() => form.setFocus('code'))
      } else {
        setError(failure)
      }
    })
  })

  return (
    <AuthCard title={t('Sign in')}>
      <form onSubmit={submit} noValidate>
        <Stack>
          <FormError error={error} />
          <TextInput
            label={t('Email')}
            type="email"
            autoComplete="email"
            autoFocus
            error={form.formState.errors.email && t(form.formState.errors.email.message ?? '')}
            {...form.register('email')}
          />
          <PasswordInput
            label={t('Password')}
            autoComplete="current-password"
            error={form.formState.errors.password && t(form.formState.errors.password.message ?? '')}
            {...form.register('password')}
          />
          {needsCode && (
            <TextInput
              label={t('Code from your authenticator app')}
              description={t('Or one of your recovery codes.')}
              autoComplete="one-time-code"
              inputMode="numeric"
              error={form.formState.errors.code?.message}
              {...form.register('code')}
            />
          )}
          <Button type="submit" loading={form.formState.isSubmitting}>
            {t('Sign in')}
          </Button>
          <Anchor component={Link} to="/forgot-password" size="sm">
            {t('Forgot your password?')}
          </Anchor>
          <Text size="sm" c="dimmed">
            {t('New here?')}{' '}
            <Anchor component={Link} to="/register">
              {t('Create an account')}
            </Anchor>
          </Text>
        </Stack>
      </form>
      <DemoLogins onError={setError} />
    </AuthCard>
  )
}
