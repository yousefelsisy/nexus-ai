// Autosave drafts (feature 6): form/chat/task text is kept in
// localStorage per company + user + form, restored on return, and
// cleared on successful submit or explicit discard. Drafts never
// leave the device and never contain secrets (callers must not pass
// password/API-key fields here).
import { useEffect, useRef, useState } from 'react'

const PREFIX = 'nexus-draft-v1'

export function draftKey(
  form: string,
  companyId?: string | null,
  userId?: string | null,
): string {
  return `${PREFIX}:${userId || 'anon'}:${companyId || 'none'}:${form}`
}

export function loadDraft<T>(key: string): T | null {
  try {
    const raw = localStorage.getItem(key)
    if (!raw) return null
    const parsed = JSON.parse(raw) as { value: T; savedAt: string }
    return parsed?.value ?? null
  } catch {
    return null
  }
}

export function saveDraft<T>(key: string, value: T): void {
  try {
    localStorage.setItem(key, JSON.stringify({ value, savedAt: new Date().toISOString() }))
  } catch { /* storage full/unavailable: draft is best-effort */ }
}

export function clearDraft(key: string): void {
  try { localStorage.removeItem(key) } catch { /* ignore */ }
}

export function isEmptyDraft(value: unknown): boolean {
  if (value == null) return true
  if (typeof value === 'string') return value.trim() === ''
  // A lone unchecked checkbox / zero counter is not a draft worth
  // restoring (an all-blank task form used to "restore" forever
  // because `requiresApproval: false` counted as content).
  if (typeof value === 'boolean') return value === false
  if (typeof value === 'number') return value === 0
  if (Array.isArray(value)) return value.length === 0
  if (typeof value === 'object') return Object.values(value).every(isEmptyDraft)
  return false
}

/**
 * useState + autosave. Restores a saved draft on mount and whenever
 * the key changes (switching chat thread/company/user) — synchronously
 * during render, so the previous form's text is never painted into
 * the new form, not even for one frame. Saves are debounced, but the
 * pending value is flushed when the key changes or the component
 * unmounts, so typing then immediately navigating away still keeps
 * the draft. `restored` is true when a non-empty draft was brought
 * back, so the form can tell the user and offer Discard.
 */
export function useDraftState<T>(
  key: string,
  initial: T,
): [T, React.Dispatch<React.SetStateAction<T>>, { restored: boolean; discard: () => void; clear: () => void }] {
  const [value, setValue] = useState<T>(() => loadDraft<T>(key) ?? initial)
  const [restored, setRestored] = useState<boolean>(() => {
    const saved = loadDraft<T>(key)
    return saved != null && !isEmptyDraft(saved)
  })
  const [prevKey, setPrevKey] = useState(key)
  const initialRef = useRef(initial)
  // Latest unsaved value for the current key; flushed on key change /
  // unmount so the 300ms debounce cannot lose the last keystrokes.
  const pendingRef = useRef<{ key: string; value: T } | null>(null)
  const keyRef = useRef(key)
  keyRef.current = key

  const flush = () => {
    const pending = pendingRef.current
    if (!pending) return
    pendingRef.current = null
    if (isEmptyDraft(pending.value)) clearDraft(pending.key)
    else saveDraft(pending.key, pending.value)
  }

  // Key changed (other company/thread/user): flush the old draft under
  // its own key, then load the new one instead of leaking text across.
  if (prevKey !== key) {
    flush()
    setPrevKey(key)
    const saved = loadDraft<T>(key)
    setValue(saved ?? initialRef.current)
    setRestored(saved != null && !isEmptyDraft(saved))
  }

  useEffect(() => {
    pendingRef.current = { key, value }
    const timer = setTimeout(flush, 300)
    return () => clearTimeout(timer)
  }, [key, value])

  // Flush on unmount (navigate away / close the form right after typing).
  useEffect(() => () => flush(), [])

  // Once the user empties a restored draft by hand, the "restored"
  // note (and its Discard button) no longer applies.
  useEffect(() => {
    if (restored && isEmptyDraft(value)) setRestored(false)
  }, [value, restored])

  const discard = () => {
    // A discard captured before a company/thread switch (e.g. an async
    // submit finishing late) must only clear its own key — never wipe
    // the form the user has since moved to.
    clearDraft(key)
    if (pendingRef.current?.key === key) pendingRef.current = null
    if (keyRef.current === key) {
      setValue(initialRef.current)
      setRestored(false)
    }
  }
  const clear = () => {
    clearDraft(key)
    // Cancel any pending debounced save for this key, or it would
    // resurrect the just-cleared draft 300ms later.
    if (pendingRef.current?.key === key) {
      pendingRef.current = { key, value: initialRef.current }
    }
    if (keyRef.current === key) setRestored(false)
  }
  return [value, setValue, { restored, discard, clear }]
}
