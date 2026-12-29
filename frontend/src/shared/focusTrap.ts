/**
 * Keep Tab focus inside the topmost aria-modal dialog. Without this,
 * keyboard users tabbing through a modal (employee form, grant form,
 * command palette, …) fall out into the page behind it while the
 * dialog stays open — focus and visuals disagree.
 *
 * Returns true when the event was handled (focus wrapped / pulled
 * back inside), false when natural Tab order should proceed.
 */
const FOCUSABLE =
  'a[href], button:not([disabled]), input:not([disabled]):not([type="hidden"]), ' +
  'select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'

export function trapTabInModal(event: KeyboardEvent): boolean {
  if (event.key !== 'Tab') return false
  const dialogs = Array.from(
    document.querySelectorAll<HTMLElement>('[aria-modal="true"]'),
  ).filter((el) => {
    const style = window.getComputedStyle(el)
    return style.display !== 'none' && style.visibility !== 'hidden'
  })
  const dialog = dialogs[dialogs.length - 1]
  if (!dialog) return false
  const focusables = Array.from(
    dialog.querySelectorAll<HTMLElement>(FOCUSABLE),
  ).filter((el) => {
    const style = window.getComputedStyle(el)
    return style.display !== 'none' && style.visibility !== 'hidden'
  })
  if (focusables.length === 0) {
    event.preventDefault()
    return true
  }
  const first = focusables[0]
  const last = focusables[focusables.length - 1]
  const active = document.activeElement as HTMLElement | null
  const inside = active !== null && dialog.contains(active)
  if (!inside) {
    event.preventDefault()
    ;(event.shiftKey ? last : first).focus()
    return true
  }
  if (event.shiftKey && active === first) {
    event.preventDefault()
    last.focus()
    return true
  }
  if (!event.shiftKey && active === last) {
    event.preventDefault()
    first.focus()
    return true
  }
  return false
}
