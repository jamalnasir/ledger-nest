import { createBrowserRouter } from 'react-router'

import { AppLayout } from '../components/AppLayout.tsx'
import { ComingSoon } from '../components/ComingSoon.tsx'
import { LoginPage } from '../features/auth/LoginPage.tsx'
import { RegisterPage } from '../features/auth/RegisterPage.tsx'
import { DashboardPage } from '../features/dashboard/DashboardPage.tsx'
import { AccountsPage } from '../features/ledger/AccountsPage.tsx'
import { AccountTransactionsPage } from '../features/ledger/AccountTransactionsPage.tsx'
import { JournalEntryFormPage } from '../features/ledger/JournalEntryFormPage.tsx'
import { JournalEntryPage } from '../features/ledger/JournalEntryPage.tsx'
import { JournalListPage } from '../features/ledger/JournalListPage.tsx'
import { LedgerLayout } from '../features/ledger/LedgerLayout.tsx'
import { PeriodsPage } from '../features/ledger/PeriodsPage.tsx'
import { BalanceSheetPage } from '../features/reports/BalanceSheetPage.tsx'
import { ProfitAndLossPage } from '../features/reports/ProfitAndLossPage.tsx'
import { ReportsLayout } from '../features/reports/ReportsLayout.tsx'
import { TrialBalancePage } from '../features/reports/TrialBalancePage.tsx'
import { AuditLogPage } from '../features/settings/AuditLogPage.tsx'
import { MembersPage } from '../features/settings/MembersPage.tsx'
import { OrganisationPage } from '../features/settings/OrganisationPage.tsx'
import { RequireAuth, RequireRole, SignedOutOnly } from './guards.tsx'
import { navigation } from './navigation.ts'

// Pages that exist; the other navigation items still show a placeholder.
const BUILT = ['/', '/ledger', '/reports']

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
          {
            path: 'ledger',
            element: <LedgerLayout />,
            children: [
              { index: true, element: <JournalListPage /> },
              {
                path: 'entries/new',
                element: (
                  <RequireRole minimum="clerk">
                    <JournalEntryFormPage />
                  </RequireRole>
                ),
              },
              { path: 'entries/:entryId', element: <JournalEntryPage /> },
              {
                path: 'entries/:entryId/edit',
                element: (
                  <RequireRole minimum="clerk">
                    <JournalEntryFormPage />
                  </RequireRole>
                ),
              },
              { path: 'accounts', element: <AccountsPage /> },
              { path: 'accounts/:accountId', element: <AccountTransactionsPage /> },
              { path: 'periods', element: <PeriodsPage /> },
            ],
          },
          {
            path: 'reports',
            element: <ReportsLayout />,
            children: [
              { index: true, element: <TrialBalancePage /> },
              { path: 'profit-and-loss', element: <ProfitAndLossPage /> },
              { path: 'balance-sheet', element: <BalanceSheetPage /> },
            ],
          },
          ...navigation
            .filter((item) => !BUILT.includes(item.path))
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
