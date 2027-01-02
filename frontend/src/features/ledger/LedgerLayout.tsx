import { Stack, Tabs, Text, Title } from '@mantine/core'
import { Outlet, useLocation, useNavigate } from 'react-router'

const TABS = [
  { value: '/ledger', label: 'Journal entries' },
  { value: '/ledger/accounts', label: 'Chart of accounts' },
  { value: '/ledger/periods', label: 'Periods' },
  { value: '/ledger/dimensions', label: 'Branches and departments' },
  { value: '/ledger/opening-balances', label: 'Opening balances' },
  { value: '/ledger/assets', label: 'Fixed assets' },
  { value: '/ledger/revaluation', label: 'Currency revaluation' },
  { value: '/ledger/budgets', label: 'Budgets' },
  { value: '/ledger/loans', label: 'Loans' },
]

export function LedgerLayout() {
  const { pathname } = useLocation()
  const navigate = useNavigate()
  const active =
    TABS.slice(1).find((tab) => pathname.startsWith(tab.value))?.value ?? TABS[0].value

  return (
    <Stack>
      <div>
        <Title order={2}>General ledger</Title>
        <Text c="dimmed">Journal entries, the chart of accounts, periods, branches and departments.</Text>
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
