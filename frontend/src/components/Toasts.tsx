import { createContext, useCallback, useContext, useEffect, useRef, useState, ReactNode } from 'react'
import { t } from '../i18n'

export interface Toast {
  id: number
  kind: 'success' | 'error' | 'info'
  message: string
  /** Optional direct action (Undo, Open, …) rendered as a button. */
  actionLabel?: string
  onAction?: () => void
  durationMs?: number
}
const Ctx = createContext<(kind: Toast['kind'], message: string) => void>(() => {})
export const useToast = () => useContext(Ctx)
export function notify(kind: Toast['kind'], message: string) {
  window.dispatchEvent(new CustomEvent('nexus-toast', { detail: { kind, message } }))
}

/** Toast with a direct action button (feature 3/5: Open / Undo). */
export function notifyAction(
  message: string,
  actionLabel: string,
  onAction: () => void,
  kind: Toast['kind'] = 'info',
  durationMs = 8000,
) {
  window.dispatchEvent(
    new CustomEvent('nexus-toast', { detail: { kind, message, actionLabel, onAction, durationMs } }),
  )
}

/**
 * Undoable delete (feature 5), honest version: the item disappears
 * locally at once, but the API delete is only sent after the undo
 * window closes. Undo therefore truly cancels — nothing was deleted
 * on the server yet. If the delayed delete fails, `onRestore` puts
 * the item back and an error toast says so. Returns a cancel fn.
 */
export function undoableDelete(opts: {
  /** e.g. "Deleted “Launch plan”" — shown with an Undo button. */
  message: string
  commit: () => Promise<void>
  onRestore: () => void
  windowMs?: number
}): () => void {
  let cancelled = false
  const timer = setTimeout(() => {
    if (cancelled) return
    opts.commit().catch(() => {
      opts.onRestore()
      notify('error', t("تعذر الحذف، فأعدنا العنصر كما كان."))
    })
  }, opts.windowMs ?? 8000)
  notifyAction(opts.message, t("تراجع"), () => {
    cancelled = true
    clearTimeout(timer)
    opts.onRestore()
  }, 'info', opts.windowMs ?? 8000)
  return () => { cancelled = true; clearTimeout(timer) }
}

/** Undoable edit: change already saved via API; Undo saves the old
 *  value back through the same API (caller supplies that call). */
export function undoableEdit(message: string, revert: () => Promise<void>): void {
  notifyAction(message, t("تراجع"), () => {
    revert().catch(() => notify('error', t("تعذر التراجع عن التعديل.")))
  }, 'success', 8000)
}

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([])
  const timers = useRef(new Map<number, ReturnType<typeof setTimeout>>())
  const dismiss = useCallback((id: number) => {
    const timer = timers.current.get(id)
    if (timer) clearTimeout(timer)
    timers.current.delete(id)
    setToasts(prev => prev.filter(x => x.id !== id))
  }, [])
  const push = useCallback((toast: Omit<Toast, 'id'>) => {
    const id = Date.now() + Math.random()
    setToasts(prev => {
      // Cap the stack, but never evict an action toast (Undo/Open):
      // its delayed delete would still commit with no way to cancel.
      // Plain toasts are dropped first; action toasts may exceed cap.
      let next = [...prev, { ...toast, id }]
      while (next.length > 5) {
        const idx = next.findIndex(x => !x.actionLabel)
        if (idx === -1) break
        next = next.filter((_, i) => i !== idx)
      }
      return next
    })
    timers.current.set(id, setTimeout(() => dismiss(id), toast.durationMs ?? 4200))
  }, [dismiss])
  useEffect(() => {
    const on = (e: Event) => {
      const d = (e as CustomEvent).detail
      if (d) push(d)
    }
    window.addEventListener('nexus-toast', on)
    return () => window.removeEventListener('nexus-toast', on)
  }, [push])
  return (
    <Ctx.Provider value={(kind, message) => push({ kind, message })}>
      {children}
      <div className="toast-stack" aria-live="polite">
        {toasts.map(x => (
          <div key={x.id} className={`toast toast-${x.kind}`} role={x.kind === 'error' ? 'alert' : 'status'}>
            <span aria-hidden="true">{x.kind === 'success' ? '✓' : x.kind === 'error' ? '!' : 'i'}</span>
            <span className="toast-message">{x.message}</span>
            {x.actionLabel && x.onAction && (
              <button
                type="button"
                className="toast-action"
                onClick={() => { x.onAction?.(); dismiss(x.id) }}
              >
                {x.actionLabel}
              </button>
            )}
            <button type="button" aria-label={t("إغلاق")} onClick={() => dismiss(x.id)}>×</button>
          </div>
        ))}
      </div>
    </Ctx.Provider>
  )
}
