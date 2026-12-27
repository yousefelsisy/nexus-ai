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
        <section className="card settings-card settings-card-language" aria-labelledby="settings-language">
          <h3 id="settings-language">{t("اللغة")}</h3>
          <p className="settings-hint">{t("لغة واجهة البرنامج. اختيارك يبقى محفوظًا على هذا الجهاز.")}</p>
          <LanguageSwitcher />
        </section>
        <section className="card settings-card settings-card-theme" aria-labelledby="settings-theme">
          <h3 id="settings-theme">{t("المظهر")}</h3>
          <p className="settings-hint">{t("الوضع الفاتح أو الداكن للبرنامج كله.")}</p>
          <ThemeToggle />
        </section>
        <section className="card settings-card settings-card-interface" aria-labelledby="settings-interface">
          <h3 id="settings-interface">{t("تخصيص الواجهة")}</h3>
          <p className="settings-hint">{t("رتّب الشريط الجانبي، أو أعد فتح صفحة البدء والجولة والاختصارات.")}</p>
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
