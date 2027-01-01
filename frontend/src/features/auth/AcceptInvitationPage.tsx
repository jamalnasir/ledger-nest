import { zodResolver } from '@hookform/resolvers/zod'
import { Alert, Anchor, Button, Loader, PasswordInput, Stack, Text, TextInput } from '@mantine/core'
import { useMutation, useQuery } from '@tanstack/react-query'
import { useForm } from 'react-hook-form'
import { Link, useNavigate, useSearchParams } from 'react-router'
import { z } from 'zod'

import { apiFetch } from '../../api/client.ts'
import type { InvitationInfo, Organisation } from '../../api/types.ts'
import { FormError } from '../../components/FormError.tsx'
import { useAuth } from './auth-context.ts'
import { AuthCard } from './AuthCard.tsx'

const schema = z.object({
  // Only asked for when the invited person has no account yet.
  full_name: z.string().trim().max(200),
  password: z.string().min(1, 'Enter a password').max(128),
})
type FormValues = z.infer<typeof schema>

/**
 * Opened from the link in an invitation email. The person joins by signing in, by
 * creating an account, or with one click if they are already signed in.
 */
export function AcceptInvitationPage() {
  const [params] = useSearchParams()
  const token = params.get('token') ?? ''
  const navigate = useNavigate()
  const { status, user, login, register, logout, reloadOrganisations } = useAuth()

  const invitation = useQuery({
    queryKey: ['invitation', token],
    queryFn: () => apiFetch<InvitationInfo>(`/organisations/invitations/${token}`, { auth: false }),
    enabled: token !== '',
    retry: false,
  })
  const form = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: { full_name: '', password: '' },
  })

  const join = useMutation({
    mutationFn: async (values: FormValues | null) => {
      const info = invitation.data
      if (!info) return
      if (status !== 'signedIn') {
        if (!info.account_exists) {
          // Creating the account from the invitation also joins the organisation.
          await register({
            email: info.email,
            full_name: values?.full_name ?? '',
            password: values?.password ?? '',
            invitation_token: token,
          })
          return
        }
        await login(info.email, values?.password ?? '')
      }
      const joined = await apiFetch<Organisation>('/organisations/invitations/accept', {
        method: 'POST',
        body: { token },
      })
      await reloadOrganisations(joined.id)
    },
    onSuccess: () => navigate('/'),
  })

  if (token === '') {
    return (
      <AuthCard title="Invitation">
        <Alert color="red" variant="light">
          This link is incomplete. Open the link from the email again.
        </Alert>
      </AuthCard>
    )
  }
  if (invitation.isPending || status === 'loading') {
    return (
      <AuthCard title="Invitation">
        <Loader aria-label="Loading invitation" />
      </AuthCard>
    )
  }
  if (invitation.error) {
    return (
      <AuthCard title="Invitation">
        <FormError error={invitation.error} />
        <Anchor component={Link} to="/" size="sm">
          Go to LedgerNest
        </Anchor>
      </AuthCard>
    )
  }

  const info = invitation.data
  const signedInAsOther = status === 'signedIn' && user?.email !== info.email
  const errors = form.formState.errors
  const submit = form.handleSubmit((values) => {
    if (!info.account_exists) {
      if (values.full_name === '') {
        return form.setError('full_name', { message: 'Enter your name' })
      }
      if (values.password.length < 10) {
        return form.setError('password', { message: 'Use at least 10 characters' })
      }
    }
    join.mutate(values)
  })

  return (
    <AuthCard title={`Join ${info.organisation_name}`}>
      <Text>
        You were invited to join <b>{info.organisation_name}</b> as {info.role}. The invitation
        was sent to {info.email}.
      </Text>
      <FormError error={join.error} />

      {signedInAsOther && (
        <Stack>
          <Alert color="yellow" variant="light">
            You are signed in as {user?.email}. Sign out, then open this link again to join as{' '}
            {info.email}.
          </Alert>
          <Button variant="default" onClick={() => void logout()}>
            Sign out
          </Button>
        </Stack>
      )}

      {status === 'signedIn' && !signedInAsOther && (
        <Button loading={join.isPending} onClick={() => join.mutate(null)}>
          Join {info.organisation_name}
        </Button>
      )}

      {status === 'signedOut' && (
        <form onSubmit={submit} noValidate>
          <Stack>
            <Text c="dimmed" size="sm">
              {info.account_exists
                ? 'Sign in to accept.'
                : 'Create your account to accept. Your email address is the one above.'}
            </Text>
            {!info.account_exists && (
              <TextInput
                label="Your name"
                autoComplete="name"
                autoFocus
                error={errors.full_name?.message}
                {...form.register('full_name')}
              />
            )}
            <PasswordInput
              label={info.account_exists ? 'Password' : 'Choose a password'}
              description={info.account_exists ? undefined : 'At least 10 characters.'}
              autoComplete={info.account_exists ? 'current-password' : 'new-password'}
              error={errors.password?.message}
              {...form.register('password')}
            />
            <Button type="submit" loading={join.isPending}>
              {info.account_exists ? 'Sign in and join' : 'Create account and join'}
            </Button>
            {info.account_exists && (
              <Anchor component={Link} to="/forgot-password" size="sm">
                Forgot your password?
              </Anchor>
            )}
          </Stack>
        </form>
      )}
    </AuthCard>
  )
}
