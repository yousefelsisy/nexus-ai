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
  const [error, setError] = useState<string | null>(null)
  const [showCreateForm, setShowCreateForm] = useState(false)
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
        setError(friendlyError(err, t("فشل تحميل المزودين")))
        setHasLoaded(true)
      }
    } finally {
      if (seqRef.current === seq) setLoading(false)
    }
  }

  const handleCreateProvider = async () => {
    if (submitting) return
    if (!newProviderName.trim() || !newProviderBaseUrl.trim()) { setError(t("أدخل اسم المزود ورابطه")); return }
    try {
      const u = new URL(newProviderBaseUrl.trim())
      if (u.protocol !== 'http:' && u.protocol !== 'https:') throw new Error('protocol')
    } catch { setError(t("أدخل اسم المزود ورابطه")); return }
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
      setError(friendlyError(err, t("فشل إنشاء المزود")))
    } finally { setSubmitting(false) }
  }

  const handleUpdateProvider = async (id: string) => {
    if (!editName.trim() || !editBaseUrl.trim()) { setError(t("أدخل اسم المزود ورابطه")); return }
    try {
      const u = new URL(editBaseUrl.trim())
      if (u.protocol !== 'http:' && u.protocol !== 'https:') throw new Error('protocol')
    } catch { setError(t("أدخل اسم المزود ورابطه")); return }
    try {
      // Blank secret field = keep the stored secret (never send '').
      const updated = await updateProvider(id, {
        name: editName.trim(),
        base_url: editBaseUrl.trim(),
        ...(editSecret ? { secret: editSecret } : {}),
      })
      setProviders(prev => prev.map(p => p.id === id ? updated : p))
      setEditingId(null)
      setEditSecret('')
      setError(null)
      notify('success', t("تم التنفيذ"))
    } catch (err) {
      setError(friendlyError(err, t("فشل تحديث المزود")))
    }
  }

  const handleDeleteProvider = async (id: string) => {
    if (!window.confirm(t("هل أنت متأكد؟ لا يمكن التراجع عن هذا الإجراء."))) return
    try {
      await deleteProvider(id)
      notify('success', t("تم حذف المزود"))
      setProviders(prev => prev.filter(p => p.id !== id))
      setModelsCache(prev => { const next = { ...prev }; delete next[id]; return next })
    } catch (err) {
      setError(friendlyError(err, t("فشل حذف المزود")))
    }
  }

  const handleProbeProvider = async (id: string) => {
    setProbingId(id)
    try {
      const models = await probeProvider(id)
      setModelsCache(prev => ({ ...prev, [id]: models }))
    } catch (err) {
      setError(friendlyError(err, t("فشل استكشاف المزود")))
    } finally {
      setProbingId(null)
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
        <button className="btn btn-secondary" onClick={() => setShowCreateForm(!showCreateForm)}>
          {showCreateForm ? t("إلغاء") : t("إنشاء مزود جديد")}
        </button>
      </div>

      {error && (
        <div className="error-message error-state" role="alert">
          <span>{error}</span>
          <button type="button" className="btn btn-secondary btn-sm" onClick={loadProviders}>{t("إعادة المحاولة")}</button>
        </div>
      )}

      {showCreateForm && (
        <div className="card">
          <h3>{t("إنشاء مزود خدمة جديد")}</h3>
          <div className="form-group">
            <label htmlFor="provider-name">{t("اسم المزود")}</label>
            <input
              id="provider-name"
              type="text"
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
                  onClick={() => handleProbeProvider(provider.id)}
                  disabled={probingId === provider.id}
                >
                  {probingId === provider.id ? t("جارٍ الفحص...") : t("استكشاف النماذج")}
                </button>
                <button
                  className="btn btn-danger"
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