import { t } from '../i18n'

export function friendlyError(err: unknown, fallback: string): string {
  const msg = err instanceof Error ? err.message : ''
  if (!msg || /failed to fetch|networkerror|load failed/i.test(msg)) {
    return t("تعذر الاتصال بالخادم. تأكد أنه يعمل ثم أعد المحاولة.")
  }
  // Only the API layer's own generic "Failed to …" strings are hidden.
  // A plain-English backend detail ("Invalid invite code") is the
  // useful part — hiding it left vague fallbacks like "Join failure".
  if (/^failed to /i.test(msg)) return fallback
  // Known backend details are plain English; show them in the UI
  // language instead of leaking the raw server string (sweep
  // 2026-12-29 10:54: duplicate-company, employee-delete and
  // private-provider errors rendered in English inside Arabic UI,
  // and a long paste showed raw pydantic "name: String should...").
  if (/company is archived and frozen/i.test(msg)) {
    return t("الشركة مؤرشفة ومجمدة. ألغِ أرشفتها لإجراء تغييرات.")
  }
  if (/company with this name already exists/i.test(msg)) {
    return t("توجد شركة بهذا الاسم بالفعل. اختر اسمًا مختلفًا.")
  }
  if (/employee has tasks, chats or other history/i.test(msg)) {
    return t("لدى الموظف مهام أو محادثات أو سجل آخر ولا يمكن حذفه. غيّر حالته إلى غير نشط/مؤرشف بدلاً من ذلك.")
  }
  if (/local\/private .* urls require the instance admin/i.test(msg)) {
    return t("روابط المزود المحلية/الخاصة تتطلب مسؤول النسخة.")
  }
  // Raw pydantic validation leaked to users ("title: Value error,
  // Title cannot be empty", "expiry_hours: Value error, … must be
  // between 1 and 8760") for whitespace-only names and bad invite
  // numbers (mega hunt 2026-12-31).
  if (/cannot be empty/i.test(msg)) return t("لا يمكن ترك هذا الحقل فارغًا.")
  const between = /must be between (\d+) and (\d+)/i.exec(msg)
  if (between) return t("القيمة يجب أن تكون بين {min} و{max}.", { min: between[1], max: between[2] })
  if (/value error/i.test(msg)) return fallback
  const tooLong = /string should have at most (\d+) characters/i.exec(msg)
  if (tooLong) return t("النص طويل جدًا: الحد الأقصى {max} حرفًا.", { max: tooLong[1] })
  // Own-session 401 (sweep 2026-12-29 17:54): the refresh token is
  // gone/rejected too, so every section just bannered raw English
  // "Not authenticated" with a useless Retry while the shell stayed
  // logged-in-looking. Tell App to return to the login screen;
  // autosaved drafts survive for after re-login. A wrong-password
  // login error carries no status and a different message, so it
  // never triggers this.
  const status = (err as { status?: number } | null)?.status
  if (status === 401 || /^not authenticated$/i.test(msg.trim())) {
    window.dispatchEvent(new CustomEvent('nexus-session-expired'))
    return t("انتهت جلستك. سجّل الدخول من جديد للمتابعة.")
  }
  return msg
}
