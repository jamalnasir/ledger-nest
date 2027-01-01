import { Anchor, Card, Loader, NativeSelect, Stack, Text, Title } from '@mantine/core'
import { useMutation, useQuery } from '@tanstack/react-query'
import { Link } from 'react-router'

import { apiFetch } from '../../api/client.ts'
import type { PurchaseSettings } from '../../api/purchases-types.ts'
import { roleAtLeast } from '../../api/types.ts'
import { FormError } from '../../components/FormError.tsx'
import { useOrganisation } from '../auth/auth-context.ts'
import { postableAccounts, useAccounts } from '../ledger/ledger-api.ts'
import { usePurchasesKey, useRefreshPurchases } from './purchases-api.ts'

export function PurchasesSettingsPage() {
  const organisation = useOrganisation()
  const canEdit = roleAtLeast(organisation.role, 'accountant')
  const key = usePurchasesKey()
  const refresh = useRefreshPurchases()
  const accounts = useAccounts()
  const settings = useQuery({
    queryKey: key('settings'),
    queryFn: () => apiFetch<PurchaseSettings>('/purchases/settings'),
  })

  const setPayable = useMutation({
    mutationFn: (accountId: string) =>
      apiFetch<PurchaseSettings>('/purchases/settings', {
        method: 'PUT',
        body: { payable_account_id: Number(accountId) },
      }),
    onSuccess: refresh,
  })

  const error = accounts.error ?? settings.error
  if (error) return <FormError error={error} />
  if (!accounts.data || !settings.data) return <Loader aria-label="Loading" />
  const payableId = settings.data.payable_account_id

  return (
    <Stack>
      <Card withBorder>
        <Stack gap="xs">
          <Title order={4}>Accounts payable</Title>
          <Text c="dimmed">
            The liability account that holds what you owe vendors. Posting a bill adds to it and
            a payment takes from it. Bills already posted keep the account they were posted to.
          </Text>
          <FormError error={setPayable.error} />
          <NativeSelect
            aria-label="Accounts payable account"
            maw={360}
            disabled={!canEdit || setPayable.isPending}
            value={payableId === null ? '' : String(payableId)}
            onChange={(event) => {
              if (event.currentTarget.value) setPayable.mutate(event.currentTarget.value)
            }}
            data={[
              ...(payableId === null ? [{ value: '', label: 'Choose an account' }] : []),
              ...postableAccounts(accounts.data)
                .filter((a) => a.type === 'liability' || a.id === payableId)
                .map((a) => ({ value: String(a.id), label: `${a.code} ${a.name}` })),
            ]}
          />
        </Stack>
      </Card>

      <Card withBorder>
        <Stack gap="xs">
          <Title order={4}>Tax on bills</Title>
          <Text c="dimmed">
            Bills use the same tax rates as invoices. Tax on a bill is tax you can claim back, so
            it reduces the balance of the tax rate’s account. If a tax cannot be claimed back,
            leave the tax off the line and include it in the price. Tax rates are managed under{' '}
            <Anchor component={Link} to="/sales/settings">
              Sales
            </Anchor>
            .
          </Text>
        </Stack>
      </Card>
    </Stack>
  )
}
