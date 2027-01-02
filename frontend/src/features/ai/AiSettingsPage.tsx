import {
  Alert,
  Badge,
  Button,
  Card,
  Group,
  Loader,
  NativeSelect,
  Pagination,
  PasswordInput,
  Stack,
  Switch,
  Table,
  Text,
  TextInput,
  Title,
} from '@mantine/core'
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'

import type { AiConnection, AiRun, AiStatus } from '../../api/ai-types.ts'
import { apiFetch } from '../../api/client.ts'
import { DeleteButton } from '../../components/DeleteButton.tsx'
import { FormError } from '../../components/FormError.tsx'
import { useAuth } from '../auth/auth-context.ts'
import { useLedgerKey } from '../ledger/ledger-api.ts'
import { useAiStatus } from './ai-api.ts'

const TASKS: Record<string, string> = {
  read_document: 'Read a document',
  suggest_accounts: 'Suggested accounts',
  suggest_bank_match: 'Suggested a bank match',
}
const PAGE_SIZE = 25

/** Connects an AI provider, allows AI for the company, and shows every call made. */
export function AiSettingsPage() {
  const { company } = useAuth()
  const queryClient = useQueryClient()
  const key = useLedgerKey()
  const status = useAiStatus()
  const connection = useQuery({
    queryKey: key('ai-connection'),
    queryFn: () => apiFetch<AiConnection>('/ai/connection'),
  })
  const refresh = async () => {
    await queryClient.invalidateQueries({ queryKey: key('ai-connection') })
    await queryClient.invalidateQueries({ queryKey: key('ai-status') })
  }
  const allow = useMutation({
    mutationFn: (enabled: boolean) =>
      apiFetch<AiStatus>('/ai/enabled', { method: 'PUT', body: { enabled } }),
    onSuccess: refresh,
  })

  return (
    <Stack>
      <div>
        <Title order={2}>AI</Title>
        <Text c="dimmed" maw={680}>
          AI can read a bill or receipt into a draft, suggest accounts, and suggest what a
          bank line is. It only proposes: a person checks and saves everything, and every
          call is listed below.
        </Text>
      </div>
      <FormError error={status.error ?? connection.error ?? allow.error} />
      {(status.isPending || connection.isPending) && <Loader aria-label="Loading" />}

      {status.data && connection.data && (
        <>
          <Card withBorder>
            <Stack gap="sm">
              <Switch
                label={`Allow AI features for ${company?.name ?? 'this company'}`}
                description="What the features read is sent to the AI provider below: bills and receipts you upload, line descriptions, bank lines, and your account and vendor names."
                checked={status.data.enabled}
                disabled={!status.data.configured || allow.isPending}
                onChange={(event) => allow.mutate(event.currentTarget.checked)}
              />
              {!status.data.configured && (
                <Text c="dimmed" size="sm">
                  Connect a provider first.
                </Text>
              )}
            </Stack>
          </Card>
          <ConnectionCard connection={connection.data} onChanged={refresh} />
          <Runs />
        </>
      )}
    </Stack>
  )
}

function ConnectionCard({
  connection,
  onChanged,
}: {
  connection: AiConnection
  onChanged: () => Promise<void>
}) {
  const own = connection.source === 'company'
  const [provider, setProvider] = useState(own ? (connection.provider ?? 'anthropic') : 'anthropic')
  const [model, setModel] = useState(own ? (connection.model ?? '') : '')
  const [apiKey, setApiKey] = useState('')
  const chosen = connection.providers.find((item) => item.name === provider)
  // A stored key is kept when only the model changes for the same provider.
  const keepsKey = own && connection.provider === provider

  const save = useMutation({
    mutationFn: () =>
      apiFetch<AiConnection>('/ai/connection', {
        method: 'PUT',
        body: { provider, model: model.trim(), api_key: apiKey.trim() || undefined },
      }),
    onSuccess: async () => {
      setApiKey('')
      test.reset()
      await onChanged()
    },
  })
  const remove = useMutation({
    mutationFn: () => apiFetch<AiConnection>('/ai/connection', { method: 'DELETE' }),
    onSuccess: async () => {
      setApiKey('')
      setModel('')
      test.reset()
      await onChanged()
    },
  })
  const test = useMutation({
    mutationFn: () =>
      apiFetch<{ ok: boolean; detail: string; model: string | null }>('/ai/connection/test', {
        method: 'POST',
      }),
  })
  const label = (name: string | null) =>
    connection.providers.find((item) => item.name === name)?.label ?? name ?? ''

  return (
    <Card withBorder>
      <Stack gap="sm">
        <Group gap="sm">
          <Title order={4}>Provider</Title>
          {connection.source === 'company' && (
            <Badge color="green" variant="light">
              {label(connection.provider)} · key ending {connection.api_key_hint}
            </Badge>
          )}
          {connection.source === 'server' && (
            <Badge color="blue" variant="light">
              Provided by this server: {label(connection.provider) || connection.provider}
            </Badge>
          )}
          {connection.source === 'none' && (
            <Badge color="gray" variant="light">
              Not connected
            </Badge>
          )}
        </Group>
        <Text c="dimmed" size="sm" maw={680}>
          Connect your own account with a provider. The key is stored encrypted and is never
          shown again; the provider bills your account for what is used.
        </Text>
        <FormError error={save.error ?? remove.error ?? test.error} />
        <form
          onSubmit={(event) => {
            event.preventDefault()
            save.mutate()
          }}
        >
          <Group align="flex-end">
            <NativeSelect
              label="Provider"
              value={provider}
              onChange={(event) => setProvider(event.currentTarget.value)}
              data={connection.providers.map((item) => ({ value: item.name, label: item.label }))}
            />
            <TextInput
              label="Model"
              description="The model's id, exactly as the provider writes it."
              placeholder={chosen?.default_model ?? 'Required'}
              w={220}
              value={model}
              onChange={(event) => setModel(event.currentTarget.value)}
            />
            <PasswordInput
              label="API key"
              description="Created in your account with the provider."
              placeholder={keepsKey ? `Kept: ending ${connection.api_key_hint}` : ''}
              autoComplete="off"
              w={280}
              value={apiKey}
              onChange={(event) => setApiKey(event.currentTarget.value)}
            />
            <Button
              type="submit"
              loading={save.isPending}
              disabled={(!keepsKey && apiKey.trim().length < 8) || (!chosen?.default_model && !model.trim())}
            >
              {own ? 'Save' : 'Connect'}
            </Button>
          </Group>
        </form>
        {chosen && !chosen.reads_files && (
          <Text size="sm" c="dimmed">
            {chosen.label} reads text only here: it can suggest accounts and bank matches, but
            cannot read bills and receipts.
          </Text>
        )}
        <Group>
          <Button
            variant="default"
            disabled={connection.source === 'none'}
            loading={test.isPending}
            onClick={() => test.mutate()}
          >
            Test the connection
          </Button>
          {own && (
            <DeleteButton label="Disconnect" pending={remove.isPending} onConfirm={() => remove.mutate()} />
          )}
        </Group>
        {test.data && (
          <Alert color={test.data.ok ? 'green' : 'red'} variant="light">
            {test.data.ok ? `It works. ${test.data.model ?? ''} answered.` : test.data.detail}
          </Alert>
        )}
      </Stack>
    </Card>
  )
}

function Runs() {
  const key = useLedgerKey()
  const [page, setPage] = useState(1)
  const runs = useQuery({
    queryKey: key('ai-runs', page),
    queryFn: () =>
      apiFetch<{ items: AiRun[]; total: number }>(
        `/ai/runs?limit=${PAGE_SIZE}&offset=${(page - 1) * PAGE_SIZE}`,
      ),
    placeholderData: keepPreviousData,
  })
  const pages = Math.ceil((runs.data?.total ?? 0) / PAGE_SIZE)

  return (
    <Card withBorder>
      <Stack gap="sm">
        <Title order={4}>What AI was asked</Title>
        <FormError error={runs.error} />
        {runs.data?.items.length === 0 && <Text c="dimmed">Nothing yet.</Text>}
        {runs.data && runs.data.items.length > 0 && (
          <Table.ScrollContainer minWidth={720}>
            <Table verticalSpacing="xs">
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>When</Table.Th>
                  <Table.Th>Who</Table.Th>
                  <Table.Th>What</Table.Th>
                  <Table.Th>About</Table.Th>
                  <Table.Th>Model</Table.Th>
                  <Table.Th ta="right">Tokens</Table.Th>
                  <Table.Th />
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {runs.data.items.map((run) => (
                  <Table.Tr key={run.id}>
                    <Table.Td>
                      {new Date(run.created_at).toLocaleString(undefined, {
                        dateStyle: 'medium',
                        timeStyle: 'short',
                      })}
                    </Table.Td>
                    <Table.Td>{run.user_email}</Table.Td>
                    <Table.Td>{TASKS[run.task] ?? run.task}</Table.Td>
                    <Table.Td>{run.subject}</Table.Td>
                    <Table.Td>{run.model}</Table.Td>
                    <Table.Td ta="right">{run.input_tokens + run.output_tokens || ''}</Table.Td>
                    <Table.Td>
                      {run.status !== 'ok' && (
                        <Badge color="red" variant="light" title={run.error ?? undefined}>
                          {run.status}
                        </Badge>
                      )}
                    </Table.Td>
                  </Table.Tr>
                ))}
              </Table.Tbody>
            </Table>
          </Table.ScrollContainer>
        )}
        {pages > 1 && <Pagination total={pages} value={page} onChange={setPage} />}
      </Stack>
    </Card>
  )
}
