import { createBrowserRouter } from 'react-router'

import { AppLayout } from '../components/AppLayout.tsx'
import { ComingSoon } from '../components/ComingSoon.tsx'
import { LoginPage } from '../features/auth/LoginPage.tsx'
import { RegisterPage } from '../features/auth/RegisterPage.tsx'
import { DashboardPage } from '../features/dashboard/DashboardPage.tsx'
import { AuditLogPage } from '../features/settings/AuditLogPage.tsx'
import { MembersPage } from '../features/settings/MembersPage.tsx'
import { OrganisationPage } from '../features/settings/OrganisationPage.tsx'
import { RequireAuth, RequireRole, SignedOutOnly } from './guards.tsx'
import { navigation } from './navigation.ts'

export const router = createBrowserRouter([
  {
    element: <SignedOutOnly />,
    children: [
      { path: '/login', element: <LoginPage /> },
      { path: '/register', element: <RegisterPage /> },
    ],
  },
  {
    element: <RequireAuth />,
    children: [
      {
        path: '/',
        element: <AppLayout />,
        children: [
          { index: true, element: <DashboardPage /> },
          ...navigation
            .filter((item) => item.path !== '/')
            .map((item) => ({
              path: item.path,
              element: <ComingSoon title={item.label} summary={item.summary} />,
            })),
          { path: 'settings/organisation', element: <OrganisationPage /> },
          {
            path: 'settings/members',
            element: (
              <RequireRole minimum="admin">
                <MembersPage />
              </RequireRole>
            ),
          },
          {
            path: 'settings/audit-log',
            element: (
              <RequireRole minimum="admin">
                <AuditLogPage />
              </RequireRole>
            ),
          },
          {
            path: '*',
            element: (
              <ComingSoon title="Page not found" summary="No page at this address." note="" />
            ),
          },
        ],
      },
    ],
  },
])
