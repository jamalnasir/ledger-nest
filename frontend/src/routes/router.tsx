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
import { BillFormPage } from '../features/purchases/BillFormPage.tsx'
import { BillListPage } from '../features/purchases/BillListPage.tsx'
import { BillPage } from '../features/purchases/BillPage.tsx'
import { PaymentFormPage as VendorPaymentFormPage } from '../features/purchases/PaymentFormPage.tsx'
import { PaymentListPage as VendorPaymentListPage } from '../features/purchases/PaymentListPage.tsx'
import { PaymentPage as VendorPaymentPage } from '../features/purchases/PaymentPage.tsx'
import { PurchasesLayout } from '../features/purchases/PurchasesLayout.tsx'
import { PurchasesSettingsPage } from '../features/purchases/PurchasesSettingsPage.tsx'
import { VendorsPage } from '../features/purchases/VendorsPage.tsx'
import { AgedPayablesPage } from '../features/reports/AgedPayablesPage.tsx'
import { AgedReceivablesPage } from '../features/reports/AgedReceivablesPage.tsx'
import { BalanceSheetPage } from '../features/reports/BalanceSheetPage.tsx'
import { ProfitAndLossPage } from '../features/reports/ProfitAndLossPage.tsx'
import { ReportsLayout } from '../features/reports/ReportsLayout.tsx'
import { TrialBalancePage } from '../features/reports/TrialBalancePage.tsx'
import { CustomersPage } from '../features/sales/CustomersPage.tsx'
import { InvoiceFormPage } from '../features/sales/InvoiceFormPage.tsx'
import { InvoiceListPage } from '../features/sales/InvoiceListPage.tsx'
import { InvoicePage } from '../features/sales/InvoicePage.tsx'
import { PaymentFormPage } from '../features/sales/PaymentFormPage.tsx'
import { PaymentListPage } from '../features/sales/PaymentListPage.tsx'
import { PaymentPage } from '../features/sales/PaymentPage.tsx'
import { SalesLayout } from '../features/sales/SalesLayout.tsx'
import { SalesSettingsPage } from '../features/sales/SalesSettingsPage.tsx'
import { AuditLogPage } from '../features/settings/AuditLogPage.tsx'
import { MembersPage } from '../features/settings/MembersPage.tsx'
import { OrganisationPage } from '../features/settings/OrganisationPage.tsx'
import { RequireAuth, RequireRole, SignedOutOnly } from './guards.tsx'
import { navigation } from './navigation.ts'

// Pages that exist; the other navigation items still show a placeholder.
const BUILT = ['/', '/ledger', '/sales', '/purchases', '/reports']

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
              { path: 'aged-receivables', element: <AgedReceivablesPage /> },
              { path: 'aged-payables', element: <AgedPayablesPage /> },
            ],
          },
          {
            path: 'purchases',
            element: <PurchasesLayout />,
            children: [
              { index: true, element: <BillListPage /> },
              {
                path: 'bills/new',
                element: (
                  <RequireRole minimum="clerk">
                    <BillFormPage />
                  </RequireRole>
                ),
              },
              { path: 'bills/:billId', element: <BillPage /> },
              {
                path: 'bills/:billId/edit',
                element: (
                  <RequireRole minimum="clerk">
                    <BillFormPage />
                  </RequireRole>
                ),
              },
              { path: 'vendors', element: <VendorsPage /> },
              { path: 'payments', element: <VendorPaymentListPage /> },
              {
                path: 'payments/new',
                element: (
                  <RequireRole minimum="accountant">
                    <VendorPaymentFormPage />
                  </RequireRole>
                ),
              },
              { path: 'payments/:paymentId', element: <VendorPaymentPage /> },
              { path: 'settings', element: <PurchasesSettingsPage /> },
            ],
          },
          {
            path: 'sales',
            element: <SalesLayout />,
            children: [
              { index: true, element: <InvoiceListPage /> },
              {
                path: 'invoices/new',
                element: (
                  <RequireRole minimum="clerk">
                    <InvoiceFormPage />
                  </RequireRole>
                ),
              },
              { path: 'invoices/:invoiceId', element: <InvoicePage /> },
              {
                path: 'invoices/:invoiceId/edit',
                element: (
                  <RequireRole minimum="clerk">
                    <InvoiceFormPage />
                  </RequireRole>
                ),
              },
              { path: 'customers', element: <CustomersPage /> },
              { path: 'payments', element: <PaymentListPage /> },
              {
                path: 'payments/new',
                element: (
                  <RequireRole minimum="accountant">
                    <PaymentFormPage />
                  </RequireRole>
                ),
              },
              { path: 'payments/:paymentId', element: <PaymentPage /> },
              { path: 'settings', element: <SalesSettingsPage /> },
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
