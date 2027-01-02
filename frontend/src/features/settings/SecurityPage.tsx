import {
  Alert,
  Badge,
  Button,
  Code,
  Group,
  Loader,
  PasswordInput,
  SimpleGrid,
  Stack,
  Table,
  Text,
  TextInput,
  Title,
} from '@mantine/core'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { QRCodeSVG } from 'qrcode.react'
import { useState } from 'react'

import { apiFetch } from '../../api/client.ts'
import type { LoginEvent, SessionInfo, TwoFactorSetup, TwoFactorStatus } from '../../api/types.ts'
import { FormError } from '../../components/FormError.tsx'
import { useAuth } from '../auth/auth-context.ts'

const EVENTS: Record<string, string> = {
  'auth.login': 'Signed in',
  'auth.login_failed': 'Wrong password',
  'auth.two_factor_failed': 'Wrong sign-in code',
  'auth.logout': 'Signed out',
  'auth.registered': 'Account created',
  'auth.password_reset_requested': 'Password reset asked for',
  'auth.password_reset': 'Password changed',
  'auth.email_verified': 'Email confirmed',
  'auth.two_factor_enabled': 'Two-factor sign-in turned on',
  'auth.two_factor_disabled': 'Two-factor sign-in turned off',
  'auth.session_ended': 'A session signed out',
  'auth.other_sessions_ended': 'Other sessions signed out',
  'auth.refresh_token_reuse': 'Session ended: a used token came back',
}
const WARNINGS = new Set(['auth.login_failed', 'auth.two_factor_failed', 'auth.refresh_token_reuse'])

/** "Chrome on Windows" from a user-agent string, as far as it can be told. */
function browserName(userAgent: string | null): string {
  if (!userAgent) return 'Unknown browser'
  const browser =
    /Edg\//.test(userAgent) ? 'Edge'
    : /Firefox\//.test(userAgent) ? 'Firefox'
    : /Chrome\//.test(userAgent) ? 'Chrome'
    : /Safari\//.test(userAgent) ? 'Safari'
    : null
  const system =
    /Windows/.test(userAgent) ? 'Windows'
    : /Android/.test(userAgent) ? 'Android'
    : /iPhone|iPad/.test(userAgent) ? 'iOS'
    : /Mac OS X/.test(userAgent) ? 'macOS'
    : /Linux/.test(userAgent) ? 'Linux'
    : null
  if (!browser) return userAgent.slice(0, 40)
  return system ? `${browser} on ${system}` : browser
}

const when = (value: string) =>
  new Date(value).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })

/** The signed-in person's own account: two-factor sign-in, sessions and sign-in history. */
export function SecurityPage() {
  return (
    <Stack gap="xl">
      <div>
        <Title order={2}>Security</Title>
        <Text c="dimmed">How your own account is protected, and where it is signed in.</Text>
      </div>
      <TwoFactor />
      <Sessions />
      <History />
    </Stack>
  )
}

function TwoFactor() {
  const { reloadOrganisations } = useAuth()
  const queryClient = useQueryClient()
  const queryKey = ['two-factor']
  const status = useQuery({
    queryKey,
    queryFn: () => apiFetch<TwoFactorStatus>('/auth/two-factor'),
  })
  const [password, setPassword] = useState('')
  const [code, setCode] = useState('')
  const [setup, setSetup] = useState<TwoFactorSetup | null>(null)
  const [recoveryCodes, setRecoveryCodes] = useState<string[] | null>(null)
  const refresh = async () => {
    setPassword('')
    setCode('')
    await queryClient.invalidateQueries({ queryKey })
    await queryClient.invalidateQueries({ queryKey: ['login-history'] })
    await reloadOrganisations()
  }

  const start = useMutation({
    mutationFn: () =>
      apiFetch<TwoFactorSetup>('/auth/two-factor/setup', { method: 'POST', body: { password } }),
    onSuccess: (data) => {
      setSetup(data)
      setPassword('')
    },
  })
  const enable = useMutation({
    mutationFn: () =>
      apiFetch<{ recovery_codes: string[] }>('/auth/two-factor/enable', {
        method: 'POST',
        body: { code },
      }),
    onSuccess: async (data) => {
      setSetup(null)
      setRecoveryCodes(data.recovery_codes)
      await refresh()
    },
  })
  const disable = useMutation({
    mutationFn: () => apiFetch('/auth/two-factor/disable', { method: 'POST', body: { password } }),
    onSuccess: async () => {
      setRecoveryCodes(null)
      await refresh()
    },
  })

  return (
    <Stack gap="sm" maw={640}>
      <Group gap="xs">
        <Title order={3}>Two-factor sign-in</Title>
        {status.data && (
          <Badge color={status.data.enabled ? 'green' : 'gray'} variant="light">
            {status.data.enabled ? 'On' : 'Off'}
          </Badge>
        )}
      </Group>
      <Text c="dimmed">
        With this on, signing in takes your password and a six-digit code from an
        authenticator app on your phone.
      </Text>
      <FormError error={status.error ?? start.error ?? enable.error ?? disable.error} />

      {recoveryCodes && (
        <Alert color="yellow" title="Keep these recovery codes somewhere safe">
          <Text size="sm">
            Each one signs you in once if you lose your phone. They are not shown again.
          </Text>
          <SimpleGrid cols={2} mt="xs" maw={320}>
            {recoveryCodes.map((item) => (
              <Code key={item}>{item}</Code>
            ))}
          </SimpleGrid>
          <Button mt="sm" variant="default" size="xs" onClick={() => setRecoveryCodes(null)}>
            I have saved them
          </Button>
        </Alert>
      )}

      {status.data && !status.data.enabled && !setup && (
        <form
          onSubmit={(event) => {
            event.preventDefault()
            start.mutate()
          }}
        >
          <Group align="flex-end">
            <PasswordInput
              label="Your password"
              autoComplete="current-password"
              w={260}
              value={password}
              onChange={(event) => setPassword(event.currentTarget.value)}
            />
            <Button type="submit" disabled={!password} loading={start.isPending}>
              Set up two-factor sign-in
            </Button>
          </Group>
        </form>
      )}

      {setup && (
        <form
          onSubmit={(event) => {
            event.preventDefault()
            enable.mutate()
          }}
        >
          <Stack gap="sm">
            <Text>
              Scan this with your authenticator app, or type the key in by hand. Then enter
              the code the app shows.
            </Text>
            <Group align="flex-start">
              <div style={{ background: 'white', padding: 8, borderRadius: 8, lineHeight: 0 }}>
                <QRCodeSVG value={setup.otpauth_uri} size={148} title="Two-factor setup code" />
              </div>
              <Stack gap="xs">
                <div>
                  <Text size="sm" c="dimmed">
                    Key
                  </Text>
                  <Code>{setup.secret.replace(/(.{4})/g, '$1 ').trim()}</Code>
                </div>
                <TextInput
                  label="Code from the app"
                  inputMode="numeric"
                  autoComplete="one-time-code"
                  w={180}
                  value={code}
                  onChange={(event) => setCode(event.currentTarget.value)}
                />
                <Group gap="xs">
                  <Button type="submit" disabled={code.trim().length < 6} loading={enable.isPending}>
                    Turn on
                  </Button>
                  <Button variant="default" onClick={() => setSetup(null)}>
                    Cancel
                  </Button>
                </Group>
              </Stack>
            </Group>
          </Stack>
        </form>
      )}

      {status.data?.enabled && (
        <form
          onSubmit={(event) => {
            event.preventDefault()
            disable.mutate()
          }}
        >
          <Stack gap="xs">
            <Text size="sm">
              {status.data.recovery_codes_left} of 10 recovery codes are unused. To get new
              ones, turn two-factor sign-in off and on again.
            </Text>
            <Group align="flex-end">
              <PasswordInput
                label="Your password"
                autoComplete="current-password"
                w={260}
                value={password}
                onChange={(event) => setPassword(event.currentTarget.value)}
              />
              <Button
                type="submit"
                color="red"
                variant="light"
                disabled={!password}
                loading={disable.isPending}
              >
                Turn off
              </Button>
            </Group>
          </Stack>
        </form>
      )}
    </Stack>
  )
}

function Sessions() {
  const queryClient = useQueryClient()
  const queryKey = ['sessions']
  const sessions = useQuery({
    queryKey,
    queryFn: () => apiFetch<SessionInfo[]>('/auth/sessions'),
  })
  const refresh = () => queryClient.invalidateQueries({ queryKey })
  const end = useMutation({
    mutationFn: (id: string) => apiFetch(`/auth/sessions/${id}`, { method: 'DELETE' }),
    onSettled: refresh,
  })
  const endOthers = useMutation({
    mutationFn: () => apiFetch('/auth/sessions/end-others', { method: 'POST' }),
    onSettled: refresh,
  })

  return (
    <Stack gap="sm">
      <Group justify="space-between">
        <div>
          <Title order={3}>Where you are signed in</Title>
          <Text c="dimmed">A browser you sign out here loses access within fifteen minutes.</Text>
        </div>
        {(sessions.data?.length ?? 0) > 1 && (
          <Button variant="default" loading={endOthers.isPending} onClick={() => endOthers.mutate()}>
            Sign out everywhere else
          </Button>
        )}
      </Group>
      <FormError error={sessions.error ?? end.error ?? endOthers.error} />
      {sessions.isPending && <Loader aria-label="Loading sessions" />}
      {sessions.data && (
        <Table.ScrollContainer minWidth={560}>
          <Table verticalSpacing="xs">
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Browser</Table.Th>
                <Table.Th>Address</Table.Th>
                <Table.Th>Signed in</Table.Th>
                <Table.Th>Last active</Table.Th>
                <Table.Th />
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {sessions.data.map((row) => (
                <Table.Tr key={row.id}>
                  <Table.Td>
                    <Group gap="xs">
                      {browserName(row.user_agent)}
                      {row.current && <Badge variant="light">This one</Badge>}
                    </Group>
                  </Table.Td>
                  <Table.Td>{row.ip_address ?? ''}</Table.Td>
                  <Table.Td>{when(row.started_at)}</Table.Td>
                  <Table.Td>{when(row.last_used_at)}</Table.Td>
                  <Table.Td ta="right">
                    {!row.current && (
                      <Button
                        variant="subtle"
                        color="red"
                        size="compact-sm"
                        loading={end.isPending && end.variables === row.id}
                        onClick={() => end.mutate(row.id)}
                      >
                        Sign out
                      </Button>
                    )}
                  </Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </Table.ScrollContainer>
      )}
    </Stack>
  )
}

function History() {
  const history = useQuery({
    queryKey: ['login-history'],
    queryFn: () => apiFetch<LoginEvent[]>('/auth/login-history'),
  })
  return (
    <Stack gap="sm">
      <div>
        <Title order={3}>Sign-in history</Title>
        <Text c="dimmed">The last fifty sign-ins, failed tries and security changes.</Text>
      </div>
      <FormError error={history.error} />
      {history.isPending && <Loader aria-label="Loading history" />}
      {history.data && (
        <Table.ScrollContainer minWidth={560}>
          <Table verticalSpacing="xs">
            <Table.Thead>
              <Table.Tr>
                <Table.Th>When</Table.Th>
                <Table.Th>What</Table.Th>
                <Table.Th>Browser</Table.Th>
                <Table.Th>Address</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {history.data.map((row, index) => (
                <Table.Tr key={index}>
                  <Table.Td>{when(row.at)}</Table.Td>
                  <Table.Td c={WARNINGS.has(row.action) ? 'red' : undefined}>
                    {EVENTS[row.action] ?? row.action}
                  </Table.Td>
                  <Table.Td>{browserName(row.user_agent)}</Table.Td>
                  <Table.Td>{row.ip_address ?? ''}</Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </Table.ScrollContainer>
      )}
    </Stack>
  )
}
