import { Stack, Tabs, Text, Title } from '@mantine/core'
import { Outlet, useLocation, useNavigate } from 'react-router'

const TABS = [
  { value: '/purchases', label: 'Bills' },
  { value: '/purchases/orders', label: 'Purchase orders' },
  { value: '/purchases/expenses', label: 'Expenses' },
  { value: '/purchases/read', label: 'Read a document' },
  { value: '/purchases/vendors', label: 'Vendors' },
  { value: '/purchases/payments', label: 'Payments made' },
  { value: '/purchases/settings', label: 'Settings' },
]

export function PurchasesLayout() {
  const { pathname } = useLocation()
  const navigate = useNavigate()
  const active =
    TABS.slice(1).find((tab) => pathname.startsWith(tab.value))?.value ?? TABS[0].value

  return (
    <Stack>
      <div>
        <Title order={2}>Purchases</Title>
        <Text c="dimmed">Vendors, bills and the payments made against them.</Text>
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
