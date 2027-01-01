import { Alert, Anchor, Loader } from '@mantine/core'
import { useQuery } from '@tanstack/react-query'
import { Link, useSearchParams } from 'react-router'

import { apiFetch } from '../../api/client.ts'
import { FormError } from '../../components/FormError.tsx'
import { useAuth } from './auth-context.ts'
import { AuthCard } from './AuthCard.tsx'

/** Opened from the link in a "confirm your email address" email. */
export function VerifyEmailPage() {
  const [params] = useSearchParams()
  const token = params.get('token') ?? ''
  const { status, reloadOrganisations } = useAuth()

  // A query, so the link is used once even if the page renders twice.
  const confirm = useQuery({
    queryKey: ['verify-email', token],
    queryFn: async () => {
      await apiFetch('/auth/verify-email/confirm', { method: 'POST', body: { token }, auth: false })
      // Refreshes the signed-in user, so the reminder to confirm goes away.
      if (status === 'signedIn') await reloadOrganisations()
      return true
    },
    enabled: token !== '' && status !== 'loading',
    retry: false,
    staleTime: Infinity,
  })

  return (
    <AuthCard title="Confirm your email address">
      {token === '' && (
        <Alert color="red" variant="light">
          This link is incomplete. Open the link from the email again.
        </Alert>
      )}
      {confirm.isPending && token !== '' && <Loader aria-label="Confirming" />}
      <FormError error={confirm.error} />
      {confirm.isSuccess && (
        <Alert color="green" variant="light">
          Thank you. Your email address is confirmed.
        </Alert>
      )}
      <Anchor component={Link} to="/" size="sm">
        {status === 'signedIn' ? 'Back to LedgerNest' : 'Sign in'}
      </Anchor>
    </AuthCard>
  )
}
