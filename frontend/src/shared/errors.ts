import { t } from '../i18n'

export function friendlyError(err: unknown, fallback: string): string {
  const msg = err instanceof Error ? err.message : ''
  if (!msg || /failed to fetch|networkerror|load failed/i.test(msg)) {
    return t("تعذر الاتصال بالخادم. تأكد أنه يعمل ثم أعد المحاولة.")
  }
  if (/^failed to /i.test(msg) || /^[A-Z][a-z]+( [a-z]+)+$/.test(msg)) return fallback
  return msg
}
