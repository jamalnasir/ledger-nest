import type { AuditEntry } from '../../api/types.ts'

const ACTION_LABELS: Record<string, string> = {
  'organisation.created': 'Created the organisation',
  'organisation.updated': 'Changed organisation details',
  'member.added': 'Added a member',
  'member.role_changed': 'Changed a member\'s role',
  'member.removed': 'Removed a member',
  'member.left': 'Left the organisation',
}

export function actionLabel(action: string): string {
  return ACTION_LABELS[action] ?? action
}

function isChange(value: unknown): value is { from: unknown; to: unknown } {
  return typeof value === 'object' && value !== null && 'from' in value && 'to' in value
}

/** One line per changed field, such as "role: clerk → admin". */
export function describeChanges(changes: AuditEntry['changes']): string[] {
  if (!changes) return []
  return Object.entries(changes).map(([field, value]) =>
    isChange(value)
      ? `${field}: ${String(value.from)} → ${String(value.to)}`
      : `${field}: ${String(value)}`,
  )
}
