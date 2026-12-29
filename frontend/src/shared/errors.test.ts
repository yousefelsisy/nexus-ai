import { describe, expect, it } from 'vitest'
import { friendlyError } from './errors'

// Sweep 2026-12-29 10:54: known backend details rendered as raw
// English inside the Arabic UI, and a long paste showed raw
// pydantic validation text.
describe('friendlyError known backend details', () => {
  it('localizes duplicate company', () => {
    const out = friendlyError(
      new Error('A company with this name already exists. Choose a different name.'),
      'fallback',
    )
    expect(out).not.toContain('already exists')
    expect(out.length).toBeGreaterThan(5)
  })

  it('localizes employee-with-history delete refusal', () => {
    const out = friendlyError(
      new Error('Employee has tasks, chats or other history and cannot be deleted. Set the employee status to inactive/archived instead.'),
      'fallback',
    )
    expect(out).not.toContain('cannot be deleted')
  })

  it('localizes private provider URL admin requirement', () => {
    const out = friendlyError(
      new Error('Local/private provider URLs require the instance admin'),
      'fallback',
    )
    expect(out).not.toContain('instance admin')
  })

  it('turns pydantic max-length into a plain message with the limit', () => {
    const out = friendlyError(
      new Error('name: String should have at most 255 characters'),
      'fallback',
    )
    expect(out).not.toContain('String should')
    expect(out).toContain('255')
  })

  it('still passes through unknown specific details', () => {
    expect(friendlyError(new Error('Invalid invite code'), 'x')).toBe('Invalid invite code')
  })
})
