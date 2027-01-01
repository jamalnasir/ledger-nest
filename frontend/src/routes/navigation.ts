import type { Role } from '../api/types.ts'

export interface NavigationItem {
  path: string
  label: string
  summary: string
  /** The least powerful role that may open the page. Omitted: every member. */
  minimumRole?: Role
}

export const navigation: NavigationItem[] = [
  { path: '/', label: 'Dashboard', summary: 'Cash, what is owed, profit, and what needs attention.' },
  { path: '/ledger', label: 'General ledger', summary: 'Chart of accounts, journals and periods.' },
  { path: '/sales', label: 'Sales', summary: 'Customers, invoices and payments received.' },
  { path: '/purchases', label: 'Purchases', summary: 'Vendors, bills and payments made.' },
  { path: '/banking', label: 'Banking', summary: 'Bank accounts, statements and reconciliation.' },
  { path: '/reports', label: 'Reports', summary: 'Trial balance, profit and loss, balance sheet, aged receivables and payables.' },
]

export const settingsNavigation: NavigationItem[] = [
  { path: '/settings/organisation', label: 'Organisation', summary: 'Name and currency.' },
  {
    path: '/settings/members',
    label: 'Members',
    summary: 'People and their roles.',
    minimumRole: 'admin',
  },
  {
    path: '/settings/audit-log',
    label: 'Audit log',
    summary: 'Who changed what, and when.',
    minimumRole: 'admin',
  },
]
