import { useState, useEffect, useRef } from 'react'
import { PasswordInput } from './PasswordInput'
import { notify } from './Toasts'
import { friendlyError } from '../shared/errors'
import {
  listProviders,
  createProvider,
  updateProvider,
  deleteProvider,
  probeProvider,
  ProviderPublic,
  ModelInfo,
} from '../api/providers'
import {t, tDynamic } from '../i18n'

export function ProvidersSection() {
  const [providers, setProviders] = useState<ProviderPublic[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<{ msg: string; retry: boolean } | null>(null)
  const [showCreateForm, setShowCreateForm] = useState(false)
  const createToggleRef = useRef<HTMLButtonElement>(null)
  const closeCreateForm = () => { setShowCreateForm(false); createToggleRef.current?.focus() }
  const [newProviderName, setNewProviderName] = useState('')
  const [newProviderBaseUrl, setNewProviderBaseUrl] = useState('')
  const [newProviderSecret, setNewProviderSecret] = useState('')
  const [probingId, setProbingId] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)
  const [modelsCache, setModelsCache] = useState<Record<string, ModelInfo[]>>({})
  const [hasLoaded, setHasLoaded] = useState(false)
  const seqRef = useRef(0)

  useEffect(() => {
    loadProviders()
  }, [])

  const loadProviders = async () => {
    const seq = ++seqRef.current
    try {
      setLoading(true)
      const data = await listProviders()
      if (seqRef.current !== seq) return
      setProviders(data)
      setError(null)
      setHasLoaded(true)
    } catch (err) {
      if (seqRef.current === seq) {
        setError({ msg: friendlyError(err, t("فشل تحميل المزودين")), retry: true })
        setHasLoaded(true)
      }
    } finally {
      if (seqRef.current === seq) setLoading(false)
    }
  }

  const handleCreateProvider = async () => {
    if (submitting) return
    if (!newProviderName.trim() || !newProviderBaseUrl.trim()) { setError({ msg: t("أدخل اسم المزود ورابطه"), retry: false }); document.getElementById(!newProviderName.trim() ? 'provider-name' : 'provider-url')?.focus(); return }
    // Two providers with the same name are indistinguishable in the
    // employee provider dropdown — block instead of silently creating a twin.
    if (providers.some(p => p.name.trim().toLowerCase() === newProviderName.trim().toLowerCase())) {
      setError({ msg: t("يوجد مزود بنفس الاسم بالفعل. اختر اسمًا مختلفًا."), retry: false })
      document.getElementById('provider-name')?.focus()
      return
    }
    try {
      const u = new URL(newProviderBaseUrl.trim())
      if (u.protocol !== 'http:' && u.protocol !== 'https:') throw new Error('protocol')
    } catch { setError({ msg: t("رابط المزود غير صالح. أدخل رابطًا يبدأ بـ http:// أو https://"), retry: false }); document.getElementById('provider-url')?.focus(); return }
    setSubmitting(true)

    try {
      const provider = await createProvider(newProviderName, newProviderBaseUrl, newProviderSecret)
      notify('success', t("تم ربط المزود"))
      setError(null)
      setProviders(prev => prev.some(p => p.id === provider.id) ? prev : [...prev, provider])
      setNewProviderName('')
      setNewProviderBaseUrl('')
      setNewProviderSecret('')
      setShowCreateForm(false)
    } catch (err) {
      setError({ msg: friendlyError(err, t("فشل إنشاء المزود")), retry: true })
    } finally { setSubmitting(false) }
  }

  const handleUpdateProvider = async (id: string) => {
    if (!editName.trim() || !editBaseUrl.trim()) { setError({ msg: t("أدخل اسم المزود ورابطه"), retry: false }); document.getElementById(!editName.trim() ? `provider-edit-name-${id}` : `provider-edit-url-${id}`)?.focus(); return }
    if (providers.some(p => p.id !== id && p.name.trim().toLowerCase() === editName.trim().toLowerCase())) {
      setError({ msg: t("يوجد مزود بنفس الاسم بالفعل. اختر اسمًا مختلفًا."), retry: false })
      return
    }
    try {
      const u = new URL(editBaseUrl.trim())
      if (u.protocol !== 'http:' && u.protocol !== 'https:') throw new Error('protocol')
    } catch { setError({ msg: t("رابط المزود غير صالح. أدخل رابطًا يبدأ بـ http:// أو https://"), retry: false }); return }
    try {
      // Blank secret field = keep the stored secret (never send '').
      const updated = await updateProvider(id, {
        name: editName.trim(),
        base_url: editBaseUrl.trim(),
        ...(editSecret ? { secret: editSecret } : {}),
      })
      setProviders(prev => prev.map(p => p.id === id ? updated : p))
      setEditingId(null)
      requestAnimationFrame(() => document.querySelector<HTMLElement>(`[data-provider-edit="${id}"]`)?.focus())
      setEditSecret('')
      setError(null)
      notify('success', `${t("المزود")}: ${updated.name}`)
    } catch (err) {
      setError({ msg: friendlyError(err, t("فشل تحديث المزود")), retry: true })
    }
  }

  const handleDeleteProvider = async (id: string) => {
    if (!window.confirm(t("هل أنت متأكد؟ لا يمكن التراجع عن هذا الإجراء."))) return
    try {
      await deleteProvider(id)
      notify('success', t("تم حذف المزود"))
      setProviders(prev => prev.filter(p => p.id !== id))
      requestAnimationFrame(() => {
        const next = document.querySelector<HTMLElement>('[data-provider-delete]')
        if (next) next.focus()
        else createToggleRef.current?.focus()
      })
      setModelsCache(prev => { const next = { ...prev }; delete next[id]; return next })
    } catch (err) {
      setError({ msg: friendlyError(err, t("فشل حذف المزود")), retry: true })
    }
  }

  const handleProbeProvider = async (id: string) => {
    setProbingId(id)
    try {
      const models = await probeProvider(id)
      setModelsCache(prev => ({ ...prev, [id]: models }))
      // The probe endpoint returns models but does not persist a new
      // status, so the card kept saying "Not tested yet" right under
      // the model list (sweep 2026-12-28 18:54). Mark it active
      // locally and persist best-effort via the update endpoint
      // (owner-only there; a non-owner admin still sees the truth
      // for this session).
      setProviders(prev => prev.map(p => p.id === id ? { ...p, status: 'active' } : p))
      updateProvider(id, { status: 'active' }).catch(() => { /* local state already truthful */ })
    } catch (err) {
      setProviders(prev => prev.map(p => p.id === id ? { ...p, status: 'error' } : p))
      updateProvider(id, { status: 'error' }).catch(() => { /* local state already truthful */ })
      setError({ msg: friendlyError(err, t("فشل استكشاف المزود")), retry: true })
    } finally {
      setProbingId(null)
      // Sweep 2026-12-31 05:54: the probe button is disabled while
      // probing, so clicking it dropped focus to <body> and it never
      // came back. Refocus it once re-enabled.
      requestAnimationFrame(() => {
        document.querySelector<HTMLElement>(`[data-provider-probe="${id}"]`)?.focus()
      })
    }
  }

  const [editingId, setEditingId] = useState<string | null>(null)
  const [editName, setEditName] = useState('')
  const [editBaseUrl, setEditBaseUrl] = useState('')
  const [editSecret, setEditSecret] = useState('')

  return (
    <section className="section">
      <div className="section-header">
        <h2>{t("مزودو الخدمة")}</h2>
        <button type="button" ref={createToggleRef} aria-expanded={showCreateForm} className="btn btn-secondary" onClick={() => setShowCreateForm(!showCreateForm)}>
          {showCreateForm ? t("إلغاء") : t("إنشاء مزود جديد")}
        </button>
      </div>

      {error && (
        <div className="error-message error-state" role="alert">
          <span>{error.msg}</span>
          {error.retry && <button type="button" className="btn btn-secondary btn-sm" onClick={loadProviders}>{t("إعادة المحاولة")}</button>}
        </div>
      )}

      {showCreateForm && (
        <div className="card"
          onKeyDown={(e) => { if (e.key === 'Escape') closeCreateForm() }}>
          <h3>{t("إنشاء مزود خدمة جديد")}</h3>
          <div className="form-group">
            <label htmlFor="provider-name">{t("اسم المزود")}</label>
            <input
              id="provider-name"
              type="text"
              autoFocus
              value={newProviderName}
              onChange={(e) => setNewProviderName(e.target.value)}
              placeholder={t("مثال: OpenAI, Azure")}
            />
          </div>
          <div className="form-group">
            <label htmlFor="provider-url">{t("URL الأساسي")}</label>
            <input
              id="provider-url"
              type="url"
              value={newProviderBaseUrl}
              onChange={(e) => setNewProviderBaseUrl(e.target.value)}
              placeholder="https://api.example.com"
            />
          </div>
          <div className="form-group">
            <label htmlFor="provider-secret">{t("المفتاح السري")}</label>
            <PasswordInput
              id="provider-secret"
              autoComplete="off"
              value={newProviderSecret}
              onChange={(e) => setNewProviderSecret(e.target.value)}
              placeholder={t("اختياري للمزودين المحليين مثل Ollama")}
            />
          </div>
          <button className="btn btn-primary" onClick={handleCreateProvider} disabled={submitting}>
            {t("إنشاء")}
          </button>
        </div>
      )}

      {loading && providers.length > 0 && <div className="section-loading" role="status">{t("جاري التحميل...")}</div>}

      {hasLoaded && !loading && !error && providers.length === 0 && (
        <div className="empty-state">
          <p>{t("لا يوجد مزودون مسجلون. أنشئ مزوداً جديداً أولاً.")}</p>
        </div>
      )}

      {providers.length > 0 && (
        <div className="providers-list">
          {providers.map((provider) => (
            <div key={provider.id} className="provider-card">
              <div className="provider-info">
                <h3>{provider.name}</h3>
                <p className="provider-url">{provider.base_url}</p>
                <span className={`status-badge status-${provider.status}`}>{tDynamic(provider.status)}</span>
                {provider.has_secret && <span className="has-secret">{t("محمي")}</span>}
              </div>

              {modelsCache[provider.id] && modelsCache[provider.id].length > 0 && (
                <div className="models-preview">
                  <strong>{t("النماذج المتوفرة:")}</strong>
                  <ul>
                    {modelsCache[provider.id].slice(0, 5).map(m => (
                      <li key={m.id}>{m.display_name}</li>
                    ))}
                    {modelsCache[provider.id].length > 5 && (
                      <li>+ {modelsCache[provider.id].length - 5}{t("نموذج آخر")}</li>
                    )}
                  </ul>
                </div>
              )}

              {editingId === provider.id && (
                <div className="form" style={{ display: 'grid', gap: 12, marginTop: 16 }}>
                  <div className="form-group">
                    <label htmlFor={`provider-edit-name-${provider.id}`}>{t("اسم المزود")}</label>
                    <input id={`provider-edit-name-${provider.id}`} type="text" value={editName}
                      onChange={(e) => setEditName(e.target.value)} />
                  </div>
                  <div className="form-group">
                    <label htmlFor={`provider-edit-url-${provider.id}`}>{t("URL الأساسي")}</label>
                    <input id={`provider-edit-url-${provider.id}`} type="url" dir="ltr" value={editBaseUrl}
                      onChange={(e) => setEditBaseUrl(e.target.value)} />
                  </div>
                  <div className="form-group">
                    <label htmlFor={`provider-edit-secret-${provider.id}`}>{t("المفتاح السري")}</label>
                    <PasswordInput id={`provider-edit-secret-${provider.id}`} autoComplete="off"
                      value={editSecret} onChange={(e) => setEditSecret(e.target.value)} />
                  </div>
                  <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap' }}>
                    <button className="btn btn-primary" onClick={() => handleUpdateProvider(provider.id)}>{t("حفظ")}</button>
                    <button className="btn btn-secondary" onClick={() => { setEditingId(null); setEditSecret('') }}>{t("إلغاء")}</button>
                  </div>
                </div>
              )}
              <div className="provider-actions">
                <button
                  className="btn btn-secondary"
                  data-provider-edit={provider.id}
                  onClick={() => {
                    setEditingId(provider.id)
                    setEditName(provider.name)
                    setEditBaseUrl(provider.base_url)
                    setEditSecret('')
                  }}
                >
                  {t("تعديل")}
                </button>
                <button
                  className="btn btn-secondary"
                  data-provider-probe={provider.id}
                  onClick={() => handleProbeProvider(provider.id)}
                  disabled={probingId === provider.id}
                >
                  {probingId === provider.id ? t("جارٍ الفحص...") : t("استكشاف النماذج")}
                </button>
                <button
                  className="btn btn-danger"
                  data-provider-delete
                  onClick={() => handleDeleteProvider(provider.id)}
                >
                  {t("حذف")}
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </section>
  )
}