import { useEffect, useRef } from 'react'

/**
 * Modal focus lifecycle for inline dialogs: when `open` turns true,
 * move focus to the dialog's first focusable element; when it turns
 * false (Cancel, Escape, backdrop, or a successful submit unmounting
 * the form), return focus to the element that opened it.
 *
 * Without this the invite / tool-grant / MCP / new-chat dialogs left
 * focus on the covered trigger button while open, and closing them
 * dropped focus to <body>, losing the keyboard user's place
 * (real-use sweep 2026-12-31 07:54; same lifecycle the customize and
 * shortcuts panels already had).
 */
export function useModalFocus(open: boolean) {
  const overlayRef = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!open) return
    const previouslyFocused = document.activeElement as HTMLElement | null
    // Focus synchronously on open; never steal focus that is already
    // inside the dialog (an autoFocus field got there first).
    if (!overlayRef.current?.contains(document.activeElement)) {
      const first = overlayRef.current?.querySelector<HTMLElement>(
        'button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), a[href]',
      )
      first?.focus()
    }
    return () => {
      if (previouslyFocused && document.contains(previouslyFocused)) {
        previouslyFocused.focus()
      }
    }
  }, [open])
  return overlayRef
}
