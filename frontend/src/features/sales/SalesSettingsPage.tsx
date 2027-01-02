import { Card, Loader, NativeSelect, Stack, Text, Title } from '@mantine/core'
import { useMutation, useQuery } from '@tanstack/react-query'

import { apiFetch } from '../../api/client.ts'
import type { SalesSettings } from '../../api/sales-types.ts'
import { can } from '../../api/types.ts'
import { FormError } from '../../components/FormError.tsx'
import { useOrganisation } from '../auth/auth-context.ts'
import { postableAccounts, useAccounts } from '../ledger/ledger-api.ts'
import { TaxRates } from '../tax/TaxRates.tsx'
import { useRefreshSales, useSalesKey, useTaxRates } from './sales-api.ts'

export function SalesSettingsPage() {
  const organisation = useOrganisation()
  const canEdit = can(organisation, 'sales', 'post')
  const key = useSalesKey()
  const refresh = useRefreshSales()
  const accounts = useAccounts()
  const taxRates = useTaxRates()
  const settings = useQuery({
    queryKey: key('settings'),
    queryFn: () => apiFetch<SalesSettings>('/sales/settings'),
  })

  const setReceivable = useMutation({
    mutationFn: (accountId: string) =>
      apiFetch<SalesSettings>('/sales/settings', {
        method: 'PUT',
        body: { receivable_account_id: Number(accountId) },
      }),
    onSuccess: refresh,
  })

  const error = accounts.error ?? taxRates.error ?? settings.error
  if (error) return <FormError error={error} />
  if (!accounts.data || !taxRates.data || !settings.data) return <Loader aria-label="Loading" />

  const postable = postableAccounts(accounts.data)
  const receivableId = settings.data.receivable_account_id

  return (
    <Stack>
      <Card withBorder>
        <Stack gap="xs">
          <Title order={4}>Accounts receivable</Title>
          <Text c="dimmed">
            The asset account that holds what customers owe. Posting an invoice adds to it and a
            payment takes from it. Invoices already posted keep the account they were posted to.
          </Text>
          <FormError error={setReceivable.error} />
          <NativeSelect
            aria-label="Accounts receivable account"
            maw={360}
            disabled={!canEdit || setReceivable.isPending}
            value={receivableId === null ? '' : String(receivableId)}
            onChange={(event) => {
              if (event.currentTarget.value) setReceivable.mutate(event.currentTarget.value)
            }}
            data={[
              ...(receivableId === null ? [{ value: '', label: 'Choose an account' }] : []),
              ...postable
                .filter((a) => a.type === 'asset' || a.id === receivableId)
                .map((a) => ({ value: String(a.id), label: `${a.code} ${a.name}` })),
            ]}
          />
        </Stack>
      </Card>

      <TaxRates rates={taxRates.data} accounts={postable} canEdit={canEdit} onChanged={refresh} />
    </Stack>
  )
}
