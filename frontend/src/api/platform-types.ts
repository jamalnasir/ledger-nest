export type SubscriptionStatus = 'active' | 'trialing' | 'past_due' | 'cancelled'

export interface Plan {
  id: number
  code: string
  name: string
  description: string | null
  /** What it costs, in words. Nothing is charged from here. */
  price_note: string | null
  /** `null` means no limit. */
  max_companies: number | null
  max_members: number | null
  max_documents_per_month: number | null
  max_ai_calls_per_month: number | null
  features: string[]
  trial_days: number
  is_default: boolean
  is_active: boolean
  organisations: number
}

export interface Usage {
  companies: number
  members: number
  documents_this_month: number
  ai_calls_this_month: number
}

/** An organisation's plan as its own members see it. */
export interface Subscription {
  plan: Plan
  status: SubscriptionStatus
  trial_ends_at: string | null
  /** Nothing can be changed until the plan is put right. */
  read_only: boolean
  features: string[]
  usage: Usage
}

export interface PlatformOrganisation {
  id: number
  name: string
  slug: string
  is_active: boolean
  plan_code: string
  plan_name: string
  status: SubscriptionStatus
  trial_ends_at: string | null
  read_only: boolean
  feature_overrides: Record<string, boolean>
  owner_emails: string[]
  created_at: string
  usage: Usage
}

export interface PlatformSummary {
  organisations: number
  active: number
  trialing: number
  suspended: number
  users: number
  /** Feature name to what it is called. */
  features: Record<string, string>
}
