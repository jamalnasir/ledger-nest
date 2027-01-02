import { Stack, Tabs, Text, Title } from '@mantine/core'
import { Outlet, useLocation, useNavigate } from 'react-router'

const TABS = [
  { value: '/reports', label: 'Trial balance' },
  { value: '/reports/profit-and-loss', label: 'Profit and loss' },
  { value: '/reports/balance-sheet', label: 'Balance sheet' },
  { value: '/reports/cash-flow', label: 'Cash flow' },
  { value: '/reports/aged-receivables', label: 'Aged receivables' },
  { value: '/reports/aged-payables', label: 'Aged payables' },
  { value: '/reports/tax', label: 'Tax report' },
  { value: '/reports/items', label: 'Sales by item' },
  { value: '/reports/forecast', label: 'Cash forecast' },
  { value: '/reports/check', label: 'Entries to check' },
  { value: '/reports/consolidated', label: 'Consolidated' },
]

export function ReportsLayout() {
  const { pathname } = useLocation()
  const navigate = useNavigate()
  const active =
    TABS.slice(1).find((tab) => pathname.startsWith(tab.value))?.value ?? TABS[0].value

  return (
    <Stack>
      <div>
        <Title order={2}>Reports</Title>
        <Text c="dimmed">Read from posted entries, invoices, bills and payments. Drafts are not included.</Text>
      </div>
      <Tabs value={active} onChange={(value) => value && void navigate(value)}>
        <Tabs.List>
          {TABS.map((tab) => (
            <Tabs.Tab key={tab.value} value={tab.value}>
              {tab.label}
            </Tabs.Tab>
          ))}
        </Tabs.List>
      </Tabs>
      <Outlet />
    </Stack>
  )
}
