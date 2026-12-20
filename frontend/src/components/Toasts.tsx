import { createContext, useCallback, useContext, useEffect, useState, ReactNode } from 'react'

export interface Toast { id: number; kind: 'success' | 'error' | 'info'; message: string }
const Ctx = createContext<(kind: Toast['kind'], message: string) => void>(() => {})
export const useToast = () => useContext(Ctx)
export function notify(kind: Toast['kind'], message: string) {
  window.dispatchEvent(new CustomEvent('nexus-toast', { detail: { kind, message } }))
}

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([])
  const push = useCallback((kind: Toast['kind'], message: string) => {
    const id = Date.now() + Math.random()
    setToasts(prev => [...prev.slice(-4), { id, kind, message }])
    setTimeout(() => setToasts(prev => prev.filter(x => x.id !== id)), 4200)
  }, [])
  useEffect(() => {
    const on = (e: Event) => { const d = (e as CustomEvent).detail; if (d) push(d.kind, d.message) }
    window.addEventListener('nexus-toast', on)
    return () => window.removeEventListener('nexus-toast', on)
  }, [push])
  return (
    <Ctx.Provider value={push}>
      {children}
      <div className="toast-stack" aria-live="polite">
        {toasts.map(x => (
          <div key={x.id} className={`toast toast-${x.kind}`} role={x.kind === 'error' ? 'alert' : 'status'}>
            <span aria-hidden="true">{x.kind === 'success' ? '✓' : x.kind === 'error' ? '!' : 'i'}</span>
            <span>{x.message}</span>
            <button type="button" aria-label="×" onClick={() => setToasts(prev => prev.filter(y => y.id !== x.id))}>×</button>
          </div>
        ))}
      </div>
    </Ctx.Provider>
  )
}
