export interface NavigationItem {
  path: string
  label: string
  summary: string
}

export const navigation: NavigationItem[] = [
  { path: '/', label: 'Dashboard', summary: 'Overview of the organisation.' },
  { path: '/ledger', label: 'General ledger', summary: 'Chart of accounts, journals and periods.' },
  { path: '/sales', label: 'Sales', summary: 'Customers, invoices, credit notes and receipts.' },
  { path: '/purchases', label: 'Purchases', summary: 'Vendors, bills and payments.' },
  { path: '/banking', label: 'Banking', summary: 'Bank accounts and reconciliation.' },
  { path: '/reports', label: 'Reports', summary: 'Trial balance, profit and loss, balance sheet.' },
]
