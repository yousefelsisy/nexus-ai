import { useState } from 'react'
import { createPairingToken, PairToken } from '../api/pairing'
import { t } from '../i18n'

export function PairPhoneSection() {
  const [data, setData] = useState<PairToken | null>(null)
  const [error, setError] = useState('')
  const [selected, setSelected] = useState(0)
  const generate = async () => {
    setError('')
    try { setData(await createPairingToken()); setSelected(0) }
    catch { setError(t("تعذر إنشاء رمز الربط")) }
  }
  const opt = data?.options[selected]
  return (
    <div className="card" style={{ maxWidth: 560, margin: '0 auto', textAlign: 'center', padding: 32 }}>
      <h2>{t("ربط هاتف")}</h2>
      <p>{t("امسح رمز QR من تطبيق NEXUS على هاتفك وهو على نفس شبكة Wi-Fi. الرمز صالح 5 دقائق ولمرة واحدة.")}</p>
      {!data && <button className="btn btn-primary" onClick={generate}>{t("إنشاء رمز الربط")}</button>}
      {error && <p role="alert">{error}</p>}
      {data && !data.lan && <p role="alert">{t("وضع الشبكة المحلية غير مفعّل. أعد تشغيل التطبيق مع NEXUS_LAN=1 ثم أنشئ رمزًا جديدًا.")}</p>}
      {data && data.options.length > 1 && (
        <div>{data.options.map((o, i) => (
          <button key={o.host} className="btn btn-secondary" onClick={() => setSelected(i)} aria-pressed={i === selected}>{o.host}:{o.port}</button>
        ))}</div>
      )}
      {opt && <>
        <img alt={opt.payload} width={280} height={280} style={{ background: '#fff', padding: 12, borderRadius: 12 }}
          src={`data:image/svg+xml;utf8,${encodeURIComponent(opt.qr_svg)}`} />
        <p dir="ltr">{opt.host}:{opt.port}</p>
        <button className="btn btn-secondary" onClick={generate}>{t("إنشاء رمز جديد")}</button>
      </>}
    </div>
  )
}
