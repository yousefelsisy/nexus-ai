// One theme applier for every surface (login, wizard, top bar) so the
// Electron title-bar overlay always matches the in-app theme.
export type Theme = 'light' | 'dark'

export const THEME_STORAGE_KEY = 'nexus-theme'

export function storedTheme(): Theme {
  try {
    return localStorage.getItem(THEME_STORAGE_KEY) === 'dark' ? 'dark' : 'light'
  } catch {
    return 'light'
  }
}

export function applyTheme(theme: Theme, persist = false) {
  document.documentElement.dataset.theme = theme
  if (persist) {
    try {
      localStorage.setItem(THEME_STORAGE_KEY, theme)
    } catch {
      /* storage unavailable */
    }
  }
  const api = (window as unknown as {
    nexusAPI?: { setTitleBarTheme?: (theme: Theme) => void }
  }).nexusAPI
  try {
    api?.setTitleBarTheme?.(theme)
  } catch {
    /* web build: no desktop title bar */
  }
}
