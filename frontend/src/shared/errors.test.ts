import { describe, expect, it } from 'vitest'
import { friendlyError } from './errors'

// Sweep 2026-12-29 10:54: known backend details rendered as raw
// English inside the Arabic UI, and a long paste showed raw
// pydantic validation text.
describe('friendlyError known backend details', () => {
  it('localizes archived-company freeze', () => {
    const out = friendlyError(
      new Error('Company is archived and frozen. Unarchive it to make changes.'),
      'fallback',
    )
    expect(out).not.toContain('archived and frozen')
    expect(out).toContain('مجمدة')
  })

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

describe('friendlyError session expiry (sweep 2026-12-29 17:54)', () => {
  it('localizes own-session 401 and notifies App', () => {
    const seen: string[] = []
    const on = () => seen.push('expired')
    window.addEventListener('nexus-session-expired', on)
    try {
      const err = Object.assign(new Error('Not authenticated'), { status: 401 })
      const out = friendlyError(err, 'fallback')
      expect(out).not.toContain('Not authenticated')
      expect(seen).toEqual(['expired'])
      // Wrong-password style errors (no status) must not log out.
      expect(friendlyError(new Error('Incorrect email or password'), 'x'))
        .toBe('Incorrect email or password')
      expect(seen).toEqual(['expired'])
    } finally {
      window.removeEventListener('nexus-session-expired', on)
    }
  })
})

describe('friendlyError raw pydantic (mega 2026-12-31)', () => {
  it('maps cannot-be-empty and between-range validation', () => {
    expect(friendlyError(new Error('title: Value error, Title cannot be empty'), 'fb'))
      .toBe('لا يمكن ترك هذا الحقل فارغًا.')
    expect(friendlyError(new Error('expiry_hours: Value error, expiry_hours must be between 1 and 8760'), 'fb'))
      .toContain('1')
    expect(friendlyError(new Error('x: Value error, something internal'), 'fb')).toBe('fb')
  })
})
