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
import { AssetsPage } from '../features/assets/AssetsPage.tsx'
import { AccountsPage } from '../features/ledger/AccountsPage.tsx'
import { AccountTransactionsPage } from '../features/ledger/AccountTransactionsPage.tsx'
import { DimensionsPage } from '../features/ledger/DimensionsPage.tsx'
import { JournalEntryFormPage } from '../features/ledger/JournalEntryFormPage.tsx'
import { JournalEntryPage } from '../features/ledger/JournalEntryPage.tsx'
import { JournalListPage } from '../features/ledger/JournalListPage.tsx'
import { LedgerLayout } from '../features/ledger/LedgerLayout.tsx'
import { OpeningBalancesPage } from '../features/ledger/OpeningBalancesPage.tsx'
import { PeriodsPage } from '../features/ledger/PeriodsPage.tsx'
import { RevaluationPage } from '../features/ledger/RevaluationPage.tsx'
import { BudgetsPage } from '../features/ledger/BudgetsPage.tsx'
import { LoansPage } from '../features/ledger/LoansPage.tsx'
import { PayrollPage } from '../features/payroll/PayrollPage.tsx'
import { PayTestPage, PortalPage } from '../features/portal/PortalPage.tsx'
import { ApprovalsPage } from '../features/settings/ApprovalsPage.tsx'
import { AutomationPage } from '../features/settings/AutomationPage.tsx'
import { PortalSettingsPage } from '../features/settings/PortalSettingsPage.tsx'
import { ProjectPage } from '../features/projects/ProjectPage.tsx'
import { ProjectsPage } from '../features/projects/ProjectsPage.tsx'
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
import { AiSettingsPage } from '../features/ai/AiSettingsPage.tsx'
import { ReadDocumentPage } from '../features/ai/ReadDocumentPage.tsx'
import { PlatformPage } from '../features/platform/PlatformPage.tsx'
import { PlanPage } from '../features/settings/PlanPage.tsx'
import { AdjustmentFormPage } from '../features/inventory/AdjustmentFormPage.tsx'
import { AdjustmentListPage, AdjustmentPage } from '../features/inventory/AdjustmentPages.tsx'
import { InventoryLayout } from '../features/inventory/InventoryLayout.tsx'
import { ItemMovementsPage } from '../features/inventory/ItemMovementsPage.tsx'
import { StockPage } from '../features/inventory/StockPage.tsx'
import { TransferFormPage } from '../features/inventory/TransferFormPage.tsx'
import { TransferListPage, TransferPage } from '../features/inventory/TransferPages.tsx'
import { WarehousesPage } from '../features/inventory/WarehousesPage.tsx'
import { AssistantPage } from '../features/insights/AssistantPage.tsx'
import {
  AnomaliesPage,
  ClientsPage,
  ConsolidationPage,
  ForecastPage,
} from '../features/insights/InsightsPages.tsx'
import { ItemsPage } from '../features/items/ItemsPage.tsx'
import { RevenueSchedulesPage } from '../features/sales/RevenueSchedulesPage.tsx'
import { ExpenseFormPage } from '../features/purchases/ExpenseFormPage.tsx'
import { ExpenseListPage } from '../features/purchases/ExpenseListPage.tsx'
import { ExpensePage } from '../features/purchases/ExpensePage.tsx'
import { ItemReportPage } from '../features/reports/ItemReportPage.tsx'
import { QuotationFormPage } from '../features/sales/QuotationFormPage.tsx'
import { QuotationListPage } from '../features/sales/QuotationListPage.tsx'
import { QuotationPage } from '../features/sales/QuotationPage.tsx'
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
import { RequireAuth, RequireLevel, RequireRole, SignedOutOnly } from './guards.tsx'
import { navigation } from './navigation.ts'

// Pages that exist; the other navigation items still show a placeholder.
const BUILT = [
  '/',
  '/ledger',
  '/sales',
  '/purchases',
  '/inventory',
  '/projects',
  '/approvals',
  '/assistant',
  '/clients',
  '/payroll',
  '/banking',
  '/reports',
  '/items',
  '/platform',
]

export const router = createBrowserRouter([
  // Links from emails: they work whether or not the person is signed in.
  { path: '/forgot-password', element: <ForgotPasswordPage /> },
  { path: '/reset-password', element: <ResetPasswordPage /> },
  { path: '/verify-email', element: <VerifyEmailPage /> },
  { path: '/accept-invitation', element: <AcceptInvitationPage /> },
  // What a customer or vendor opens with their secret link: no account, no menu.
  { path: '/portal/:token', element: <PortalPage /> },
  { path: '/pay/test', element: <PayTestPage /> },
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
                  <RequireLevel module="ledger" level="draft">
                    <JournalEntryFormPage />
                  </RequireLevel>
                ),
              },
              { path: 'entries/:entryId', element: <JournalEntryPage /> },
              {
                path: 'entries/:entryId/edit',
                element: (
                  <RequireLevel module="ledger" level="draft">
                    <JournalEntryFormPage />
                  </RequireLevel>
                ),
              },
              { path: 'accounts', element: <AccountsPage /> },
              { path: 'accounts/:accountId', element: <AccountTransactionsPage /> },
              { path: 'periods', element: <PeriodsPage /> },
              { path: 'dimensions', element: <DimensionsPage /> },
              { path: 'opening-balances', element: <OpeningBalancesPage /> },
              { path: 'assets', element: <AssetsPage /> },
              { path: 'revaluation', element: <RevaluationPage /> },
              { path: 'budgets', element: <BudgetsPage /> },
              { path: 'loans', element: <LoansPage /> },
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
              { path: 'items', element: <ItemReportPage /> },
              { path: 'forecast', element: <ForecastPage /> },
              { path: 'check', element: <AnomaliesPage /> },
              { path: 'consolidated', element: <ConsolidationPage /> },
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
                  <RequireLevel module="purchases" level="draft">
                    <BillFormPage />
                  </RequireLevel>
                ),
              },
              {
                path: 'vendor-credits/new',
                element: (
                  <RequireLevel module="purchases" level="draft">
                    <BillFormPage kind="vendor_credit" />
                  </RequireLevel>
                ),
              },
              { path: 'bills/:billId', element: <BillPage /> },
              {
                path: 'bills/:billId/edit',
                element: (
                  <RequireLevel module="purchases" level="draft">
                    <BillFormPage />
                  </RequireLevel>
                ),
              },
              { path: 'orders', element: <PurchaseOrderListPage /> },
              {
                path: 'orders/new',
                element: (
                  <RequireLevel module="purchases" level="draft">
                    <PurchaseOrderFormPage />
                  </RequireLevel>
                ),
              },
              { path: 'orders/:orderId', element: <PurchaseOrderPage /> },
              {
                path: 'orders/:orderId/edit',
                element: (
                  <RequireLevel module="purchases" level="draft">
                    <PurchaseOrderFormPage />
                  </RequireLevel>
                ),
              },
              {
                path: 'read',
                element: (
                  <RequireLevel module="purchases" level="draft">
                    <ReadDocumentPage />
                  </RequireLevel>
                ),
              },
              { path: 'expenses', element: <ExpenseListPage /> },
              {
                path: 'expenses/new',
                element: (
                  <RequireLevel module="purchases" level="post">
                    <ExpenseFormPage />
                  </RequireLevel>
                ),
              },
              { path: 'expenses/:expenseId', element: <ExpensePage /> },
              { path: 'vendors', element: <VendorsPage /> },
              { path: 'payments', element: <VendorPaymentListPage /> },
              {
                path: 'payments/new',
                element: (
                  <RequireLevel module="purchases" level="post">
                    <VendorPaymentFormPage />
                  </RequireLevel>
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
                  <RequireLevel module="sales" level="draft">
                    <InvoiceFormPage />
                  </RequireLevel>
                ),
              },
              {
                path: 'credit-notes/new',
                element: (
                  <RequireLevel module="sales" level="draft">
                    <InvoiceFormPage kind="credit_note" />
                  </RequireLevel>
                ),
              },
              { path: 'invoices/:invoiceId', element: <InvoicePage /> },
              {
                path: 'invoices/:invoiceId/edit',
                element: (
                  <RequireLevel module="sales" level="draft">
                    <InvoiceFormPage />
                  </RequireLevel>
                ),
              },
              { path: 'quotations', element: <QuotationListPage /> },
              {
                path: 'quotations/new',
                element: (
                  <RequireLevel module="sales" level="draft">
                    <QuotationFormPage />
                  </RequireLevel>
                ),
              },
              { path: 'quotations/:quotationId', element: <QuotationPage /> },
              {
                path: 'quotations/:quotationId/edit',
                element: (
                  <RequireLevel module="sales" level="draft">
                    <QuotationFormPage />
                  </RequireLevel>
                ),
              },
              { path: 'customers', element: <CustomersPage /> },
              { path: 'customers/:customerId/statement', element: <CustomerStatementPage /> },
              { path: 'payments', element: <PaymentListPage /> },
              {
                path: 'payments/new',
                element: (
                  <RequireLevel module="sales" level="post">
                    <PaymentFormPage />
                  </RequireLevel>
                ),
              },
              { path: 'payments/:paymentId', element: <PaymentPage /> },
              { path: 'deferred', element: <RevenueSchedulesPage /> },
              { path: 'settings', element: <SalesSettingsPage /> },
            ],
          },
          ...navigation
            .filter((item) => !BUILT.includes(item.path))
            .map((item) => ({
              path: item.path,
              element: <ComingSoon title={item.label} summary={item.summary} />,
            })),
          { path: 'items', element: <ItemsPage /> },
          { path: 'approvals', element: <ApprovalsPage /> },
          {
            path: 'assistant',
            element: (
              <RequireLevel module="reports" level="view">
                <AssistantPage />
              </RequireLevel>
            ),
          },
          {
            path: 'clients',
            element: <ClientsPage />,
          },
          {
            path: 'settings/automation',
            element: (
              <RequireRole minimum="admin">
                <AutomationPage />
              </RequireRole>
            ),
          },
          {
            path: 'settings/portal',
            element: (
              <RequireRole minimum="admin">
                <PortalSettingsPage />
              </RequireRole>
            ),
          },
          {
            path: 'projects',
            element: (
              <RequireLevel module="sales" level="view">
                <ProjectsPage />
              </RequireLevel>
            ),
          },
          {
            path: 'projects/:projectId',
            element: (
              <RequireLevel module="sales" level="view">
                <ProjectPage />
              </RequireLevel>
            ),
          },
          {
            path: 'payroll',
            element: (
              <RequireLevel module="ledger" level="view">
                <PayrollPage />
              </RequireLevel>
            ),
          },
          {
            path: 'inventory',
            element: (
              <RequireLevel module="inventory" level="view">
                <InventoryLayout />
              </RequireLevel>
            ),
            children: [
              { index: true, element: <StockPage /> },
              { path: 'items/:itemId', element: <ItemMovementsPage /> },
              { path: 'adjustments', element: <AdjustmentListPage /> },
              {
                path: 'adjustments/new',
                element: (
                  <RequireLevel module="inventory" level="post">
                    <AdjustmentFormPage />
                  </RequireLevel>
                ),
              },
              { path: 'adjustments/:adjustmentId', element: <AdjustmentPage /> },
              { path: 'transfers', element: <TransferListPage /> },
              {
                path: 'transfers/new',
                element: (
                  <RequireLevel module="inventory" level="post">
                    <TransferFormPage />
                  </RequireLevel>
                ),
              },
              { path: 'transfers/:transferId', element: <TransferPage /> },
              { path: 'warehouses', element: <WarehousesPage /> },
            ],
          },
          { path: 'settings/organisation', element: <OrganisationPage /> },
          { path: 'settings/plan', element: <PlanPage /> },
          { path: 'platform', element: <PlatformPage /> },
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
            path: 'settings/ai',
            element: (
              <RequireRole minimum="admin">
                <AiSettingsPage />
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
