import { useCallback, useEffect, useRef, useState } from 'react'
import {
  LanDevice, LanStatus, disconnectLanDevice, getLanStatus, isStaleLanStatus,
  listLanDevices, startLan, stopLan,
} from '../api/lan'
import { createPairingToken, PairToken } from '../api/pairing'
import { formatDateTime, t } from '../i18n'
import { friendlyError } from '../shared/errors'
import { copyText } from '../shared/clipboard'
import { notify } from './Toasts'

const PORT_STORAGE_KEY = 'nexus-lan-port'
const DEFAULT_PORT = 8000

function savedPort(): number {
  try {
    const n = Number(localStorage.getItem(PORT_STORAGE_KEY))
    return Number.isInteger(n) && n >= 1024 && n <= 65535 ? n : DEFAULT_PORT
  } catch {
    return DEFAULT_PORT
  }
}

function addressUrl(address: string, port: number | null, https = false): string {
  if (/^https?:\/\//i.test(address)) return address
  const host = address.includes(':') && !address.startsWith('[') ? `[${address}]` : address
  return `${https ? 'https' : 'http'}://${host}${port ? `:${port}` : ''}`
}

export function LocalNetworkSection() {
  const [status, setStatus] = useState<LanStatus | null>(null)
  const [devices, setDevices] = useState<LanDevice[]>([])
  const [port, setPort] = useState<number>(() => savedPort())
  const [busy, setBusy] = useState('')
  // LAN control is instance-admin only; a non-admin gets 403 from the
  // status endpoint, which used to leave "Checking status..." up
  // forever under a red raw-English banner with Start still enabled
  // (sweep 2026-12-29 16:54, second non-admin user). Mirror the
  // Updates page: calm note + controls disabled upfront.
  const [forbidden, setForbidden] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [pair, setPair] = useState<PairToken | null>(null)
  const [pairError, setPairError] = useState('')
  const [selected, setSelected] = useState(0)
  const [https, setHttps] = useState(false)
  const portTouched = useRef(false)
  const httpsTouched = useRef(false)

  const statusRef = useRef<LanStatus | null>(null)
  const applyStatus = useCallback((next: LanStatus): boolean => {
    // Drop stale responses: a slow poll issued before stop/start
    // must never flip the page back to the older state.
    if (isStaleLanStatus(statusRef.current, next)) return false
    statusRef.current = next
    setStatus(next)
    if (next.port && (next.running || !portTouched.current)) {
      setPort(next.port)
      try { localStorage.setItem(PORT_STORAGE_KEY, String(next.port)) } catch { /* ignore */ }
    }
    if (!next.running) setPair(null)
    // Reflect the saved/running encryption choice until the owner
    // flips the toggle themselves.
    if (!httpsTouched.current) setHttps(next.running ? next.https : next.savedHttps)
    return true
  }, [])

  const refreshDevices = useCallback(async (quiet = false) => {
    try {
      setDevices(await listLanDevices())
    } catch (e) {
      if (!quiet) setError(friendlyError(e, t("تعذر قراءة الأجهزة المتصلة")))
    }
  }, [])

  const refresh = useCallback(async (quiet = false) => {
    if (!quiet) setBusy('refresh')
    try {
      const next = await getLanStatus()
      const applied = applyStatus(next)
      setError(null)
      setForbidden(false)
      // Stale poll dropped: act on the newer status already shown.
      const effective = applied ? next : statusRef.current
      if (effective?.running) await refreshDevices(true)
      else if (applied) setDevices([])
    } catch (e) {
      if ((e as { status?: number })?.status === 403) { setForbidden(true); setError(null) }
      else if (!quiet) setError(friendlyError(e, t("تعذر قراءة حالة الشبكة المحلية")))
    } finally {
      if (!quiet) setBusy('')
    }
  }, [applyStatus, refreshDevices])

  useEffect(() => { refresh() }, [refresh])

  // Keep the device list fresh while LAN access is on, so a
  // disconnected device disappears promptly (backend expiry is
  // activity-based; this poll is what makes the removal visible).
  useEffect(() => {
    if (!status?.running) return
    const id = setInterval(() => { refreshDevices(true) }, 5000)
    const slow = setInterval(() => { refresh(true) }, 30000)
    return () => { clearInterval(id); clearInterval(slow) }
  }, [status?.running, refresh, refreshDevices])

  // Transitional states settle fast and truthfully: poll until the
  // backend reports running/stopped instead of guessing locally.
  useEffect(() => {
    if (!status?.starting && !status?.stopping) return
    const id = setInterval(() => { refresh(true) }, 600)
    return () => clearInterval(id)
  }, [status?.starting, status?.stopping, refresh])

  const changePort = (value: string) => {
    portTouched.current = true
    const n = Number(value)
    setPort(Number.isFinite(n) ? n : 0)
    if (Number.isInteger(n) && n >= 1024 && n <= 65535) {
      try { localStorage.setItem(PORT_STORAGE_KEY, String(n)) } catch { /* ignore */ }
    }
  }

  const start = async () => {
    if (!Number.isInteger(port) || port < 1024 || port > 65535) {
      setError(t("أدخل منفذًا صحيحًا بين 1024 و65535."))
      // Mega hunt cycle 7: the error banner renders at the section
      // top, off-screen on phones (top:-220px) while focus stayed on
      // Start. Bring the port field into view and focus it.
      const field = document.getElementById('lan-port')
      try { field?.scrollIntoView({ block: 'center' }) } catch { /* jsdom */ }
      field?.focus()
      return
    }
    setBusy('start')
    setError(null)
    try {
      try { localStorage.setItem(PORT_STORAGE_KEY, String(port)) } catch { /* ignore */ }
      const started = await startLan(port, https)
      applyStatus(started)
      if (started.running) notify('success', t("تم تشغيل الوصول المحلي"))
      await refresh(true)
    } catch (e) {
      if ((e as { status?: number })?.status === 403) { setForbidden(true); setError(null) }
      else setError(friendlyError(e, t("تعذر تشغيل الوصول المحلي. قد يكون المنفذ مستخدمًا من برنامج آخر؛ جرّب منفذًا آخر.")))
    } finally {
      setBusy('')
    }
  }

  const stop = async () => {
    setBusy('stop')
    setError(null)
    try {
      const stoppedStatus = await stopLan()
      applyStatus(stoppedStatus)
      setDevices([])
      if (!stoppedStatus.running && !stoppedStatus.stopping) {
        notify('success', t("تم إيقاف الوصول المحلي"))
      }
      await refresh(true)
    } catch (e) {
      if ((e as { status?: number })?.status === 403) { setForbidden(true); setError(null) }
      else setError(friendlyError(e, t("تعذر إيقاف الوصول المحلي")))
    } finally {
      setBusy('')
    }
  }

  const generatePair = async () => {
    setPairError('')
    setBusy('pair')
    try {
      setPair(await createPairingToken())
      setSelected(0)
    } catch {
      setPairError(t("تعذر إنشاء رمز الربط"))
    } finally {
      setBusy('')
    }
  }

  const copyAddress = async (url: string) => {
    // copyText falls back when navigator.clipboard is absent, which
    // is always the case on the plain-http LAN origin itself.
    if (await copyText(url)) notify('success', t("✓ تم النسخ"))
    else setError(t("تعذر نسخ العنوان"))
  }

  const disconnect = async (device: LanDevice) => {
    if (!window.confirm(t("فصل هذا الجهاز عن الشبكة المحلية؟ سيحتاج إلى تسجيل الدخول أو الربط من جديد."))) return
    setBusy(`disconnect-${device.id}`)
    setError(null)
    try {
      await disconnectLanDevice(device.id)
      setDevices(prev => prev.filter(d => d.id !== device.id))
      notify('success', t("تم فصل الجهاز"))
      await refreshDevices(true)
    } catch (e) {
      setError(friendlyError(e, t("تعذر فصل الجهاز")))
    } finally {
      setBusy('')
    }
  }

  const running = status?.running === true
  const starting = status?.starting === true
  const stopping = status?.stopping === true
  const transitional = starting || stopping
  const effectivePort = status?.port ?? port
  const pairOption = pair?.options[selected]

  return (
    <div className="lan-section">
      <div className="section-header">
        <h2>{t("الشبكة المحلية")}</h2>
      </div>
      <p className="lan-intro muted">
        {t("افتح NEXUS AI من هاتفك أو جهاز آخر على نفس شبكة Wi-Fi. شغّل الوصول المحلي هنا، ثم امسح رمز QR أو اكتب العنوان في متصفح الجهاز الآخر.")}
      </p>

      {error && <div className="error-message" role="alert">{error}</div>}
      {forbidden && (
        <div className="card" role="note" style={{ padding: 20, marginBottom: 16 }}>
          {t("الوصول المحلي متاح لمسؤول النسخة فقط. اطلب من المسؤول تشغيله من حسابه.")}
        </div>
      )}

      <div className="lan-grid">
        <div className="card lan-card">
          <h3>{t("حالة الوصول المحلي")}</h3>
          <p className="lan-status" role="status">
            <span className={`lan-dot ${running ? 'lan-dot-on' : 'lan-dot-off'}`} aria-hidden="true" />
            <strong>
              {forbidden
                ? t("الوصول المحلي متاح لمسؤول النسخة فقط. اطلب من المسؤول تشغيله من حسابه.")
                : status === null
                ? t("جاري التحقق من الحالة...")
                : starting
                  ? t("جاري التشغيل...")
                  : stopping
                    ? t("جاري الإيقاف...")
                    : running
                      ? t("الوصول المحلي يعمل")
                      : t("الوصول المحلي متوقف")}
            </strong>
          </p>

          <div className="form-group">
            <label htmlFor="lan-port">{t("المنفذ (Port)")}</label>
            <input
              id="lan-port"
              type="number"
              min={1024}
              max={65535}
              step={1}
              inputMode="numeric"
              dir="ltr"
              value={port || ''}
              disabled={forbidden || running || transitional || busy === 'start'}
              onChange={e => changePort(e.target.value)}
            />
            <small className="muted">
              {running
                ? t("أوقف الوصول المحلي أولًا لتغيير المنفذ.")
                : t("سيُحفظ المنفذ على هذا الجهاز ويُستخدم في المرة القادمة.")}
            </small>
          </div>

          <div className="form-group">
            <label htmlFor="lan-https">
              <input
                id="lan-https"
                type="checkbox"
                checked={https}
                disabled={forbidden || running || transitional || busy === 'start'}
                onChange={e => { httpsTouched.current = true; setHttps(e.target.checked) }}
              />{' '}
              {t("تشفير HTTPS (شهادة ذاتية التوقيع)")}
            </label>
            <small className="muted">
              {t("فعّل HTTPS لتشفير حركة البيانات على شبكتك المحلية. سيحذّرك المتصفح لأن الشهادة ذاتية التوقيع؛ قارن بصمة الشهادة قبل قبولها.")}
            </small>
            {running && status.https && status.certFingerprint && (
              <small className="muted" dir="ltr">
                {t("بصمة الشهادة (SHA-256)")}: {status.certFingerprint}
              </small>
            )}
          </div>

          <div className="lan-actions">
            {!running && !stopping && (
              <button className="btn btn-primary" onClick={start} disabled={forbidden || busy !== '' || starting}>
                {busy === 'start' || starting ? t("جاري التشغيل...") : t("تشغيل الوصول المحلي")}
              </button>
            )}
            {(running || stopping) && (
              <button className="btn btn-danger" onClick={stop} disabled={forbidden || busy !== '' || stopping}>
                {busy === 'stop' || stopping ? t("جاري الإيقاف...") : t("إيقاف الوصول المحلي")}
              </button>
            )}
            <button className="btn btn-secondary" onClick={() => refresh()} disabled={busy !== ''}>
              {t("تحديث الحالة")}
            </button>
          </div>

          {running && status.https ? (
            <div className="lan-warning" role="note">
              <strong>{t("الاتصال مشفّر عبر HTTPS")}</strong>
              <p>
                {t("فعّل HTTPS لتشفير حركة البيانات على شبكتك المحلية. سيحذّرك المتصفح لأن الشهادة ذاتية التوقيع؛ قارن بصمة الشهادة قبل قبولها.")}
              </p>
            </div>
          ) : (
            <div className="lan-warning" role="note">
              <strong>{t("تحذير: الاتصال عبر HTTP غير مشفّر")}</strong>
              <p>
                {t("حركة البيانات داخل شبكتك المحلية غير مشفّرة (HTTP وليس HTTPS). استخدم الوصول المحلي على شبكة منزلية تثق بها فقط، ولا تشغّله على شبكات عامة أو مشتركة، وأوقفه عندما تنتهي.")}
              </p>
            </div>
          )}
        </div>

        <div className="card lan-card">
          <h3>{t("العنوان ورمز QR")}</h3>
          {!running && (
            <p className="muted">
              {t("شغّل الوصول المحلي أولًا، ثم سيظهر هنا العنوان ورمز QR لربط هاتفك.")}
            </p>
          )}
          {running && status.addresses.length === 0 && (
            <p className="muted" role="status">
              {t("لا توجد عناوين شبكة محلية متاحة حاليًا. تأكد أن الجهاز متصل بشبكة Wi-Fi ثم حدّث الحالة.")}
            </p>
          )}
          {running && status.addresses.length > 0 && (
            <>
              <p className="muted">
                {t("افتح هذا العنوان من الجهاز الآخر وهو على نفس شبكة Wi-Fi:")}
              </p>
              <ul className="lan-addresses">
                {status.addresses.map(address => {
                  const url = addressUrl(address, effectivePort, status.https)
                  return (
                    <li key={address}>
                      <code dir="ltr">{url}</code>
                      <button className="btn btn-secondary" onClick={() => copyAddress(url)}>
                        {t("نسخ العنوان")}
                      </button>
                    </li>
                  )
                })}
              </ul>
            </>
          )}

          <div className="lan-pair">
            <h4>{t("رمز ربط الهاتف")}</h4>
            <p className="muted">
              {t("امسح رمز QR من تطبيق NEXUS على هاتفك وهو على نفس شبكة Wi-Fi. الرمز صالح 5 دقائق ولمرة واحدة.")}
            </p>
            {!pair && (
              <button
                className="btn btn-primary"
                onClick={generatePair}
                disabled={forbidden || !running || (status?.addresses.length ?? 0) === 0 || busy !== ''}
              >
                {t("إنشاء رمز الربط")}
              </button>
            )}
            {pairError && <p role="alert">{pairError}</p>}
            {pair && !pair.lan && (
              <p role="alert">
                {t("الوصول المحلي متوقف حاليًا. شغّله من الأعلى ثم أنشئ رمزًا جديدًا.")}
              </p>
            )}
            {pair && pair.options.length > 1 && (
              <div className="lan-actions">
                {pair.options.map((o, i) => (
                  <button
                    key={o.host}
                    className="btn btn-secondary"
                    onClick={() => setSelected(i)}
                    aria-pressed={i === selected}
                  >
                    <span dir="ltr">{o.host}:{o.port}</span>
                  </button>
                ))}
              </div>
            )}
            {pairOption && (
              <div className="lan-qr">
                <img
                  alt={pairOption.payload}
                  width={280}
                  height={280}
                  src={`data:image/svg+xml;utf8,${encodeURIComponent(pairOption.qr_svg)}`}
                />
                <p dir="ltr">{pairOption.host}:{pairOption.port}</p>
                <button className="btn btn-secondary" onClick={generatePair} disabled={forbidden || busy !== '' || !running || (status?.addresses.length ?? 0) === 0}>
                  {t("إنشاء رمز جديد")}
                </button>
              </div>
            )}
          </div>
        </div>

        <div className="card lan-card lan-card-wide">
          <div className="lan-card-head">
            <h3>{t("الأجهزة المتصلة")}</h3>
            <button
              className="btn btn-secondary"
              onClick={() => refreshDevices()}
              disabled={forbidden || busy !== '' || !running}
            >
              {t("تحديث الأجهزة")}
            </button>
          </div>
          {devices.length === 0 ? (
            <p className="muted" role="status">
              {t("لا توجد أجهزة متصلة بالشبكة المحلية حاليًا.")}
            </p>
          ) : (
            <div className="lan-table-wrap">
              <table className="lan-table">
                <thead>
                  <tr>
                    <th>{t("الجهاز")}</th>
                    <th>{t("عنوان الجهاز")}</th>
                    <th>{t("متصل منذ")}</th>
                    <th>{t("آخر ظهور")}</th>
                    <th>{t("الحالة")}</th>
                    <th aria-label={t("فصل")} />
                  </tr>
                </thead>
                <tbody>
                  {devices.map(device => (
                    <tr key={device.id}>
                      <td>{device.name || t("جهاز بدون اسم")}</td>
                      <td><code dir="ltr">{device.address || '—'}</code></td>
                      <td>{device.connectedAt ? formatDateTime(device.connectedAt) : '—'}</td>
                      <td>{device.lastSeen ? formatDateTime(device.lastSeen) : '—'}</td>
                      <td>
                        {device.current
                          ? <span className="status-badge">{t("هذا الجهاز")}</span>
                          : <span className="status-badge">{t("متصل")}</span>}
                      </td>
                      <td>
                        <button
                          className="btn btn-danger"
                          onClick={() => disconnect(device)}
                          disabled={busy !== ''}
                        >
                          {t("فصل")}
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        <div className="card lan-card lan-card-wide">
          <h3>{t("إرشادات الاتصال وجدار الحماية")}</h3>
          <ul className="lan-guidance">
            <li>{t("تأكد أن الهاتف وهذا الجهاز على نفس شبكة Wi-Fi، وأن الشبكة ليست شبكة ضيوف معزولة (AP isolation).")}</li>
            <li>{t("إذا سألك جدار الحماية، اسمح لـ NEXUS AI بالاتصال على الشبكات الخاصة فقط (Private)، ولا تسمح به على الشبكات العامة.")}</li>
            <li>{t("على ويندوز: الإعدادات ← الخصوصية والأمان ← أمان ويندوز ← جدار الحماية ← السماح لتطبيق عبر جدار الحماية، وفعّل «خاص» فقط.")}</li>
            <li>{t("على لينكس قد تحتاج إلى فتح المنفذ في جدار الحماية، مثال: sudo ufw allow {port}/tcp — استبدل {port} برقم المنفذ أعلاه.", { port: effectivePort })}</li>
            <li>{t("إذا لم يفتح العنوان، جرّب عنوانًا آخر من القائمة أو أعد تشغيل الوصول المحلي.")}</li>
          </ul>
        </div>
      </div>
    </div>
  )
}
