import { describe, expect, it, beforeEach, vi } from 'vitest'
import { DEFAULT_LOCALE, detectLocale, initI18n, t, tDynamic } from './index'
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

  // Regression (mega hunt 2026-12-31, cycle 6): memory Pin/Unpin was
  // translated as Install/Uninstall in most locales (Arabic تثبيت is
  // ambiguous), so unpinning a memory looked like uninstalling software.
  it('pin/unpin are not install/uninstall in any locale', () => {
    for (const lang of LANGUAGES) {
      const dict = localeFiles[`./locales/${lang.code}.json`]
      expect(dict['تثبيت'], `${lang.code} pin`).not.toBe(dict['إلغاء التثبيت'])
      expect(dict['تثبيت'], `${lang.code} pin vs install`).not.toBe(dict['تثبيت المهارة'])
    }
    const de = localeFiles['./locales/de.json']
    expect(de['تثبيت']).toBe('Anheften')
    expect(de['إلغاء التثبيت']).toBe('Anheftung lösen')
    const fr = localeFiles['./locales/fr.json']
    expect(fr['إلغاء التثبيت']).toBe('Désépingler')
    const zh = localeFiles['./locales/zh-CN.json']
    expect(zh['إلغاء التثبيت']).toBe('取消置顶')
  })

  // Regression (mega hunt cycle 7): office zoom-out read "Minimize"
  // and the invite-code placeholder "Enter call code" in English
  // (and minimize/maximize/call variants in a dozen locales).
  it('zoom and invite-code labels are not minimize/call', () => {
    const en = localeFiles['./locales/en.json']
    expect(en['تصغير']).toBe('Zoom out')
    expect(en['تكبير']).toBe('Zoom in')
    expect(en['أدخل كود الدعوة']).toBe('Enter invite code')
    const ru = localeFiles['./locales/ru.json']
    expect(ru['تصغير']).toBe('Уменьшить')
    const pt = localeFiles['./locales/pt.json']
    expect(pt['أدخل كود الدعوة']).toBe('Insira o código de convite')
  })
})

describe('English-first default', () => {
  beforeEach(() => {
    localStorage.clear()
    window.history.replaceState(null, '', '/')
    vi.spyOn(navigator, 'language', 'get').mockReturnValue('ar-EG')
  })

  it('defaults to English on a fresh install even on an Arabic system', () => {
    expect(DEFAULT_LOCALE).toBe('en')
    expect(detectLocale()).toBe('en')
  })

  it('keeps an explicit saved choice fixed across restarts', () => {
    localStorage.setItem('nexus-language', 'ar')
    expect(detectLocale()).toBe('ar')
    localStorage.setItem('nexus-language', 'de')
    expect(detectLocale()).toBe('de')
  })

  it('saved choice wins over a ?lang= link', () => {
    localStorage.setItem('nexus-language', 'en')
    window.history.replaceState(null, '', '/?lang=ar')
    expect(detectLocale()).toBe('en')
  })

  it('renders English with no Arabic after fresh init', async () => {
    await initI18n()
    expect(document.documentElement.lang).toBe('en')
    expect(document.documentElement.dir).toBe('ltr')
    expect(document.title).toBe('NEXUS AI')
    for (const key of ['الشركات', 'المكتب', 'تبديل اللغة', 'اللغة الحالية']) {
      expect(t(key)).not.toMatch(/[\u0600-\u06FF]/)
    }
  })

  // Regression (sweep 2026-12-28 17:54): BACKEND_STRINGS mapped
  // company/task/senior to Arabic labels missing from every locale
  // catalog, so the English employee drawer showed "الشركة, Employee,
  // المهمة" for memory scopes.
  it('translates backend scope/rank codes in English', async () => {
    await initI18n()
    expect(tDynamic('company')).toBe('Company')
    expect(tDynamic('task')).toBe('Task')
    expect(tDynamic('employee')).toBe('Employee')
    expect(tDynamic('senior')).toBe('Senior')
    // Sweep 2026-12-29 19:54: meeting status leaked raw snake_case.
    expect(tDynamic('actions_approved')).toBe('Action items approved')
  })
})
