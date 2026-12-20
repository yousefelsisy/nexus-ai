// Language registry. Tier 1 = full UI translation, reviewed.
// Tier 2 = machine-assisted full UI translation (same keys, may need native review).
export interface LanguageInfo {
  code: string
  name: string // English name
  nativeName: string
  dir: 'ltr' | 'rtl'
  tier: 1 | 2
}

export const LANGUAGES: LanguageInfo[] = [
  { code: 'ar', name: 'Arabic', nativeName: 'العربية', dir: 'rtl', tier: 1 },
  { code: 'en', name: 'English', nativeName: 'English', dir: 'ltr', tier: 1 },
  { code: 'es', name: 'Spanish', nativeName: 'Español', dir: 'ltr', tier: 1 },
  { code: 'fr', name: 'French', nativeName: 'Français', dir: 'ltr', tier: 1 },
  { code: 'de', name: 'German', nativeName: 'Deutsch', dir: 'ltr', tier: 1 },
  { code: 'pt', name: 'Portuguese', nativeName: 'Português', dir: 'ltr', tier: 1 },
  { code: 'it', name: 'Italian', nativeName: 'Italiano', dir: 'ltr', tier: 1 },
  { code: 'nl', name: 'Dutch', nativeName: 'Nederlands', dir: 'ltr', tier: 1 },
  { code: 'ru', name: 'Russian', nativeName: 'Русский', dir: 'ltr', tier: 1 },
  { code: 'uk', name: 'Ukrainian', nativeName: 'Українська', dir: 'ltr', tier: 1 },
  { code: 'pl', name: 'Polish', nativeName: 'Polski', dir: 'ltr', tier: 1 },
  { code: 'tr', name: 'Turkish', nativeName: 'Türkçe', dir: 'ltr', tier: 1 },
  { code: 'fa', name: 'Persian', nativeName: 'فارسی', dir: 'rtl', tier: 1 },
  { code: 'ur', name: 'Urdu', nativeName: 'اردو', dir: 'rtl', tier: 1 },
  { code: 'hi', name: 'Hindi', nativeName: 'हिन्दी', dir: 'ltr', tier: 1 },
  { code: 'bn', name: 'Bengali', nativeName: 'বাংলা', dir: 'ltr', tier: 1 },
  { code: 'id', name: 'Indonesian', nativeName: 'Bahasa Indonesia', dir: 'ltr', tier: 1 },
  { code: 'ms', name: 'Malay', nativeName: 'Bahasa Melayu', dir: 'ltr', tier: 1 },
  { code: 'vi', name: 'Vietnamese', nativeName: 'Tiếng Việt', dir: 'ltr', tier: 1 },
  { code: 'th', name: 'Thai', nativeName: 'ไทย', dir: 'ltr', tier: 1 },
  { code: 'ja', name: 'Japanese', nativeName: '日本語', dir: 'ltr', tier: 1 },
  { code: 'ko', name: 'Korean', nativeName: '한국어', dir: 'ltr', tier: 1 },
  { code: 'zh-CN', name: 'Simplified Chinese', nativeName: '简体中文', dir: 'ltr', tier: 1 },
  { code: 'zh-TW', name: 'Traditional Chinese', nativeName: '繁體中文', dir: 'ltr', tier: 1 },
  { code: 'he', name: 'Hebrew', nativeName: 'עברית', dir: 'rtl', tier: 1 },
  { code: 'el', name: 'Greek', nativeName: 'Ελληνικά', dir: 'ltr', tier: 1 },
  { code: 'cs', name: 'Czech', nativeName: 'Čeština', dir: 'ltr', tier: 1 },
  { code: 'ro', name: 'Romanian', nativeName: 'Română', dir: 'ltr', tier: 1 },
  { code: 'hu', name: 'Hungarian', nativeName: 'Magyar', dir: 'ltr', tier: 1 },
  { code: 'sv', name: 'Swedish', nativeName: 'Svenska', dir: 'ltr', tier: 1 },
  { code: 'no', name: 'Norwegian', nativeName: 'Norsk', dir: 'ltr', tier: 1 },
  { code: 'da', name: 'Danish', nativeName: 'Dansk', dir: 'ltr', tier: 1 },
  { code: 'fi', name: 'Finnish', nativeName: 'Suomi', dir: 'ltr', tier: 1 },
  // Tier 2 — machine-assisted, native review welcome
  { code: 'az', name: 'Azerbaijani', nativeName: 'Azərbaycan', dir: 'ltr', tier: 2 },
  { code: 'bg', name: 'Bulgarian', nativeName: 'Български', dir: 'ltr', tier: 2 },
  { code: 'ca', name: 'Catalan', nativeName: 'Català', dir: 'ltr', tier: 2 },
  { code: 'hr', name: 'Croatian', nativeName: 'Hrvatski', dir: 'ltr', tier: 2 },
  { code: 'et', name: 'Estonian', nativeName: 'Eesti', dir: 'ltr', tier: 2 },
  { code: 'fil', name: 'Filipino', nativeName: 'Filipino', dir: 'ltr', tier: 2 },
  { code: 'ka', name: 'Georgian', nativeName: 'ქართული', dir: 'ltr', tier: 2 },
  { code: 'gu', name: 'Gujarati', nativeName: 'ગુજરાતી', dir: 'ltr', tier: 2 },
  { code: 'hy', name: 'Armenian', nativeName: 'Հայերեն', dir: 'ltr', tier: 2 },
  { code: 'kk', name: 'Kazakh', nativeName: 'Қазақша', dir: 'ltr', tier: 2 },
  { code: 'kn', name: 'Kannada', nativeName: 'ಕನ್ನಡ', dir: 'ltr', tier: 2 },
  { code: 'lt', name: 'Lithuanian', nativeName: 'Lietuvių', dir: 'ltr', tier: 2 },
  { code: 'lv', name: 'Latvian', nativeName: 'Latviešu', dir: 'ltr', tier: 2 },
  { code: 'ml', name: 'Malayalam', nativeName: 'മലയാളം', dir: 'ltr', tier: 2 },
  { code: 'mr', name: 'Marathi', nativeName: 'मराठी', dir: 'ltr', tier: 2 },
  { code: 'pa', name: 'Punjabi', nativeName: 'ਪੰਜਾਬੀ', dir: 'ltr', tier: 2 },
  { code: 'ps', name: 'Pashto', nativeName: 'پښتو', dir: 'rtl', tier: 2 },
  { code: 'sk', name: 'Slovak', nativeName: 'Slovenčina', dir: 'ltr', tier: 2 },
  { code: 'sl', name: 'Slovenian', nativeName: 'Slovenščina', dir: 'ltr', tier: 2 },
  { code: 'sr', name: 'Serbian', nativeName: 'Српски', dir: 'ltr', tier: 2 },
  { code: 'sw', name: 'Swahili', nativeName: 'Kiswahili', dir: 'ltr', tier: 2 },
  { code: 'ta', name: 'Tamil', nativeName: 'தமிழ்', dir: 'ltr', tier: 2 },
  { code: 'te', name: 'Telugu', nativeName: 'తెలుగు', dir: 'ltr', tier: 2 },
  { code: 'uz', name: 'Uzbek', nativeName: 'O‘zbek', dir: 'ltr', tier: 2 },
]

export const RTL_CODES = new Set(LANGUAGES.filter((l) => l.dir === 'rtl').map((l) => l.code))

export function languageInfo(code: string): LanguageInfo {
  return LANGUAGES.find((l) => l.code === code) ?? LANGUAGES[1]
}
