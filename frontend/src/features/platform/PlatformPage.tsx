import {
  Badge,
  Button,
  Card,
  Checkbox,
  Group,
  Loader,
  Modal,
  NativeSelect,
  NumberInput,
  Pagination,
  SimpleGrid,
  Stack,
  Table,
  Text,
  TextInput,
  Title,
} from '@mantine/core'
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'

import { apiFetch } from '../../api/client.ts'
import type {
  Plan,
  PlatformOrganisation,
  PlatformSummary,
  SubscriptionStatus,
} from '../../api/platform-types.ts'
import { ComingSoon } from '../../components/ComingSoon.tsx'
import { FormError } from '../../components/FormError.tsx'
import { useAuth } from '../auth/auth-context.ts'

const PAGE_SIZE = 25
const STATUSES: { value: SubscriptionStatus; label: string }[] = [
  { value: 'active', label: 'Active' },
  { value: 'trialing', label: 'Trial' },
  { value: 'past_due', label: 'Payment overdue' },
  { value: 'cancelled', label: 'Cancelled' },
]
const limitText = (used: number, limit: number | null) => (limit === null ? String(used) : `${used} / ${limit}`)

/** For the people who run the service: every organisation's plan and usage, and the plans. */
export function PlatformPage() {
  const { user } = useAuth()
  const queryClient = useQueryClient()
  const [search, setSearch] = useState('')
  const [page, setPage] = useState(1)
  const [editing, setEditing] = useState<PlatformOrganisation | null>(null)
  const [plan, setPlan] = useState<Plan | 'new' | null>(null)
  const enabled = user?.is_platform_admin === true

  const summary = useQuery({
    queryKey: ['platform', 'summary'],
    queryFn: () => apiFetch<PlatformSummary>('/platform/summary'),
    enabled,
  })
  const plans = useQuery({
    queryKey: ['platform', 'plans'],
    queryFn: () => apiFetch<Plan[]>('/platform/plans'),
    enabled,
  })
  const organisations = useQuery({
    queryKey: ['platform', 'organisations', search, page],
    queryFn: () =>
      apiFetch<{ items: PlatformOrganisation[]; total: number }>(
        `/platform/organisations?limit=${PAGE_SIZE}&offset=${(page - 1) * PAGE_SIZE}&query=${encodeURIComponent(search)}`,
      ),
    placeholderData: keepPreviousData,
    enabled,
  })
  const done = async () => {
    setEditing(null)
    setPlan(null)
    await queryClient.invalidateQueries({ queryKey: ['platform'] })
  }

  if (!enabled) {
    return <ComingSoon title="Not available" summary="This page does not exist." note="" />
  }
  const pages = Math.ceil((organisations.data?.total ?? 0) / PAGE_SIZE)
  const features = summary.data?.features ?? {}

  return (
    <Stack>
      <div>
        <Title order={2}>Platform</Title>
        <Text c="dimmed" maw={680}>
          Every organisation on this service, with its plan and how much it uses. You see
          usage, never an organisation’s books.
        </Text>
      </div>
      <FormError error={summary.error ?? plans.error ?? organisations.error} />
      {summary.data && (
        <SimpleGrid cols={{ base: 2, md: 5 }}>
          {(
            [
              ['Organisations', summary.data.organisations],
              ['Active', summary.data.active],
              ['On trial', summary.data.trialing],
              ['Suspended', summary.data.suspended],
              ['People', summary.data.users],
            ] as const
          ).map(([label, value]) => (
            <Card key={label} withBorder padding="sm">
              <Text size="sm" c="dimmed">
                {label}
              </Text>
              <Text fw={700} size="xl">
                {value}
              </Text>
            </Card>
          ))}
        </SimpleGrid>
      )}

      <Card withBorder>
        <Stack gap="sm">
          <Group justify="space-between">
            <Title order={4}>Organisations</Title>
            <TextInput
              aria-label="Search organisations"
              placeholder="Name or owner’s email"
              w={260}
              value={search}
              onChange={(event) => {
                setSearch(event.currentTarget.value)
                setPage(1)
              }}
            />
          </Group>
          {organisations.isPending && <Loader aria-label="Loading organisations" />}
          {organisations.data?.items.length === 0 && <Text c="dimmed">None found.</Text>}
          {organisations.data && organisations.data.items.length > 0 && (
            <Table.ScrollContainer minWidth={860}>
              <Table verticalSpacing="xs">
                <Table.Thead>
                  <Table.Tr>
                    <Table.Th>Organisation</Table.Th>
                    <Table.Th>Owner</Table.Th>
                    <Table.Th>Plan</Table.Th>
                    <Table.Th ta="right">Companies</Table.Th>
                    <Table.Th ta="right">Members</Table.Th>
                    <Table.Th ta="right">Documents this month</Table.Th>
                    <Table.Th>Since</Table.Th>
                    <Table.Th />
                  </Table.Tr>
                </Table.Thead>
                <Table.Tbody>
                  {organisations.data.items.map((row) => {
                    const own = plans.data?.find((item) => item.code === row.plan_code)
                    return (
                      <Table.Tr key={row.id}>
                        <Table.Td>
                          <Group gap="xs">
                            {row.name}
                            {!row.is_active && (
                              <Badge color="red" variant="light">
                                suspended
                              </Badge>
                            )}
                            {row.is_active && row.read_only && (
                              <Badge color="yellow" variant="light">
                                read-only
                              </Badge>
                            )}
                          </Group>
                        </Table.Td>
                        <Table.Td>{row.owner_emails.join(', ')}</Table.Td>
                        <Table.Td>
                          {row.plan_name}
                          {row.status !== 'active' &&
                            ` · ${STATUSES.find((s) => s.value === row.status)?.label}`}
                        </Table.Td>
                        <Table.Td ta="right">
                          {limitText(row.usage.companies, own?.max_companies ?? null)}
                        </Table.Td>
                        <Table.Td ta="right">
                          {limitText(row.usage.members, own?.max_members ?? null)}
                        </Table.Td>
                        <Table.Td ta="right">
                          {limitText(
                            row.usage.documents_this_month,
                            own?.max_documents_per_month ?? null,
                          )}
                        </Table.Td>
                        <Table.Td>{new Date(row.created_at).toLocaleDateString()}</Table.Td>
                        <Table.Td ta="right">
                          <Button
                            variant="subtle"
                            size="compact-sm"
                            aria-label={`Manage ${row.name}`}
                            onClick={() => setEditing(row)}
                          >
                            Manage
                          </Button>
                        </Table.Td>
                      </Table.Tr>
                    )
                  })}
                </Table.Tbody>
              </Table>
            </Table.ScrollContainer>
          )}
          {pages > 1 && <Pagination total={pages} value={page} onChange={setPage} />}
        </Stack>
      </Card>

      <Card withBorder>
        <Stack gap="sm">
          <Group justify="space-between">
            <Title order={4}>Plans</Title>
            <Button onClick={() => setPlan('new')}>New plan</Button>
          </Group>
          <Text c="dimmed" size="sm">
            A plan sets limits and switches features on. Nothing is charged from here: the
            price is a note for people, and you set who is on which plan.
          </Text>
          {plans.data && (
            <Table.ScrollContainer minWidth={760}>
              <Table verticalSpacing="xs">
                <Table.Thead>
                  <Table.Tr>
                    <Table.Th>Plan</Table.Th>
                    <Table.Th>Price</Table.Th>
                    <Table.Th ta="right">Companies</Table.Th>
                    <Table.Th ta="right">Members</Table.Th>
                    <Table.Th ta="right">Documents a month</Table.Th>
                    <Table.Th>Features</Table.Th>
                    <Table.Th ta="right">Organisations</Table.Th>
                    <Table.Th />
                  </Table.Tr>
                </Table.Thead>
                <Table.Tbody>
                  {plans.data.map((item) => (
                    <Table.Tr key={item.id}>
                      <Table.Td>
                        <Group gap="xs">
                          {item.name}
                          {item.is_default && <Badge variant="light">for new organisations</Badge>}
                          {!item.is_active && (
                            <Badge color="gray" variant="light">
                              inactive
                            </Badge>
                          )}
                        </Group>
                      </Table.Td>
                      <Table.Td>{item.price_note}</Table.Td>
                      <Table.Td ta="right">{item.max_companies ?? 'No limit'}</Table.Td>
                      <Table.Td ta="right">{item.max_members ?? 'No limit'}</Table.Td>
                      <Table.Td ta="right">{item.max_documents_per_month ?? 'No limit'}</Table.Td>
                      <Table.Td>
                        {item.features.map((name) => features[name] ?? name).join(', ') || 'None'}
                      </Table.Td>
                      <Table.Td ta="right">{item.organisations}</Table.Td>
                      <Table.Td ta="right">
                        <Button
                          variant="subtle"
                          size="compact-sm"
                          aria-label={`Edit ${item.name}`}
                          onClick={() => setPlan(item)}
                        >
                          Edit
                        </Button>
                      </Table.Td>
                    </Table.Tr>
                  ))}
                </Table.Tbody>
              </Table>
            </Table.ScrollContainer>
          )}
        </Stack>
      </Card>

      <Modal opened={editing !== null} onClose={() => setEditing(null)} title={editing?.name} size="lg">
        {editing && (
          <OrganisationForm
            organisation={editing}
            plans={plans.data ?? []}
            features={features}
            onDone={done}
          />
        )}
      </Modal>
      <Modal
        opened={plan !== null}
        onClose={() => setPlan(null)}
        title={plan === 'new' ? 'New plan' : 'Edit plan'}
        size="lg"
      >
        {plan !== null && (
          <PlanForm plan={plan === 'new' ? null : plan} features={features} onDone={done} />
        )}
      </Modal>
    </Stack>
  )
}

interface OrganisationFormProps {
  organisation: PlatformOrganisation
  plans: Plan[]
  features: Record<string, string>
  onDone: () => Promise<void>
}

function OrganisationForm({ organisation, plans, features, onDone }: OrganisationFormProps) {
  const [planCode, setPlanCode] = useState(organisation.plan_code)
  const [status, setStatus] = useState<SubscriptionStatus>(organisation.status)
  const [trialEnds, setTrialEnds] = useState(organisation.trial_ends_at?.slice(0, 10) ?? '')
  const [active, setActive] = useState(organisation.is_active)
  // "" follows the plan; "on" and "off" hold for this organisation alone.
  const [overrides, setOverrides] = useState<Record<string, string>>(() =>
    Object.fromEntries(
      Object.keys(features).map((name) => [
        name,
        name in organisation.feature_overrides
          ? organisation.feature_overrides[name]
            ? 'on'
            : 'off'
          : '',
      ]),
    ),
  )
  const save = useMutation({
    mutationFn: () =>
      apiFetch(`/platform/organisations/${organisation.id}`, {
        method: 'PATCH',
        body: {
          plan_code: planCode,
          status,
          // The trial runs to the end of the day chosen.
          trial_ends_at: trialEnds ? `${trialEnds}T23:59:59Z` : null,
          clear_trial: !trialEnds,
          is_active: active,
          feature_overrides: Object.fromEntries(
            Object.entries(overrides)
              .filter(([, value]) => value !== '')
              .map(([name, value]) => [name, value === 'on']),
          ),
        },
      }),
    onSuccess: onDone,
  })

  return (
    <form
      onSubmit={(event) => {
        event.preventDefault()
        save.mutate()
      }}
    >
      <Stack>
        <FormError error={save.error} />
        <SimpleGrid cols={{ base: 1, sm: 3 }}>
          <NativeSelect
            label="Plan"
            value={planCode}
            onChange={(event) => setPlanCode(event.currentTarget.value)}
            data={plans
              .filter((item) => item.is_active || item.code === organisation.plan_code)
              .map((item) => ({ value: item.code, label: item.name }))}
          />
          <NativeSelect
            label="Status"
            description="Cancelled makes the books read-only."
            value={status}
            onChange={(event) => setStatus(event.currentTarget.value as SubscriptionStatus)}
            data={STATUSES}
          />
          <TextInput
            label="Trial ends"
            description="Only counts while the status is Trial. After it, the books are read-only."
            type="date"
            value={trialEnds}
            onChange={(event) => setTrialEnds(event.currentTarget.value)}
          />
        </SimpleGrid>
        <Text fw={600}>Features for this organisation</Text>
        <SimpleGrid cols={{ base: 1, sm: 3 }}>
          {Object.entries(features).map(([name, label]) => (
            <NativeSelect
              key={name}
              label={label}
              value={overrides[name] ?? ''}
              onChange={(event) =>
                setOverrides((current) => ({ ...current, [name]: event.currentTarget.value }))
              }
              data={[
                { value: '', label: 'As the plan says' },
                { value: 'on', label: 'On' },
                { value: 'off', label: 'Off' },
              ]}
            />
          ))}
        </SimpleGrid>
        <Checkbox
          label="Open"
          description="Unticked, the organisation is suspended: nobody can enter it. Its data is kept."
          checked={active}
          onChange={(event) => setActive(event.currentTarget.checked)}
        />
        <Group justify="flex-end">
          <Button type="submit" loading={save.isPending}>
            Save
          </Button>
        </Group>
      </Stack>
    </form>
  )
}

interface PlanFormProps {
  plan: Plan | null
  features: Record<string, string>
  onDone: () => Promise<void>
}

function PlanForm({ plan, features, onDone }: PlanFormProps) {
  const [values, setValues] = useState({
    code: plan?.code ?? '',
    name: plan?.name ?? '',
    description: plan?.description ?? '',
    price_note: plan?.price_note ?? '',
    max_companies: plan?.max_companies ?? ('' as number | ''),
    max_members: plan?.max_members ?? ('' as number | ''),
    max_documents_per_month: plan?.max_documents_per_month ?? ('' as number | ''),
    max_ai_calls_per_month: plan?.max_ai_calls_per_month ?? ('' as number | ''),
    features: plan?.features ?? Object.keys(features),
    trial_days: plan?.trial_days ?? 0,
    is_default: plan?.is_default ?? false,
    is_active: plan?.is_active ?? true,
  })
  const set = <K extends keyof typeof values>(key: K, value: (typeof values)[K]) =>
    setValues((current) => ({ ...current, [key]: value }))
  const limit = (value: number | '') => (value === '' ? null : value)
  const save = useMutation({
    mutationFn: () => {
      const body = {
        ...values,
        description: values.description || null,
        price_note: values.price_note || null,
        max_companies: limit(values.max_companies),
        max_members: limit(values.max_members),
        max_documents_per_month: limit(values.max_documents_per_month),
        max_ai_calls_per_month: limit(values.max_ai_calls_per_month),
      }
      return plan
        ? apiFetch(`/platform/plans/${plan.id}`, { method: 'PUT', body })
        : apiFetch('/platform/plans', { method: 'POST', body })
    },
    onSuccess: onDone,
  })
  const limits = [
    ['max_companies', 'Companies'],
    ['max_members', 'Members'],
    ['max_documents_per_month', 'Documents a month'],
    ['max_ai_calls_per_month', 'AI requests a month'],
  ] as const

  return (
    <form
      onSubmit={(event) => {
        event.preventDefault()
        save.mutate()
      }}
    >
      <Stack>
        <FormError error={save.error} />
        <SimpleGrid cols={{ base: 1, sm: 2 }}>
          <TextInput
            label="Code"
            description="Lower-case letters, digits and dashes. Used to name the plan in the API."
            value={values.code}
            onChange={(event) => set('code', event.currentTarget.value.toLowerCase())}
          />
          <TextInput label="Name" value={values.name} onChange={(event) => set('name', event.currentTarget.value)} />
          <TextInput
            label="Price"
            description="Words for people, such as “29 USD a month”. Nothing is charged from here."
            value={values.price_note}
            onChange={(event) => set('price_note', event.currentTarget.value)}
          />
          <NumberInput
            label="Trial (days)"
            description="A new organisation on this plan starts with a trial this long. 0: none."
            min={0}
            max={365}
            allowDecimal={false}
            value={values.trial_days}
            onChange={(value) => set('trial_days', Number(value) || 0)}
          />
        </SimpleGrid>
        <TextInput
          label="Description"
          value={values.description}
          onChange={(event) => set('description', event.currentTarget.value)}
        />
        <Text fw={600}>Limits</Text>
        <SimpleGrid cols={{ base: 2, sm: 4 }}>
          {limits.map(([key, label]) => (
            <NumberInput
              key={key}
              label={label}
              placeholder="No limit"
              min={0}
              allowDecimal={false}
              value={values[key]}
              onChange={(value) => set(key, value === '' ? '' : Number(value))}
            />
          ))}
        </SimpleGrid>
        <Text fw={600}>Features</Text>
        <Group>
          {Object.entries(features).map(([name, label]) => (
            <Checkbox
              key={name}
              label={label}
              checked={values.features.includes(name)}
              onChange={(event) =>
                set(
                  'features',
                  event.currentTarget.checked
                    ? [...values.features, name]
                    : values.features.filter((item) => item !== name),
                )
              }
            />
          ))}
        </Group>
        <Group>
          <Checkbox
            label="For new organisations"
            description="The plan an organisation gets when it signs up. One plan has this."
            checked={values.is_default}
            onChange={(event) => set('is_default', event.currentTarget.checked)}
          />
          <Checkbox
            label="Active"
            checked={values.is_active}
            onChange={(event) => set('is_active', event.currentTarget.checked)}
          />
        </Group>
        <Group justify="flex-end">
          <Button type="submit" loading={save.isPending} disabled={!values.code || !values.name}>
            Save
          </Button>
        </Group>
      </Stack>
    </form>
  )
}
