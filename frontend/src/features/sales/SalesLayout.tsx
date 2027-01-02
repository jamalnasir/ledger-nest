import { Stack, Tabs, Text, Title } from '@mantine/core'
import { Outlet, useLocation, useNavigate } from 'react-router'

const TABS = [
  { value: '/sales', label: 'Invoices' },
  { value: '/sales/quotations', label: 'Quotations' },
  { value: '/sales/customers', label: 'Customers' },
  { value: '/sales/payments', label: 'Payments received' },
  { value: '/sales/deferred', label: 'Deferred revenue' },
  { value: '/sales/settings', label: 'Tax rates and settings' },
]

export function SalesLayout() {
  const { pathname } = useLocation()
  const navigate = useNavigate()
  const active =
    TABS.slice(1).find((tab) => pathname.startsWith(tab.value))?.value ?? TABS[0].value

  return (
    <Stack>
      <div>
        <Title order={2}>Sales</Title>
        <Text c="dimmed">Customers, invoices and the payments received against them.</Text>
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
