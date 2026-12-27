import { useState, useEffect } from 'react'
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

  useEffect(() => {
    loadProviders()
  }, [])

  const loadProviders = async () => {
    try {
      setLoading(true)
      const data = await listProviders()
      setProviders(data)
      setError(null)
    } catch (err) {
      setError(friendlyError(err, t("فشل تحميل المزودين")))
    } finally {
      setLoading(false)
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
      setProviders([...providers, provider])
      setNewProviderName('')
      setNewProviderBaseUrl('')
      setNewProviderSecret('')
      setShowCreateForm(false)
    } catch (err) {
      setError(friendlyError(err, t("فشل إنشاء المزود")))
    } finally { setSubmitting(false) }
  }

  const handleUpdateProvider = async (id: string) => {
    const provider = providers.find(p => p.id === id)
    if (!provider) return

    try {
      await updateProvider(id, {
        name: newProviderName,
        base_url: newProviderBaseUrl,
        secret: newProviderSecret,
      })
      loadProviders()
      setEditingId(null)
    } catch (err) {
      setError(friendlyError(err, t("فشل تحديث المزود")))
    }
  }

  const handleDeleteProvider = async (id: string) => {
    if (!window.confirm(t("هل أنت متأكد؟ لا يمكن التراجع عن هذا الإجراء."))) return
    try {
      await deleteProvider(id)
      notify('success', t("تم حذف المزود"))
      setProviders(providers.filter(p => p.id !== id))
      delete modelsCache[id]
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

      {error && <div className="error-message">{error}</div>}

      {showCreateForm && (
        <div className="card">
          <h3>{t("إنشاء مزود خدمة جديد")}</h3>
          <div className="form-group">
            <label>{t("اسم المزود")}</label>
            <input
              type="text"
              value={newProviderName}
              onChange={(e) => setNewProviderName(e.target.value)}
              placeholder={t("مثال: OpenAI, Azure")}
            />
          </div>
          <div className="form-group">
            <label>{t("URL الأساسي")}</label>
            <input
              type="url"
              value={newProviderBaseUrl}
              onChange={(e) => setNewProviderBaseUrl(e.target.value)}
              placeholder="https://api.example.com"
            />
          </div>
          <div className="form-group">
            <label>{t("المفتاح السري")}</label>
            <PasswordInput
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

      {loading && <div className="section-loading">{t("جاري التحميل...")}</div>}

      {!loading && providers.length === 0 && (
        <div className="empty-state">
          <p>{t("لا يوجد مزودون مسجلون. أنشئ مزوداً جديداً أولاً.")}</p>
        </div>
      )}

      {!loading && providers.length > 0 && (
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

              <div className="provider-actions">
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