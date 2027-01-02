import { createBrowserRouter } from 'react-router'

import { AppLayout } from '../components/AppLayout.tsx'
import { ComingSoon } from '../components/ComingSoon.tsx'
import { AcceptInvitationPage } from '../features/auth/AcceptInvitationPage.tsx'
import { ForgotPasswordPage } from '../features/auth/ForgotPasswordPage.tsx'
import { LoginPage } from '../features/auth/LoginPage.tsx'
import { ResetPasswordPage } from '../features/auth/ResetPasswordPage.tsx'
import { VerifyEmailPage } from '../features/auth/VerifyEmailPage.tsx'
import { RegisterPage } from '../features/auth/RegisterPage.tsx'
import { BankAccountPage } from '../features/banking/BankAccountPage.tsx'
import { BankAccountsPage } from '../features/banking/BankAccountsPage.tsx'
import { DashboardPage } from '../features/dashboard/DashboardPage.tsx'
import { AccountsPage } from '../features/ledger/AccountsPage.tsx'
import { AccountTransactionsPage } from '../features/ledger/AccountTransactionsPage.tsx'
import { DimensionsPage } from '../features/ledger/DimensionsPage.tsx'
import { JournalEntryFormPage } from '../features/ledger/JournalEntryFormPage.tsx'
import { JournalEntryPage } from '../features/ledger/JournalEntryPage.tsx'
import { JournalListPage } from '../features/ledger/JournalListPage.tsx'
import { LedgerLayout } from '../features/ledger/LedgerLayout.tsx'
import { OpeningBalancesPage } from '../features/ledger/OpeningBalancesPage.tsx'
import { PeriodsPage } from '../features/ledger/PeriodsPage.tsx'
import { BillFormPage } from '../features/purchases/BillFormPage.tsx'
import { BillListPage } from '../features/purchases/BillListPage.tsx'
import { BillPage } from '../features/purchases/BillPage.tsx'
import { PaymentFormPage as VendorPaymentFormPage } from '../features/purchases/PaymentFormPage.tsx'
import { PaymentListPage as VendorPaymentListPage } from '../features/purchases/PaymentListPage.tsx'
import { PaymentPage as VendorPaymentPage } from '../features/purchases/PaymentPage.tsx'
import { PurchaseOrderFormPage } from '../features/purchases/PurchaseOrderFormPage.tsx'
import { PurchaseOrderListPage } from '../features/purchases/PurchaseOrderListPage.tsx'
import { PurchaseOrderPage } from '../features/purchases/PurchaseOrderPage.tsx'
import { PurchasesLayout } from '../features/purchases/PurchasesLayout.tsx'
import { PurchasesSettingsPage } from '../features/purchases/PurchasesSettingsPage.tsx'
import { VendorsPage } from '../features/purchases/VendorsPage.tsx'
import { AgedPayablesPage } from '../features/reports/AgedPayablesPage.tsx'
import { AgedReceivablesPage } from '../features/reports/AgedReceivablesPage.tsx'
import { BalanceSheetPage } from '../features/reports/BalanceSheetPage.tsx'
import { CashFlowPage } from '../features/reports/CashFlowPage.tsx'
import { ProfitAndLossPage } from '../features/reports/ProfitAndLossPage.tsx'
import { ReportsLayout } from '../features/reports/ReportsLayout.tsx'
import { TaxReportPage } from '../features/reports/TaxReportPage.tsx'
import { TrialBalancePage } from '../features/reports/TrialBalancePage.tsx'
import { CustomersPage } from '../features/sales/CustomersPage.tsx'
import { CustomerStatementPage } from '../features/sales/CustomerStatementPage.tsx'
import { InvoiceFormPage } from '../features/sales/InvoiceFormPage.tsx'
import { InvoiceListPage } from '../features/sales/InvoiceListPage.tsx'
import { InvoicePage } from '../features/sales/InvoicePage.tsx'
import { PaymentFormPage } from '../features/sales/PaymentFormPage.tsx'
import { PaymentListPage } from '../features/sales/PaymentListPage.tsx'
import { PaymentPage } from '../features/sales/PaymentPage.tsx'
import { SalesLayout } from '../features/sales/SalesLayout.tsx'
import { SalesSettingsPage } from '../features/sales/SalesSettingsPage.tsx'
import { AuditLogPage } from '../features/settings/AuditLogPage.tsx'
import { CompaniesPage } from '../features/settings/CompaniesPage.tsx'
import { NumberingPage } from '../features/settings/NumberingPage.tsx'
import { SecurityPage } from '../features/settings/SecurityPage.tsx'
import { RolesPage } from '../features/settings/RolesPage.tsx'
import { MembersPage } from '../features/settings/MembersPage.tsx'
import { OrganisationPage } from '../features/settings/OrganisationPage.tsx'
import { RequireAuth, RequireRole, SignedOutOnly } from './guards.tsx'
import { navigation } from './navigation.ts'

// Pages that exist; the other navigation items still show a placeholder.
const BUILT = ['/', '/ledger', '/sales', '/purchases', '/banking', '/reports']

export const router = createBrowserRouter([
  // Links from emails: they work whether or not the person is signed in.
  { path: '/forgot-password', element: <ForgotPasswordPage /> },
  { path: '/reset-password', element: <ResetPasswordPage /> },
  { path: '/verify-email', element: <VerifyEmailPage /> },
  { path: '/accept-invitation', element: <AcceptInvitationPage /> },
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
              { path: 'dimensions', element: <DimensionsPage /> },
              { path: 'opening-balances', element: <OpeningBalancesPage /> },
            ],
          },
          {
            path: 'reports',
            element: <ReportsLayout />,
            children: [
              { index: true, element: <TrialBalancePage /> },
              { path: 'profit-and-loss', element: <ProfitAndLossPage /> },
              { path: 'balance-sheet', element: <BalanceSheetPage /> },
              { path: 'cash-flow', element: <CashFlowPage /> },
              { path: 'aged-receivables', element: <AgedReceivablesPage /> },
              { path: 'aged-payables', element: <AgedPayablesPage /> },
              { path: 'tax', element: <TaxReportPage /> },
            ],
          },
          { path: 'banking', element: <BankAccountsPage /> },
          { path: 'banking/:bankAccountId', element: <BankAccountPage /> },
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
              {
                path: 'vendor-credits/new',
                element: (
                  <RequireRole minimum="clerk">
                    <BillFormPage kind="vendor_credit" />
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
              { path: 'orders', element: <PurchaseOrderListPage /> },
              {
                path: 'orders/new',
                element: (
                  <RequireRole minimum="clerk">
                    <PurchaseOrderFormPage />
                  </RequireRole>
                ),
              },
              { path: 'orders/:orderId', element: <PurchaseOrderPage /> },
              {
                path: 'orders/:orderId/edit',
                element: (
                  <RequireRole minimum="clerk">
                    <PurchaseOrderFormPage />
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
              {
                path: 'credit-notes/new',
                element: (
                  <RequireRole minimum="clerk">
                    <InvoiceFormPage kind="credit_note" />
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
              { path: 'customers/:customerId/statement', element: <CustomerStatementPage /> },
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
          { path: 'settings/companies', element: <CompaniesPage /> },
          { path: 'settings/numbering', element: <NumberingPage /> },
          { path: 'settings/security', element: <SecurityPage /> },
          {
            path: 'settings/members',
            element: (
              <RequireRole minimum="admin">
                <MembersPage />
              </RequireRole>
            ),
          },
          {
            path: 'settings/roles',
            element: (
              <RequireRole minimum="admin">
                <RolesPage />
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
