import { t } from '../i18n'
import { LanguageSwitcher } from '../i18n/LanguageSwitcher'
import { ThemeToggle } from './ThemeToggle'

interface SettingsSectionProps {
  onCustomize: () => void
  onGettingStarted: () => void
  onTour: () => void
  onShortcuts: () => void
}

/** App settings in one page. Language lives here (not in the sidebar),
 *  together with theme and the interface tools. */
export function SettingsSection({ onCustomize, onGettingStarted, onTour, onShortcuts }: SettingsSectionProps) {
  return (
    <div className="settings-section">
      <div className="section-header"><h2>{t("الإعدادات")}</h2></div>
      <div className="settings-grid">
        <section className="card settings-card" aria-labelledby="settings-language">
          <h3 id="settings-language">{t("اللغة")}</h3>
          <LanguageSwitcher />
        </section>
        <section className="card settings-card" aria-labelledby="settings-theme">
          <h3 id="settings-theme">{t("المظهر")}</h3>
          <ThemeToggle />
        </section>
        <section className="card settings-card" aria-labelledby="settings-interface">
          <h3 id="settings-interface">{t("تخصيص الواجهة")}</h3>
          <div className="settings-actions">
            <button type="button" className="btn btn-secondary" onClick={onCustomize}>{t("تخصيص الواجهة")}</button>
            <button type="button" className="btn btn-secondary" onClick={onGettingStarted}>{t("البدء")}</button>
            <button type="button" className="btn btn-secondary" onClick={onTour}>{t("جولة تعريفية")}</button>
            <button type="button" className="btn btn-secondary" onClick={onShortcuts}>{t("اختصارات لوحة المفاتيح")}</button>
          </div>
        </section>
      </div>
    </div>
  )
}
