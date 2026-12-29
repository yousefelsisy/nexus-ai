// Gettext-style i18n: the Arabic source string is the key.
// t('الشركات') -> translation in the active locale, falling back to
// English, then to the source string itself. Interpolation: {0}, {1}...
import { LANGUAGES, languageInfo } from './languages'

export { LANGUAGES, languageInfo }
export type { LanguageInfo } from './languages'

type Dict = Record<string, string>

const STORAGE_KEY = 'nexus-language'
export const DEFAULT_LOCALE = 'en'

const loaders = import.meta.glob<{ default: Dict }>('./locales/*.json')

let currentLocale = DEFAULT_LOCALE
let currentDict: Dict = {}
let fallbackDict: Dict = {}

export function getLocale(): string {
  return currentLocale
}

export function getDirection(): 'ltr' | 'rtl' {
  return languageInfo(currentLocale).dir
}

function storedLocale(): string | null {
  try {
    return localStorage.getItem(STORAGE_KEY)
  } catch {
    return null
  }
}

export function detectLocale(): string {
  // Fresh installs always start in English. Browser/OS language is
  // deliberately ignored so an Arabic system cannot flip the default.
  // An explicit user choice (switcher -> localStorage) wins and stays
  // fixed across restarts; ?lang= is only a one-off explicit override
  // when no saved choice exists yet.
  const stored = storedLocale()
  if (stored && LANGUAGES.some((l) => l.code === stored)) return stored
  const param =
    typeof window !== 'undefined'
      ? new URLSearchParams(window.location.search).get('lang')
      : null
  if (param && LANGUAGES.some((l) => l.code === param)) return param
  return DEFAULT_LOCALE
}

async function loadDict(code: string): Promise<Dict> {
  const loader = loaders[`./locales/${code}.json`]
  if (!loader) return {}
  try {
    const mod = await loader()
    return mod.default ?? {}
  } catch {
    return {}
  }
}

/** Load locale dictionaries and apply lang/dir. Call before first render. */
export async function initI18n(locale?: string): Promise<string> {
  currentLocale = locale && LANGUAGES.some((l) => l.code === locale) ? locale : detectLocale()
  ;[currentDict, fallbackDict] = await Promise.all([
    loadDict(currentLocale),
    currentLocale === 'en' ? Promise.resolve({}) : loadDict('en'),
  ])
  applyDocumentLocale()
  return currentLocale
}

function applyDocumentLocale() {
  if (typeof document === 'undefined') return
  document.documentElement.lang = currentLocale
  document.documentElement.dir = getDirection()
  document.title = 'NEXUS AI'
}

/** Persist choice and reload so module-level label maps re-evaluate. */
export function setLocale(code: string) {
  if (!LANGUAGES.some((l) => l.code === code)) return
  try {
    localStorage.setItem(STORAGE_KEY, code)
  } catch {
    /* storage unavailable */
  }
  if (typeof window !== 'undefined') window.location.reload()
}

export function t(source: string, vars?: Record<string, string | number>): string {
  let out = currentDict[source] ?? fallbackDict[source] ?? source
  if (vars) {
    out = out.replace(/\{(\w+)\}/g, (m, k) => (k in vars ? String(vars[k]) : m))
  }
  return out
}

/** Translate a backend-provided Arabic status/label if a translation exists. */
const BACKEND_STRINGS: Record<string, string> = {
  'Manual approval required': 'موافقة يدوية مطلوبة',
  'Task rejected by approver': 'رفضها المعتمِد',
  'untested': 'لم يُختبر بعد',
  'error': 'خطأ',
  'healthy': 'سليم',
  'unhealthy': 'غير سليم',
  'Read the contents of a file from the filesystem': 'قراءة محتوى ملف من نظام الملفات',
  'Write content to a file on the filesystem': 'كتابة محتوى في ملف على نظام الملفات',
  'List files and directories at a given path': 'عرض الملفات والمجلدات في مسار معين',
  'Fetch content from a URL (HTTP GET only)': 'جلب محتوى من رابط (GET فقط)',
  'Search the web using DuckDuckGo HTML endpoint': 'البحث في الويب عبر DuckDuckGo',
  'Execute Python code in a sandboxed environment': 'تنفيذ كود بايثون في بيئة معزولة',
  'waiting_for_approval': 'ينتظر الموافقة',
  'actions_approved': 'تمت الموافقة على بنود العمل',
  'waiting_for_input': 'ينتظر إدخالًا',
  'blocked': 'متوقف',
  'cancelled': 'ملغي',
  'draft': 'مسودة',
  'queued': 'في الانتظار', 'running': 'جاري التنفيذ', 'completed': 'مكتمل', 'failed': 'فشل',
  'active': 'نشط', 'inactive': 'غير نشط', 'ceo': 'المدير التنفيذي',
  'department_head': 'رئيس قسم', 'team_lead': 'قائد فريق', 'senior': 'سينيور',
  'member': 'عضو', 'intern': 'متدرب', 'company': 'الشركة', 'employee': 'الموظف', 'task': 'المهمة',
}
export function tDynamic(source: string | null | undefined): string {
  if (!source) return ''
  const mapped = BACKEND_STRINGS[source]
  if (mapped) return t(mapped)
  const prefixed = source.match(/^(Proposal|Hiring|Blocked task): (.+)$/)
  if (prefixed) {
    const label = ({ Proposal: 'اقتراح', Hiring: 'توظيف', 'Blocked task': 'مهمة متوقفة' } as Record<string, string>)[prefixed[1]]
    return `${t(label)}: ${prefixed[2]}`
  }
  return currentDict[source] ?? fallbackDict[source] ?? source
}

export function formatDateTime(value: string | number | Date): string {
  const d = new Date(value)
  if (Number.isNaN(d.getTime())) return String(value)
  return d.toLocaleString(currentLocale, { dateStyle: 'medium', timeStyle: 'short' })
}

export function formatDate(value: string | number | Date): string {
  const d = new Date(value)
  if (Number.isNaN(d.getTime())) return String(value)
  return d.toLocaleDateString(currentLocale, { dateStyle: 'medium' })
}

export function formatTime(value: string | number | Date): string {
  return new Date(value).toLocaleTimeString(currentLocale, {
    hour: '2-digit',
    minute: '2-digit',
  })
}

export function formatNumber(value: number): string {
  return new Intl.NumberFormat(currentLocale).format(value)
}
