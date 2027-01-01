import { describe, expect, it } from 'vitest'

import { actionLabel, describeChanges } from './audit-format.ts'

describe('audit formatting', () => {
  it('labels known actions and falls back to the raw action', () => {
    expect(actionLabel('member.added')).toBe('Added a member')
    expect(actionLabel('journal.posted')).toBe('journal.posted')
  })

  it('describes before-and-after changes and plain values', () => {
    expect(
      describeChanges({ role: { from: 'clerk', to: 'admin' }, email: 'bob@example.com' }),
    ).toEqual(['role: clerk → admin', 'email: bob@example.com'])
    expect(describeChanges(null)).toEqual([])
  })
})
