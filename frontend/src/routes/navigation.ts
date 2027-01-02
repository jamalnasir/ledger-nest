import type { Module, Role } from '../api/types.ts'

export interface NavigationItem {
  path: string
  label: string
  summary: string
  /** The least powerful role that may open the page. Omitted: every member. */
  minimumRole?: Role
  /** The module the page belongs to; hidden from a member with no access to it. */
  module?: Module
  /** Pages inside this one, shown under it in the menu while it is open. */
  children?: { path: string; label: string }[]
}

export const navigation: NavigationItem[] = [
  { path: '/', label: 'Dashboard', summary: 'Cash, what is owed, profit, and what needs attention.' },
  {
    path: '/ledger',
    module: 'ledger',
    label: 'General ledger',
    summary: 'Chart of accounts, journals and periods.',
    children: [
      { path: '/ledger', label: 'Journal entries' },
      { path: '/ledger/accounts', label: 'Chart of accounts' },
      { path: '/ledger/periods', label: 'Periods' },
      { path: '/ledger/dimensions', label: 'Branches and departments' },
      { path: '/ledger/opening-balances', label: 'Opening balances' },
      { path: '/ledger/assets', label: 'Fixed assets' },
      { path: '/ledger/revaluation', label: 'Currency revaluation' },
      { path: '/ledger/budgets', label: 'Budgets' },
      { path: '/ledger/loans', label: 'Loans' },
    ],
  },
  {
    path: '/sales',
    module: 'sales',
    label: 'Sales',
    summary: 'Customers, invoices and payments received.',
    children: [
      { path: '/sales', label: 'Invoices' },
      { path: '/sales/quotations', label: 'Quotations' },
      { path: '/sales/customers', label: 'Customers' },
      { path: '/sales/payments', label: 'Payments received' },
      { path: '/sales/deferred', label: 'Deferred revenue' },
      { path: '/sales/settings', label: 'Tax rates and settings' },
    ],
  },
  {
    path: '/purchases',
    module: 'purchases',
    label: 'Purchases',
    summary: 'Vendors, bills and payments made.',
    children: [
      { path: '/purchases', label: 'Bills' },
      { path: '/purchases/orders', label: 'Purchase orders' },
      { path: '/purchases/expenses', label: 'Expenses' },
      { path: '/purchases/read', label: 'Read a document' },
      { path: '/purchases/vendors', label: 'Vendors' },
      { path: '/purchases/payments', label: 'Payments made' },
      { path: '/purchases/settings', label: 'Settings' },
    ],
  },
  {
    path: '/items',
    label: 'Products and services',
    summary: 'What you sell and buy, with prices, accounts and tax.',
  },
  {
    path: '/projects',
    module: 'sales',
    label: 'Projects',
    summary: 'Jobs for customers: time, income, costs and profit.',
  },
  {
    path: '/payroll',
    module: 'ledger',
    label: 'Payroll',
    summary: 'Payroll runs from your HR system, checked and posted to the books.',
  },
  {
    path: '/assistant',
    module: 'reports',
    label: 'Ask the books',
    summary: 'Ask a question about your figures in your own words.',
  },
  {
    path: '/clients',
    label: 'My organisations',
    summary: 'Every organisation you belong to, with what is waiting in each.',
  },
  {
    path: '/approvals',
    label: 'Approvals',
    summary: 'Documents waiting for someone to approve them, and the rules for that.',
  },
  {
    path: '/inventory',
    module: 'inventory',
    label: 'Inventory',
    summary: 'Stock on hand, warehouses, adjustments and transfers.',
    children: [
      { path: '/inventory', label: 'Stock on hand' },
      { path: '/inventory/adjustments', label: 'Stock adjustments' },
      { path: '/inventory/transfers', label: 'Stock transfers' },
      { path: '/inventory/warehouses', label: 'Warehouses and settings' },
    ],
  },
  {
    path: '/banking',
    module: 'banking',
    label: 'Banking',
    summary: 'Bank accounts, statements and reconciliation.',
  },
  {
    path: '/reports',
    module: 'reports',
    label: 'Reports',
    summary: 'Trial balance, profit and loss, balance sheet, aged receivables and payables, tax.',
    children: [
      { path: '/reports', label: 'Trial balance' },
      { path: '/reports/profit-and-loss', label: 'Profit and loss' },
      { path: '/reports/balance-sheet', label: 'Balance sheet' },
      { path: '/reports/cash-flow', label: 'Cash flow' },
      { path: '/reports/aged-receivables', label: 'Aged receivables' },
      { path: '/reports/aged-payables', label: 'Aged payables' },
      { path: '/reports/tax', label: 'Tax report' },
      { path: '/reports/items', label: 'Sales by item' },
      { path: '/reports/forecast', label: 'Cash forecast' },
      { path: '/reports/check', label: 'Entries to check' },
      { path: '/reports/consolidated', label: 'Consolidated' },
    ],
  },
]

export const settingsNavigation: NavigationItem[] = [
  { path: '/settings/organisation', label: 'Organisation', summary: 'Name and currency.' },
  {
    path: '/settings/plan',
    label: 'Plan and usage',
    summary: 'What the plan allows and how much of it is used.',
  },
  {
    path: '/settings/companies',
    label: 'Companies',
    summary: 'The legal entities of the organisation, each with its own books.',
  },
  {
    path: '/settings/numbering',
    module: 'ledger',
    label: 'Document numbers',
    summary: 'Prefixes and next numbers of invoices, bills, payments and orders.',
  },
  {
    path: '/settings/members',
    label: 'Members',
    summary: 'People and their roles.',
    minimumRole: 'admin',
  },
  {
    path: '/settings/roles',
    label: 'Roles',
    summary: 'Roles of your own, with a level for each part of the application.',
    minimumRole: 'admin',
  },
  {
    path: '/settings/automation',
    label: 'Automation',
    summary: 'Reminders for overdue invoices, and invoices made again on a schedule.',
    minimumRole: 'admin',
  },
  {
    path: '/settings/portal',
    label: 'Portals and payment',
    summary: 'Links for customers and vendors to see their documents, and paying online.',
    minimumRole: 'admin',
  },
  {
    path: '/settings/ai',
    label: 'AI',
    summary: 'Connect an AI provider, allow it for the company, and see what it was asked.',
    minimumRole: 'admin',
  },
  {
    path: '/settings/security',
    label: 'Security',
    summary: 'Two-factor sign-in, sessions and sign-in history of your own account.',
  },
  {
    path: '/settings/audit-log',
    label: 'Audit log',
    summary: 'Who changed what, and when.',
    minimumRole: 'admin',
  },
]

/** Whether `pathname` is `path` or a page under it. */
export function isUnder(pathname: string, path: string): boolean {
  return path === '/' ? pathname === '/' : pathname === path || pathname.startsWith(`${path}/`)
}

/**
 * The child of `item` that `pathname` belongs to: the longest path that matches. The
 * first child has the section's own path, so it is the answer for any other page there.
 */
export function activeChild(item: NavigationItem, pathname: string): string | null {
  const matches = (item.children ?? []).filter((child) => isUnder(pathname, child.path))
  if (matches.length === 0) return null
  return matches.reduce((best, child) => (child.path.length > best.path.length ? child : best)).path
}
