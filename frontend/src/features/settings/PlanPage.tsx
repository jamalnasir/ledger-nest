import { Alert, Badge, Card, Group, Loader, Progress, SimpleGrid, Stack, Text, Title } from '@mantine/core'
import { FormError } from '../../components/FormError.tsx'
import { useOrganisation } from '../auth/auth-context.ts'
import { usePlan } from './plan-api.ts'

const FEATURES: Record<string, string> = {
  ai: 'AI features',
  custom_roles: 'Roles of your own',
  e_invoicing: 'Electronic invoices',
}
const STATUS: Record<string, { label: string; color: string }> = {
  active: { label: 'Active', color: 'green' },
  trialing: { label: 'Trial', color: 'blue' },
  past_due: { label: 'Payment overdue', color: 'yellow' },
  cancelled: { label: 'Cancelled', color: 'red' },
}

function Meter({ label, used, limit }: { label: string; used: number; limit: number | null }) {
  const full = limit !== null && used >= limit
  return (
    <Card withBorder padding="sm">
      <Text size="sm" c="dimmed">
        {label}
      </Text>
      <Text fw={600}>
        {used}
        {limit === null ? '' : ` of ${limit}`}
      </Text>
      {limit === null ? (
        <Text size="xs" c="dimmed">
          No limit
        </Text>
      ) : (
        <Progress
          mt={6}
          value={limit === 0 ? 100 : Math.min(100, (used / limit) * 100)}
          color={full ? 'red' : 'teal'}
          aria-label={`${label}: ${used} of ${limit}`}
        />
      )}
    </Card>
  )
}

/** The organisation's plan: what it allows and how much of it is used. */
export function PlanPage() {
  const organisation = useOrganisation()
  const plan = usePlan()
  if (plan.isPending) return <Loader aria-label="Loading the plan" />
  if (plan.error) return <FormError error={plan.error} />
  const data = plan.data
  const status = STATUS[data.status]

  return (
    <Stack>
      <div>
        <Group gap="sm">
          <Title order={2}>Plan and usage</Title>
          <Badge color={status.color} variant="light">
            {status.label}
          </Badge>
        </Group>
        <Text c="dimmed">
          {organisation.name} is on the {data.plan.name} plan
          {data.plan.price_note ? ` (${data.plan.price_note})` : ''}.
          {data.plan.description ? ` ${data.plan.description}` : ''}
        </Text>
      </div>
      {data.read_only && (
        <Alert color="red" variant="light" title="Nothing can be changed at the moment">
          The trial or subscription has ended. Your books can still be read and exported.
          Whoever runs this service can put the plan right.
        </Alert>
      )}
      {!data.read_only && data.status === 'trialing' && data.trial_ends_at && (
        <Alert color="blue" variant="light">
          The trial runs until {new Date(data.trial_ends_at).toLocaleDateString()}. After
          that the books can be read but not changed, until a plan is chosen.
        </Alert>
      )}
      <SimpleGrid cols={{ base: 1, xs: 2, md: 4 }}>
        <Meter label="Companies" used={data.usage.companies} limit={data.plan.max_companies} />
        <Meter label="Members" used={data.usage.members} limit={data.plan.max_members} />
        <Meter
          label="Invoices, bills and expenses this month"
          used={data.usage.documents_this_month}
          limit={data.plan.max_documents_per_month}
        />
        <Meter
          label="AI requests this month"
          used={data.usage.ai_calls_this_month}
          limit={data.plan.max_ai_calls_per_month}
        />
      </SimpleGrid>
      <div>
        <Text fw={600}>Included</Text>
        <Group gap="xs" mt={6}>
          {Object.entries(FEATURES).map(([name, label]) => (
            <Badge
              key={name}
              variant="light"
              color={data.features.includes(name) ? 'teal' : 'gray'}
              td={data.features.includes(name) ? undefined : 'line-through'}
            >
              {label}
            </Badge>
          ))}
        </Group>
      </div>
    </Stack>
  )
}
