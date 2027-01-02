import { Stack, Tabs, Text, Title } from '@mantine/core'
import { Outlet, useLocation, useNavigate } from 'react-router'

const TABS = [
  { value: '/inventory', label: 'Stock on hand' },
  { value: '/inventory/adjustments', label: 'Adjustments' },
  { value: '/inventory/transfers', label: 'Transfers' },
  { value: '/inventory/warehouses', label: 'Warehouses and settings' },
]

export function InventoryLayout() {
  const { pathname } = useLocation()
  const navigate = useNavigate()
  const active =
    TABS.slice(1).find((tab) => pathname.startsWith(tab.value))?.value ?? TABS[0].value

  return (
    <Stack>
      <div>
        <Title order={2}>Inventory</Title>
        <Text c="dimmed">
          What is in stock, where it is and what it is worth. Bills add to it and invoices
          take from it.
        </Text>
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
