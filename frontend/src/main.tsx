import React from 'react'
import ReactDOM from 'react-dom/client'
import App from './App'
import './index.css'
import { initI18n } from './i18n'
import { applyTheme, storedTheme } from './shared/theme'

// Apply the saved theme before first paint so the login screen (which has
// no sidebar ThemeToggle mounted yet) matches the user's choice.
if ((window as unknown as { nexusAPI?: unknown }).nexusAPI) {
  document.documentElement.classList.add('desktop-shell')
}
applyTheme(storedTheme())

initI18n().finally(() => {
  ReactDOM.createRoot(document.getElementById('root') as HTMLElement).render(
    <React.StrictMode>
      <App />
    </React.StrictMode>,
  )
})

// PWA: register the service worker (offline shell + Web Push) in production
// builds only, so Vite dev/HMR is never served stale from a cache.
if (import.meta.env.PROD && 'serviceWorker' in navigator) {
  window.addEventListener('load', () => {
    navigator.serviceWorker.register('/sw.js').catch(() => { /* PWA is optional */ })
  })
}
