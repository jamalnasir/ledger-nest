import {
  Alert,
  Button,
  Checkbox,
  CopyButton,
  Group,
  Loader,
  NativeSelect,
  PasswordInput,
  SimpleGrid,
  Stack,
  Table,
  Text,
  TextInput,
  Title,
} from '@mantine/core'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'

import { apiFetch } from '../../api/client.ts'
import type { GatewaySettings, PortalLink } from '../../api/workflow-types.ts'
import { DeleteButton } from '../../components/DeleteButton.tsx'
import { FormError } from '../../components/FormError.tsx'
import { formatDate } from '../../utils/dates.ts'
import { postableAccounts, useAccounts, useLedgerKey } from '../ledger/ledger-api.ts'
import { useVendors } from '../purchases/purchases-api.ts'
import { useCustomers } from '../sales/sales-api.ts'

/** Portal links for customers and vendors, and the provider customers pay through. */
export function PortalSettingsPage() {
  const queryClient = useQueryClient()
  const key = useLedgerKey()
  const customers = useCustomers()
  const vendors = useVendors()
  const links = useQuery({
    queryKey: key('portal-links'),
    queryFn: () => apiFetch<PortalLink[]>('/portal-links'),
  })
  const [kind, setKind] = useState<'customer' | 'vendor'>('customer')
  const [partyId, setPartyId] = useState('')
  const [made, setMade] = useState<PortalLink | null>(null)
  const refresh = () => queryClient.invalidateQueries({ queryKey: key('portal-links') })
  const create = useMutation({
    mutationFn: () =>
      apiFetch<PortalLink>('/portal-links', {
        method: 'POST',
        body: { party_kind: kind, party_id: Number(partyId) },
      }),
    onSuccess: async (link) => {
      setMade(link)
      await refresh()
    },
  })
  const revoke = useMutation({
    mutationFn: (id: number) => apiFetch(`/portal-links/${id}`, { method: 'DELETE' }),
    onSuccess: refresh,
  })
  const parties = (kind === 'customer' ? customers.data : vendors.data) ?? []

  return (
    <Stack gap="xl">
      <Stack>
        <div>
          <Title order={2}>Portals and online payment</Title>
          <Text c="dimmed" maw={660}>
            A portal is a page a customer or vendor opens with a secret link, with no account.
            A customer sees their invoices and can pay them; a vendor sees their bills and
            what has been paid.
          </Text>
        </div>
        <FormError error={links.error ?? create.error ?? revoke.error} />
        <Group align="flex-end">
          <NativeSelect
            label="Portal for a"
            data={[
              { value: 'customer', label: 'Customer' },
              { value: 'vendor', label: 'Vendor' },
            ]}
            value={kind}
            onChange={(event) => {
              setKind(event.currentTarget.value as typeof kind)
              setPartyId('')
            }}
          />
          <NativeSelect
            label={kind === 'customer' ? 'Customer' : 'Vendor'}
            miw={240}
            data={[
              { value: '', label: 'Choose' },
              ...parties.map((party) => ({ value: String(party.id), label: party.name })),
            ]}
            value={partyId}
            onChange={(event) => setPartyId(event.currentTarget.value)}
          />
          <Button disabled={!partyId} loading={create.isPending} onClick={() => create.mutate()}>
            Make a link
          </Button>
        </Group>
        {made?.url && (
          <Alert color="teal" variant="light" title={`Link for ${made.party_name}`}>
            <Text size="sm" mb="xs">
              Send this address to them. It is shown only now: copy it before you leave the page.
            </Text>
            <Group>
              <TextInput aria-label="Portal address" readOnly value={made.url} style={{ flex: 1 }} />
              <CopyButton value={made.url}>
                {({ copied, copy }) => (
                  <Button variant="default" onClick={copy}>
                    {copied ? 'Copied' : 'Copy'}
                  </Button>
                )}
              </CopyButton>
            </Group>
          </Alert>
        )}
        {links.isPending && <Loader aria-label="Loading links" />}
        {links.data?.length === 0 && <Text c="dimmed">No links have been made.</Text>}
        {links.data && links.data.length > 0 && (
          <Table verticalSpacing="sm" maw={820} aria-label="Portal links">
            <Table.Thead>
              <Table.Tr>
                <Table.Th>For</Table.Th>
                <Table.Th>Made</Table.Th>
                <Table.Th>Last opened</Table.Th>
                <Table.Th w={260} />
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {links.data.map((link) => (
                <Table.Tr key={link.id}>
                  <Table.Td>
                    {link.party_name} ({link.party_kind})
                  </Table.Td>
                  <Table.Td>{formatDate(link.created_at.slice(0, 10))}</Table.Td>
                  <Table.Td>
                    {link.last_used_at ? formatDate(link.last_used_at.slice(0, 10)) : 'Never'}
                  </Table.Td>
                  <Table.Td ta="right">
                    <DeleteButton
                      label="Revoke"
                      pending={revoke.isPending}
                      onConfirm={() => revoke.mutate(link.id)}
                    />
                  </Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        )}
      </Stack>
      <GatewayForm />
    </Stack>
  )
}

function GatewayForm() {
  const queryClient = useQueryClient()
  const key = useLedgerKey()
  const accounts = postableAccounts(useAccounts().data ?? []).filter((a) => a.type === 'asset')
  const settings = useQuery({
    queryKey: key('gateway'),
    queryFn: () => apiFetch<GatewaySettings>('/gateway/settings'),
  })
  const [typed, setTyped] = useState<Partial<Record<'provider' | 'account' | 'key' | 'hook', string>>>({})
  const [enabled, setEnabled] = useState<boolean | null>(null)
  const data = settings.data
  const provider = typed.provider ?? data?.provider ?? Object.keys(data?.providers ?? {})[0] ?? ''
  const account = typed.account ?? String(data?.deposit_account_id ?? '')
  const isOn = enabled ?? data?.is_enabled ?? false
  const save = useMutation({
    mutationFn: () =>
      apiFetch<GatewaySettings>('/gateway/settings', {
        method: 'PUT',
        body: {
          provider,
          is_enabled: isOn,
          deposit_account_id: account ? Number(account) : null,
          secret_key: typed.key?.trim() || null,
          webhook_secret: typed.hook?.trim() || null,
        },
      }),
    onSuccess: async () => {
      setTyped({})
      setEnabled(null)
      await queryClient.invalidateQueries({ queryKey: key('gateway') })
    },
  })
  if (settings.isPending) return <Loader aria-label="Loading payment settings" />
  if (!data) return <FormError error={settings.error} />
  const set = (field: keyof typeof typed) => (event: { currentTarget: { value: string } }) =>
    setTyped({ ...typed, [field]: event.currentTarget.value })

  return (
    <Stack maw={820}>
      <div>
        <Title order={3}>Online payment</Title>
        <Text c="dimmed">
          Connect a payment provider and customers can pay an invoice from their portal. The
          payment is recorded against the invoice when the provider confirms it.
        </Text>
      </div>
      <FormError error={save.error} />
      <SimpleGrid cols={{ base: 1, sm: 2 }}>
        <NativeSelect
          label="Provider"
          data={Object.entries(data.providers).map(([value, label]) => ({ value, label }))}
          value={provider}
          onChange={set('provider')}
        />
        <NativeSelect
          label="Money paid online goes into"
          description="Often a clearing account, until the provider pays it out to the bank."
          data={[
            { value: '', label: 'Choose an account' },
            ...accounts.map((a) => ({ value: String(a.id), label: `${a.code} ${a.name}` })),
          ]}
          value={account}
          onChange={set('account')}
        />
        <PasswordInput
          label="Secret key"
          description={
            data.has_secret_key ? 'A key is saved. Type a new one to replace it.' : 'From the provider.'
          }
          value={typed.key ?? ''}
          onChange={set('key')}
        />
        <PasswordInput
          label="Notification secret"
          description={
            data.has_webhook_secret
              ? 'A secret is saved. Type a new one to replace it.'
              : 'The provider signs its notifications with it.'
          }
          value={typed.hook ?? ''}
          onChange={set('hook')}
        />
      </SimpleGrid>
      <TextInput
        label="Address for the provider's notifications"
        description="Enter this as the webhook address at the provider."
        readOnly
        value={data.webhook_url}
      />
      <Checkbox
        label="Customers can pay online"
        checked={isOn}
        onChange={(event) => setEnabled(event.currentTarget.checked)}
      />
      <Group>
        <Button disabled={!provider} loading={save.isPending} onClick={() => save.mutate()}>
          Save payment settings
        </Button>
        {save.isSuccess && (
          <Text size="sm" c="dimmed" role="status">
            Saved.
          </Text>
        )}
      </Group>
    </Stack>
  )
}
