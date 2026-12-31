/**
 * Copy text to the clipboard, with a fallback for insecure contexts.
 * navigator.clipboard only exists on secure origins (https or
 * localhost) — the LAN address this app itself serves over plain
 * http://192.168.x.x has no clipboard API, so a copy button that
 * only calls writeText always fails exactly where it is used most.
 * Returns true when the copy succeeded.
 */
export async function copyText(text: string): Promise<boolean> {
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(text)
      return true
    }
    throw new Error('clipboard API unavailable')
  } catch {
    try {
      const textarea = document.createElement('textarea')
      textarea.value = text
      textarea.style.position = 'fixed'
      textarea.style.opacity = '0'
      document.body.appendChild(textarea)
      textarea.select()
      const ok = document.execCommand('copy')
      document.body.removeChild(textarea)
      return ok
    } catch {
      return false
    }
  }
}
