import { Center, Loader } from '@mantine/core'
import type { ReactNode } from 'react'
import { Navigate, Outlet, useLocation } from 'react-router'

import { type Role, roleAtLeast } from '../api/types.ts'
import { ComingSoon } from '../components/ComingSoon.tsx'
import { useAuth } from '../features/auth/auth-context.ts'

function FullPageLoader() {
  return (
    <Center mih="100vh">
      <Loader aria-label="Loading" />
    </Center>
  )
}

/** Pages for signed-in users. Others are sent to the sign-in page. */
export function RequireAuth() {
  const { status } = useAuth()
  const location = useLocation()
  if (status === 'loading') return <FullPageLoader />
  if (status === 'signedOut') return <Navigate to="/login" replace state={{ from: location }} />
  return <Outlet />
}

/** The sign-in and sign-up pages. Signed-in users are sent into the app. */
export function SignedOutOnly() {
  const { status } = useAuth()
  const location = useLocation()
  if (status === 'loading') return <FullPageLoader />
  if (status === 'signedIn') {
    const from = (location.state as { from?: { pathname?: string } } | null)?.from?.pathname
    return <Navigate to={from ?? '/'} replace />
  }
  return <Outlet />
}

/** Hides a page from roles below `minimum`. The API enforces the same rule. */
export function RequireRole({ minimum, children }: { minimum: Role; children: ReactNode }) {
  const { organisation } = useAuth()
  if (!organisation || !roleAtLeast(organisation.role, minimum)) {
    return (
      <ComingSoon
        title="Not available"
        summary={`This page needs the ${minimum} role or higher.`}
        note=""
      />
    )
  }
  return children
}
