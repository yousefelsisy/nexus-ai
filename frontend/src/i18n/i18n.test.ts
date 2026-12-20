import { describe, expect, it } from 'vitest'
import { LANGUAGES, RTL_CODES } from './languages'
import ar from './locales/ar.json'

const localeFiles = import.meta.glob<Record<string, string>>('./locales/*.json', {
  eager: true,
  import: 'default',
})

describe('i18n registry', () => {
  it('has unique codes and valid dirs', () => {
    const codes = LANGUAGES.map((l) => l.code)
    expect(new Set(codes).size).toBe(codes.length)
    for (const l of LANGUAGES) expect(['ltr', 'rtl']).toContain(l.dir)
  })

  it('marks Arabic, Persian, Urdu, Hebrew, Pashto as RTL', () => {
    for (const code of ['ar', 'fa', 'ur', 'he', 'ps']) expect(RTL_CODES.has(code)).toBe(true)
    expect(RTL_CODES.has('en')).toBe(false)
  })
})

describe('locale parity', () => {
  const arKeys = Object.keys(ar).sort()

  it('every registered language has a locale file with full key parity', () => {
    for (const lang of LANGUAGES) {
      const dict = localeFiles[`./locales/${lang.code}.json`]
      expect(dict, `missing locale file for ${lang.code}`).toBeDefined()
      expect(Object.keys(dict).sort(), `key mismatch for ${lang.code}`).toEqual(arKeys)
    }
  })

  it('no empty translations and placeholders preserved', () => {
    for (const lang of LANGUAGES) {
      const dict = localeFiles[`./locales/${lang.code}.json`]
      for (const [key, value] of Object.entries(dict)) {
        expect(value.trim(), `${lang.code}: empty for ${key}`).not.toBe('')
        const want = (key.match(/\{\d+\}/g) ?? []).sort()
        const got = (value.match(/\{\d+\}/g) ?? []).sort()
        expect(got, `${lang.code}: placeholders for ${key}`).toEqual(want)
      }
    }
  })
})
