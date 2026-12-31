import { describe, expect, it } from 'vitest'
import { avatarInitials } from './initials'

// Regression (real-use sweep 2026-12-31 07:54): presence/chat avatars
// used name.slice(0, 1), so an emoji-first name rendered a lone
// surrogate (broken glyph), "(Paren) Person" showed "(", and the
// single Arabic initial "أ" read like a Latin "i" at avatar size.
describe('avatarInitials', () => {
  it('skips a leading emoji instead of splitting its surrogate pair', () => {
    expect(avatarInitials('🚀 Rocket Person')).toBe('RP')
  })

  it('skips leading punctuation', () => {
    expect(avatarInitials('(Paren) Person')).toBe('PP')
  })

  it('uses two Arabic initials, separated so they do not ligature', () => {
    expect(avatarInitials('أحمد محمد السيد')).toBe('أ\u200Cم')
    expect(avatarInitials('شركة النور')).toBe('ش\u200Cا')
  })

  it('keeps plain Latin initials and single-word names', () => {
    expect(avatarInitials('Alice Smith')).toBe('AS')
    expect(avatarInitials('Alice0754')).toBe('A')
    expect(avatarInitials('Émile Zola')).toBe('ÉZ')
  })

  it('falls back for emoji-only and empty names', () => {
    expect(avatarInitials('🚀')).toBe('🚀')
    expect(avatarInitials('')).toBe('?')
    expect(avatarInitials('   ')).toBe('?')
  })
})
