import { t } from '../i18n'

interface RememberMeFieldProps {
  id: string
  checked: boolean
  disabled?: boolean
  onChange: (checked: boolean) => void
}

/**
 * "Remember me" choice shared by the login and register forms.
 * Checked = 30-day refresh session kept in localStorage; unchecked =
 * session-only login (12-hour server cap, tokens in sessionStorage).
 * The backend enforces both durations; this only sends the choice.
 */
export function RememberMeField({ id, checked, disabled, onChange }: RememberMeFieldProps) {
  return (
    <div className="remember-me">
      <label className="remember-me-label" htmlFor={id}>
        <input
          type="checkbox"
          id={id}
          checked={checked}
          disabled={disabled}
          onChange={(e) => onChange(e.target.checked)}
        />
        <span>{t("تذكّرني")}</span>
      </label>
      <p className="remember-me-hint">
        {t("يبقيك مسجلًا لمدة 30 يومًا على هذا الجهاز. بدونه تنتهي الجلسة بعد 12 ساعة أو عند إغلاق المتصفح.")}
      </p>
    </div>
  )
}
