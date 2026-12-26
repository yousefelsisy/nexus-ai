import { useState, useEffect, useCallback, lazy, Suspense } from 'react'
import './App.css'
import { LoginPage } from './pages/LoginPage'
import { CompaniesSection } from './components/CompaniesSection'
import { PresenceStrip } from './components/PresenceStrip'
// Every section except the first post-login view (Companies) is code-split:
// the initial bundle carries only the shell + login + companies, each other
// section loads on first navigation (all render inside <Suspense> below).
const ProvidersSection = lazy(() => import('./components/ProvidersSection').then(m => ({ default: m.ProvidersSection })))
const EmployeesSection = lazy(() => import('./components/EmployeesSection').then(m => ({ default: m.EmployeesSection })))
const TasksSection = lazy(() => import('./components/TasksSection').then(m => ({ default: m.TasksSection })))
const ApprovalsSection = lazy(() => import('./components/ApprovalsSection').then(m => ({ default: m.ApprovalsSection })))
const BudgetsSection = lazy(() => import('./components/BudgetsSection').then(m => ({ default: m.BudgetsSection })))
const ToolsSection = lazy(() => import('./components/ToolsSection').then(m => ({ default: m.ToolsSection })))
const MemorySection = lazy(() => import('./components/MemorySection').then(m => ({ default: m.MemorySection })))
const TeamSection = lazy(() => import('./components/TeamSection').then(m => ({ default: m.TeamSection })))
const AdminBoardSection = lazy(() => import('./components/AdminBoardSection').then(m => ({ default: m.AdminBoardSection })))
const DashboardSection = lazy(() => import('./components/DashboardSection').then(m => ({ default: m.DashboardSection })))
const LocalNetworkSection = lazy(() => import('./components/LocalNetworkSection').then(m => ({ default: m.LocalNetworkSection })))
const OfficeSection = lazy(() => import('./components/OfficeSection').then(m => ({ default: m.OfficeSection })))
const SkillsSection = lazy(() => import('./components/SkillsSection').then(m => ({ default: m.SkillsSection })))
const BoardsSection = lazy(() => import('./components/BoardsSection').then(m => ({ default: m.BoardsSection })))
const ChatSection = lazy(() => import('./components/ChatSection').then(m => ({ default: m.ChatSection })))
const DepartmentsSection = lazy(() => import('./components/DepartmentsSection').then(m => ({ default: m.DepartmentsSection })))
const Features7Section = lazy(() => import('./components/Features7Section').then(m => ({ default: m.Features7Section })))
const ProjectsSection = lazy(() => import('./components/ProjectsSection').then(m => ({ default: m.ProjectsSection })))
const UpdatesSection = lazy(() => import('./components/UpdatesSection').then(m => ({ default: m.UpdatesSection })))
import { CommandPalette } from './components/CommandPalette'
import { CustomizePanel, InteractiveTour, ShortcutsHelp } from './components/UxChrome'
import { DailyReportPrompt } from './components/UxPanels'
import { ADVANCED_ONLY_VIEWS, ESSENTIAL_NAV, applyOrder, useUiPrefs } from './shared/uxPrefs'
import { requestNewTask } from './shared/newTask'
import { startCompanySync, notificationActionLabel, notificationTitle, notificationView, stashNotificationFocus, type ActionableNotification } from './api/ux'
import { notifyAction } from './components/Toasts'
import { ToastProvider } from './components/Toasts'
import { NotificationsCenter } from './components/Round4'
import { ThemeToggle } from './components/ThemeToggle'
import { ErrorBoundary } from './components/ErrorBoundary'
import { SkeletonCards } from './components/uiStates'
import { adminBoard } from './api/skills'
import { checkForUpdate } from './api/updates'
import { listMembers } from './api/collab'
import { accessTokenExpiresAt, clearTokens, getAccessToken, getCurrentUser, getRefreshToken, logout, refreshSession, UserPublic } from './api/auth'
import { GettingStartedWizard } from './components/GettingStartedWizard'
import { shouldAutoOpenWizard } from './components/gettingStartedState'
import { LanguageSwitcher } from './i18n/LanguageSwitcher'
import { getDirection, getLocale, t } from './i18n'

type View = 'login' | 'dashboard' | 'companies' | 'providers' | 'employees' | 'tasks' | 'approvals' | 'budgets' | 'tools' | 'memory' | 'office' | 'team' | 'departments' | 'boards' | 'chat' | 'skills' | 'adminboard' | 'pair' | 'features7' | 'projects' | 'updates'

interface NavItem {
  id: View
  label: string
  icon: React.ReactNode
  requiresCompany?: boolean
  badge?: string
}

interface NavGroup {
  label: string
  items: NavItem[]
}

const NAV_GROUPS: NavGroup[] = [
  {
    label: "العمل",
    items: [
      { id: 'dashboard', label: "نظرة عامة", icon: <IconOffice />, requiresCompany: true },
      { id: 'companies', label: "الشركات", icon: <IconBuilding /> },
      { id: 'projects', label: "المشاريع", icon: <IconLayout /> },
      { id: 'employees', label: "الموظفون", icon: <IconUsers />, requiresCompany: true },
      { id: 'departments', label: "الأقسام", icon: <IconLayout />, requiresCompany: true },
      { id: 'team', label: "الفريق", icon: <IconUserGroup />, requiresCompany: true },
    ],
  },
  {
    label: "التشغيل",
    items: [
      { id: 'tasks', label: "المهام", icon: <IconTask />, requiresCompany: true },
      { id: 'boards', label: "اللوحات", icon: <IconBoard />, requiresCompany: true },
      { id: 'approvals', label: "الموافقات", icon: <IconApproval />, requiresCompany: true },
      { id: 'adminboard', label: "لوحة الأدمن", icon: <IconAdmin />, requiresCompany: true },
      { id: 'features7', label: "الاجتماعات والنمو", icon: <IconChat />, requiresCompany: true },
    ],
  },
  {
    label: "الموارد",
    items: [
      { id: 'providers', label: "مزودو الخدمة", icon: <IconProvider /> },
      { id: 'tools', label: "الأدوات", icon: <IconTool />, requiresCompany: true },
      { id: 'skills', label: "المهارات وMCP", icon: <IconSkill />, requiresCompany: true },
      { id: 'memory', label: "الذاكرة", icon: <IconMemory />, requiresCompany: true },
      { id: 'budgets', label: "الميزانية", icon: <IconBudget />, requiresCompany: true },
    ],
  },
  {
    label: "التواصل",
    items: [
      { id: 'office', label: "المكتب", icon: <IconOffice />, requiresCompany: true },
      { id: 'chat', label: "المحادثات", icon: <IconChat />, requiresCompany: true },
      { id: 'pair', label: "الشبكة المحلية", icon: <IconLan /> },
      { id: 'updates', label: "التحديثات والنسخ الاحتياطي", icon: <IconAdmin /> },
    ],
  },
]

// SVG Icons (inline, stroke currentColor, 20px)
function IconBuilding({ className = '' }: { className?: string }) {
  return (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" className={className} aria-hidden="true">
      <rect x="3" y="3" width="18" height="18" rx="2" ry="2" />
      <path d="M9 9h6v6H9z" />
      <path d="M3 15h18" />
    </svg>
  )
}

function IconUsers({ className = '' }: { className?: string }) {
  return (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" className={className} aria-hidden="true">
      <path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2" />
      <circle cx="9" cy="7" r="4" />
      <path d="M23 21v-2a4 4 0 0 0-3-3.87" />
      <path d="M16 3.13a4 4 0 0 1 0 7.75" />
    </svg>
  )
}

function IconLayout({ className = '' }: { className?: string }) {
  return (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" className={className} aria-hidden="true">
      <rect x="3" y="3" width="18" height="18" rx="2" ry="2" />
      <path d="M3 9h18" />
      <path d="M9 21V9" />
    </svg>
  )
}

function IconUserGroup({ className = '' }: { className?: string }) {
  return (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" className={className} aria-hidden="true">
      <path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2" />
      <circle cx="9" cy="7" r="4" />
      <path d="M22 21v-2a4 4 0 0 0-3-3.87" />
      <path d="M16 3.13a4 4 0 0 1 0 7.75" />
    </svg>
  )
}

function IconTask({ className = '' }: { className?: string }) {
  return (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" className={className} aria-hidden="true">
      <path d="M9 11l3 3L22 4" />
      <path d="M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11" />
    </svg>
  )
}

function IconBoard({ className = '' }: { className?: string }) {
  return (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" className={className} aria-hidden="true">
      <rect x="3" y="3" width="18" height="18" rx="2" ry="2" />
      <path d="M3 9h18" />
      <path d="M9 21V9" />
    </svg>
  )
}

function IconApproval({ className = '' }: { className?: string }) {
  return (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" className={className} aria-hidden="true">
      <path d="M22 11.08V12a10 10 0 1 1-5.93-9.14" />
      <polyline points="22 4 12 14.01 9 11.01" />
    </svg>
  )
}

function IconAdmin({ className = '' }: { className?: string }) {
  return (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" className={className} aria-hidden="true">
      <circle cx="12" cy="12" r="10" />
      <path d="M12 6v6l4 2" />
    </svg>
  )
}

function IconProvider({ className = '' }: { className?: string }) {
  return (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" className={className} aria-hidden="true">
      <rect x="2" y="3" width="20" height="14" rx="2" ry="2" />
      <path d="M8 21h8" />
      <path d="M12 17v4" />
    </svg>
  )
}

function IconTool({ className = '' }: { className?: string }) {
  return (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" className={className} aria-hidden="true">
      <path d="M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.77-3.77a6 6 0 0 1-7.94 7.94l-6.91 6.91a2.12 2.12 0 0 1-3-3l6.91-6.91a6 6 0 0 1 7.94-7.94l-3.76 3.76z" />
    </svg>
  )
}

function IconSkill({ className = '' }: { className?: string }) {
  return (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" className={className} aria-hidden="true">
      <path d="M12 2L2 7l10 5 10-5-10-5z" />
      <path d="M2 17l10 5 10-5" />
      <path d="M2 12l10 5 10-5" />
    </svg>
  )
}

function IconMemory({ className = '' }: { className?: string }) {
  return (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" className={className} aria-hidden="true">
      <rect x="2" y="3" width="20" height="14" rx="2" ry="2" />
      <path d="M8 21h8" />
      <path d="M12 17v4" />
    </svg>
  )
}

function IconBudget({ className = '' }: { className?: string }) {
  return (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" className={className} aria-hidden="true">
      <line x1="12" y1="1" x2="12" y2="23" />
      <path d="M17 5H9.5a3.5 3.5 0 0 0 0 7h5a3.5 3.5 0 0 1 0 7H6" />
    </svg>
  )
}

function IconOffice({ className = '' }: { className?: string }) {
  return (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" className={className} aria-hidden="true">
      <path d="M3 9l9-7 9 7v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z" />
      <polyline points="9 22 9 12 15 12 15 22" />
    </svg>
  )
}

function IconChat({ className = '' }: { className?: string }) {
  return (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" className={className} aria-hidden="true">
      <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" />
    </svg>
  )
}

function IconLan({ className = '' }: { className?: string }) {
  return (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" className={className} aria-hidden="true">
      <path d="M5 12.55a11 11 0 0 1 14.08 0" />
      <path d="M8.53 16.11a6 6 0 0 1 6.95 0" />
      <circle cx="12" cy="19.5" r="1" fill="currentColor" />
    </svg>
  )
}

function App() {
  const [view, setView] = useState<View>('login')
  const [user, setUser] = useState<UserPublic | null>(null)
  const [selectedCompany, setSelectedCompany] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [healthStatus, setHealthStatus] = useState<'connected' | 'disconnected' | 'checking'>('checking')
  const [lastHealthCheck, setLastHealthCheck] = useState<Date | null>(null)
  const [adminCount, setAdminCount] = useState(0)
  const [updateVersion, setUpdateVersion] = useState<string | null>(null)
  const [myRole, setMyRole] = useState('viewer')
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false)
  const [paletteOpen, setPaletteOpen] = useState(false)
  const [customizeOpen, setCustomizeOpen] = useState(false)
  const [shortcutsOpen, setShortcutsOpen] = useState(false)
  const [tourOpen, setTourOpen] = useState(false)
  const [prefs, setPrefs] = useUiPrefs(user?.id)
  const [wizardOpen, setWizardOpen] = useState(false)
  const [wizardInitialStep, setWizardInitialStep] = useState<number | undefined>(undefined)
  const [collapsedGroups, setCollapsedGroups] = useState<Record<string, boolean>>(() => { try { return JSON.parse(localStorage.getItem('collapsedNavGroups') || '{}') } catch { return {} } })

  // Persist sidebar collapsed state
  useEffect(() => {
    const stored = localStorage.getItem('sidebarCollapsed')
    if (stored !== null) {
      setSidebarCollapsed(JSON.parse(stored))
    }
  }, [])

  const toggleSidebar = useCallback(() => {
    const newValue = !sidebarCollapsed
    setSidebarCollapsed(newValue)
    localStorage.setItem('sidebarCollapsed', JSON.stringify(newValue))
  }, [sidebarCollapsed])

  useEffect(() => {
    checkAuth()
  }, [])

  // Browser back/forward: each section is a history entry, so Back returns
  // to the previous section instead of leaving the app on a blank page.
  useEffect(() => {
    if (view === 'login') return
    if (history.state?.nexusView !== view) {
      history.pushState({ nexusView: view }, '', `#${view}`)
    }
  }, [view])
  useEffect(() => {
    const onPop = (e: PopStateEvent) => {
      const v = e.state?.nexusView as View | undefined
      if (v && v !== 'login') setView(v)
    }
    window.addEventListener('popstate', onPop)
    return () => window.removeEventListener('popstate', onPop)
  }, [])

  // Health check polling every 15 seconds
  useEffect(() => {
    const checkHealth = async () => {
      try {
        const response = await fetch(`${import.meta.env.VITE_API_BASE ?? ''}/health`)
        if (response.ok) {
          setHealthStatus('connected')
        } else {
          setHealthStatus('disconnected')
        }
      } catch {
        setHealthStatus('disconnected')
      }
      setLastHealthCheck(new Date())
    }

    checkHealth()
    const interval = setInterval(checkHealth, 15000)
    return () => clearInterval(interval)
  }, [])

  // Real company role (owner/admin/member/viewer) from membership, not user.
  useEffect(() => {
    const cid = selectedCompany || JSON.parse(localStorage.getItem('selectedCompany') || 'null')
    if (!user || !cid) { setMyRole('viewer'); return }
    listMembers(cid).then(r => setMyRole(r.my_role || 'viewer')).catch(() => setMyRole('viewer'))
  }, [user, selectedCompany, view])

  // Keep the session alive across the 30-minute access-token expiry:
  // rotate the refresh token shortly before it lapses (remember-me
  // and session-only alike; the server cap still ends the session).
  useEffect(() => {
    if (!user) return
    const tick = async () => {
      const expiresAt = accessTokenExpiresAt()
      if (expiresAt !== null && expiresAt - Date.now() < 120_000 && getRefreshToken()) {
        const ok = await refreshSession()
        if (!ok && accessTokenExpiresAt() !== null && (accessTokenExpiresAt() as number) <= Date.now()) {
          setUser(null)
          setView('login')
        }
      }
    }
    const interval = setInterval(tick, 60_000)
    return () => clearInterval(interval)
  }, [user])

  // Device sync (feature 14): one SSE subscription per selected
  // company (polling fallback inside startCompanySync). Pages are
  // broadcast to the work-status strip / notifications center; a
  // genuinely new notification also gets an actionable toast.
  const syncCompanyId = selectedCompany || (() => {
    try { return JSON.parse(localStorage.getItem('selectedCompany') || 'null') } catch { return null }
  })()
  useEffect(() => {
    if (!user || !syncCompanyId) return
    const seen = new Set<string>()
    const stop = startCompanySync(syncCompanyId, user.id, ({ page, snapshot }) => {
      for (const event of page.events) {
        if (event.type !== 'notification.created') continue
        if (snapshot || seen.has(event.entity_id)) { seen.add(event.entity_id); continue }
        seen.add(event.entity_id)
        const n = event.data as unknown as ActionableNotification
        const view = notificationView(n)
        if (view) {
          notifyAction(notificationTitle(n), notificationActionLabel(n), () => {
            stashNotificationFocus(n)
            setView(view as View)
          }, 'info', 10000)
        }
      }
    })
    return stop
  }, [user, syncCompanyId])

  useEffect(() => {
    if (!user) return
    // Check GitHub releases once on open; silent when up to date/offline.
    checkForUpdate().then(r => {
      if (r.update_available) setUpdateVersion(r.latest_version)
    }).catch(() => {})
  }, [user])

  useEffect(() => {
    if (!user) return
    const load = () => adminBoard().then(r => setAdminCount(r.count)).catch(() => {})
    load()
    const i = setInterval(load, 30000)
    return () => clearInterval(i)
  }, [user, view])

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null
      const typing = !!target && (target.tagName === 'INPUT' || target.tagName === 'TEXTAREA' || target.tagName === 'SELECT' || target.isContentEditable)
      // While any overlay is open, navigation shortcuts must not act
      // on the page behind it (and '?' must not stack a second modal).
      const overlayOpen = paletteOpen || customizeOpen || shortcutsOpen || tourOpen || wizardOpen
        || !!document.querySelector('.modal-overlay, .drawer-overlay')
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
        if (!overlayOpen || paletteOpen) { e.preventDefault(); setPaletteOpen(o => !o) }
        return
      }
      if (typing || overlayOpen) return
      if (e.key === '?' && !e.ctrlKey && !e.metaKey && !e.altKey) { e.preventDefault(); setShortcutsOpen(o => !o); return }
      if (e.altKey && !e.ctrlKey && !e.metaKey) {
        const hasCompany = !!localStorage.getItem('selectedCompany')
        const go = (v: View, needsCompany = true) => {
          if (!needsCompany || hasCompany) { e.preventDefault(); setView(v) }
        }
        switch (e.key.toLowerCase()) {
          case 'n':
            // Only stash the intent when the form can actually open;
            // otherwise it would pop up unexpectedly much later.
            if (hasCompany) { go('tasks'); requestNewTask() }
            break
          case 'd': go('dashboard'); break
          case 't': go('tasks'); break
          case 'a': go('approvals'); break
          case 'c': go('chat'); break
          case 'o': go('office'); break
        }
        if (/^[1-9]$/.test(e.key)) {
          // Numbers follow the sidebar as the user actually sees it:
          // their order, their hidden items, simple-mode filtering.
          const visible = NAV_GROUPS.flatMap(group => applyOrder(
            group.items.filter(item =>
              (ESSENTIAL_NAV.includes(item.id) || !prefs.hiddenNav.includes(item.id)) &&
              (prefs.mode !== 'simple' || !ADVANCED_ONLY_VIEWS.includes(item.id))),
            prefs.sidebarOrder,
          ))
          const item = visible[Number(e.key) - 1]
          // Company-only sections must not open to a blank page when no
          // company is selected yet (same rule as the disabled nav buttons).
          if (item && (!item.requiresCompany || hasCompany)) { e.preventDefault(); setView(item.id) }
        }
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [prefs, paletteOpen, customizeOpen, shortcutsOpen, tourOpen, wizardOpen])

  const checkAuth = async () => {
    try {
      // Session-only logins keep tokens in sessionStorage, remembered
      // ones in localStorage; an expired access token with a live
      // refresh token is renewed inside getCurrentUser().
      if (!getAccessToken() && !getRefreshToken()) {
        setView('login')
        return
      }

      const userData = await getCurrentUser()
      setUser(userData)
      // Honor a #section deep link / reload on the same section instead of
      // always landing on Companies with a mismatched hash.
      const hashView = location.hash.replace('#', '') as View
      const known = NAV_GROUPS.flatMap(g => g.items).some(i => i.id === hashView)
      setView(['pair', 'lan'].includes(new URLSearchParams(location.search).get('view') || '') ? 'pair' : known ? hashView : 'companies')
      // First-open Getting Started wizard (also resumes an unfinished
      // run; ?wizard=1 / ?wizardStep=N reopen it explicitly).
      const params = new URLSearchParams(location.search)
      const stepParam = params.get('wizardStep')
      if (stepParam !== null && /^\d+$/.test(stepParam)) {
        setWizardInitialStep(Number(stepParam))
        setWizardOpen(true)
      } else if (params.has('wizard') || shouldAutoOpenWizard(userData.id)) {
        setWizardInitialStep(undefined)
        setWizardOpen(true)
      }
    } catch (err) {
      clearTokens()
      setView('login')
    } finally {
      setLoading(false)
    }
  }

  const handleLogout = () => {
    logout()
    setUser(null)
    // Close every overlay so the next account does not inherit an
    // open tour/customize/palette from the previous one.
    setWizardOpen(false)
    setCustomizeOpen(false)
    setShortcutsOpen(false)
    setTourOpen(false)
    setPaletteOpen(false)
    setView('login')
  }

  const handleWizardClose = (_result: 'completed' | 'skipped', companyId: string | null) => {
    setWizardOpen(false)
    setWizardInitialStep(undefined)
    if (location.search.includes('wizard')) {
      history.replaceState(history.state, '', location.pathname + location.hash)
    }
    if (companyId) handleCompanySelect(companyId)
    else setView('companies')
  }

  const handleCompanySelect = (companyId: string | null) => {
    setSelectedCompany(companyId)
    if (!companyId) {
      localStorage.removeItem('selectedCompany')
      setView('companies')
    } else {
      const currentCompany = JSON.parse(localStorage.getItem('selectedCompany') || 'null')
      if (currentCompany !== companyId) {
        localStorage.setItem('selectedCompany', JSON.stringify(companyId))
      }
      setView('dashboard')
    }
  }

  if (loading) {
    return (
      <div className="app" lang={getLocale()} dir={getDirection()}>
        <div className="app-content">
          <div className="section-loading">{t("جاري التحميل...")}</div>
        </div>
      </div>
    )
  }

  if (view === 'login') {
    return (
      <LoginPage onLogin={checkAuth} />
    )
  }

  const storedCompanyId = localStorage.getItem('selectedCompany')
  const currentCompanyId = selectedCompany || (storedCompanyId ? JSON.parse(storedCompanyId) : null)

  const formatTime = (date: Date | null) => {
    if (!date) return ''
    return date.toLocaleTimeString(getLocale(), { hour: '2-digit', minute: '2-digit', second: '2-digit' })
  }

  // Flatten nav items for rendering with group context
  const allNavItems = NAV_GROUPS.flatMap(group =>
    group.items.map(item => ({ ...item, groupLabel: group.label }))
  )

  return (
    <ToastProvider>
    <div className={`app ${sidebarCollapsed ? 'sidebar-collapsed' : ''}`} lang={getLocale()} dir={getDirection()}>
      <header className="app-header" role="navigation" aria-label={t("التنقل الرئيسي")}>
        <div className="brand-block">
          <div className="brand-mark" aria-hidden="true">
            <svg width="26" height="26" viewBox="0 0 26 26" fill="none">
              <path d="M5 21V5l16 16V5" stroke="#22d3ee" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round"/>
              <circle cx="5" cy="21" r="2.4" fill="#e9a13b"/><circle cx="21" cy="5" r="2.4" fill="#e9a13b"/>
            </svg>
          </div>
          {!sidebarCollapsed && (
            <>
              <h1 className="app-title">{t("نيكسوس آي")}</h1>
              <p className="app-description">{t("شركاتك الافتراضية وموظفوك، على جهازك")}</p>
            </>
          )}
          <div className="health-pill" style={{
            display: 'inline-flex',
            alignItems: 'center',
            gap: 'var(--spacing-xs)',
            padding: '4px 10px',
            borderRadius: '999px',
            backgroundColor: healthStatus === 'connected' ? 'rgba(34, 211, 238, 0.12)' : 'rgba(239, 68, 68, 0.12)',
            border: healthStatus === 'connected' ? '1px solid rgba(34, 211, 238, 0.3)' : '1px solid rgba(239, 68, 68, 0.3)',
            fontSize: '0.75rem',
            fontWeight: 600,
            color: healthStatus === 'connected' ? '#22d3ee' : '#ef4444',
          }}>
            <span className={healthStatus === 'connected' ? 'status-dot-connected' : 'status-dot-disconnected'} style={{
              display: 'inline-block',
              width: '7px',
              height: '7px',
              borderRadius: '50%',
              backgroundColor: healthStatus === 'connected' ? '#22d3ee' : '#ef4444',
              animation: healthStatus === 'connected' ? 'pulse 2s ease-in-out infinite' : 'none',
            }}></span>
            <span>{healthStatus === 'connected' ? t("متصل") : t("غير متصل")}</span>
          </div>
        </div>

        <button type="button" className="nav_button search-trigger" onClick={() => setPaletteOpen(true)} aria-label={t("بحث شامل")}>
          <span className="nav_icon" aria-hidden="true"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round"><circle cx="11" cy="11" r="7"/><path d="M21 21l-4.3-4.3"/></svg></span>
          {!sidebarCollapsed && <span className="nav_label">{t("بحث شامل")}</span>}
          {!sidebarCollapsed && <kbd className="kbd">Ctrl K</kbd>}
        </button>
        <NotificationsCenter companyId={currentCompanyId} onNavigate={(v) => setView(v as View)} />
        <nav className="nav_tabs" data-tour="nav" aria-label={t("أقسام التطبيق")}>
          {NAV_GROUPS.map((group, groupIndex) => {
            const visibleItems = applyOrder(
              group.items.filter(item =>
                (ESSENTIAL_NAV.includes(item.id) || !prefs.hiddenNav.includes(item.id)) &&
                (prefs.mode !== 'simple' || !ADVANCED_ONLY_VIEWS.includes(item.id))),
              prefs.sidebarOrder,
            )
            if (visibleItems.length === 0) return null
            return (
            <div key={group.label} className={`nav-group ${collapsedGroups[group.label] && !sidebarCollapsed ? 'collapsed' : ''}`}>
              {!sidebarCollapsed && (
                <button type="button" className="nav-group-label nav-group-header" aria-expanded={!collapsedGroups[group.label]}
                  onClick={() => setCollapsedGroups(prev => { const next = { ...prev, [group.label]: !prev[group.label] }; localStorage.setItem('collapsedNavGroups', JSON.stringify(next)); return next })}>
                  <span>{t(group.label)}</span>
                  <svg className="nav-group-chevron" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" aria-hidden="true"><path d="M6 9l6 6 6-6" /></svg>
                </button>
              )}
              <div className="nav-group-items">
              {visibleItems.map(item => {
                const isActive = view === item.id
                const isDisabled = item.requiresCompany && !currentCompanyId
                const showBadge = item.badge || (item.id === 'adminboard' && adminCount > 0)
                return (
                  <button
                    key={item.id}
                    className={`nav_button ${isActive ? 'active' : ''} ${isDisabled ? 'disabled' : ''}`}
                    onClick={() => !isDisabled && setView(item.id)}
                    disabled={isDisabled}
                    title={isDisabled ? t("لا توجد شركات. أنشئ شركة جديدة أولاً.") : sidebarCollapsed ? t(item.label) : undefined}
                    aria-current={isActive ? 'page' : undefined}
                    aria-disabled={isDisabled}
                    style={{ '--icon-color': isActive ? 'var(--amber)' : '#c4d2e2' } as React.CSSProperties}
                  >
                    <span className="nav_icon" aria-hidden="true">{item.icon}</span>
                    {!sidebarCollapsed && <span className="nav_label">{t(item.label)}</span>}
                    {showBadge && !sidebarCollapsed && (
                      <span className={`nav_badge ${item.badge ? 'nav_badge-beta' : ''}`}>
                        {item.badge === 'beta' ? t("تجريبي") : adminCount > 0 ? adminCount : ''}
                      </span>
                    )}
                    {sidebarCollapsed && isActive && <span className="nav_indicator" aria-hidden="true" />}
                  </button>
                )
              })}
              </div>
            </div>
            )
          })}
        </nav>

        <div className="sidebar-tools"><ThemeToggle /><LanguageSwitcher collapsed={sidebarCollapsed} /></div>

        <button
          type="button"
          className="nav_button"
          onClick={() => { setWizardInitialStep(undefined); setWizardOpen(true) }}
          title={sidebarCollapsed ? t("البدء") : undefined}
          aria-label={t("البدء")}
        >
          <span className="nav_icon" aria-hidden="true">
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><circle cx="12" cy="12" r="10" /><path d="M9.1 9a3 3 0 0 1 5.8 1c0 2-3 3-3 3" /><line x1="12" y1="17" x2="12.01" y2="17" /></svg>
          </span>
          {!sidebarCollapsed && <span className="nav_label">{t("البدء")}</span>}
        </button>

        <button type="button" className="nav_button" data-tour="tour"
          onClick={() => setTourOpen(true)}
          title={sidebarCollapsed ? t("جولة تعريفية") : undefined}
          aria-label={t("جولة تعريفية")}>
          <span className="nav_icon" aria-hidden="true">
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><polygon points="6 3 20 12 6 21 6 3" /></svg>
          </span>
          {!sidebarCollapsed && <span className="nav_label">{t("جولة تعريفية")}</span>}
        </button>
        <button type="button" className="nav_button" data-tour="customize"
          onClick={() => setCustomizeOpen(true)}
          title={sidebarCollapsed ? t("تخصيص الواجهة") : undefined}
          aria-label={t("تخصيص الواجهة")}>
          <span className="nav_icon" aria-hidden="true">
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round"><path d="M4 21v-7M4 10V3M12 21v-9M12 8V3M20 21v-5M20 12V3M1 14h6M9 8h6M17 16h6" /></svg>
          </span>
          {!sidebarCollapsed && <span className="nav_label">{t("تخصيص الواجهة")}</span>}
        </button>
        <button type="button" className="nav_button"
          onClick={() => setShortcutsOpen(true)}
          title={sidebarCollapsed ? t("اختصارات لوحة المفاتيح") : undefined}
          aria-label={t("اختصارات لوحة المفاتيح")}>
          <span className="nav_icon" aria-hidden="true">
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round"><rect x="2" y="6" width="20" height="12" rx="2" /><path d="M6 10h.01M10 10h.01M14 10h.01M18 10h.01M7 14h10" /></svg>
          </span>
          {!sidebarCollapsed && <span className="nav_label">{t("اختصارات لوحة المفاتيح")}</span>}
          {!sidebarCollapsed && <kbd className="kbd">?</kbd>}
        </button>

        <button
          className={`btn btn-secondary nav_logout ${sidebarCollapsed ? 'collapsed' : ''}`}
          onClick={handleLogout}
          title={sidebarCollapsed ? t("تسجيل الخروج") : undefined}
          aria-label={sidebarCollapsed ? t("تسجيل الخروج") : t("تسجيل الخروج")}
        >
          <span className="nav_icon" aria-hidden="true">
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
              <path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4" />
              <polyline points="16 17 21 12 16 7" />
              <line x1="21" y1="12" x2="9" y2="12" />
            </svg>
          </span>
          {!sidebarCollapsed && <span>{t("تسجيل الخروج")}</span>}
        </button>

        <button
          className="sidebar_toggle"
          onClick={toggleSidebar}
          aria-label={sidebarCollapsed ? t("توسيع الشريط الجانبي") : t("طي الشريط الجانبي")}
          aria-expanded={!sidebarCollapsed}
        >
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            {sidebarCollapsed ? (
              <path d="M9 18l6-6-6-6" />
            ) : (
              <path d="M15 18l-6-6 6-6" />
            )}
          </svg>
        </button>
      </header>

      <main className="app-content" role="main"><ErrorBoundary key={view}><Suspense fallback={<SkeletonCards count={4} />}>
        {error && (
          <div className="error-message">
            <span>{error}</span>
          </div>
        )}

        {updateVersion && view !== 'updates' && (
          <div className="card" role="status" style={{ padding: '16px 20px', marginBottom: 20, display: 'flex', gap: 16, alignItems: 'center', flexWrap: 'wrap' }}>
            <strong>{t("يوجد تحديث جديد متاح!")} {updateVersion}</strong>
            <button className="btn btn-primary" onClick={() => setView('updates')}>
              {t("عرض خطوات التحديث")}
            </button>
            <button className="btn btn-secondary" onClick={() => setUpdateVersion(null)}>
              {t("لاحقًا")}
            </button>
          </div>
        )}

        {currentCompanyId && view !== 'office' && (
          <PresenceStrip companyId={currentCompanyId} onNavigate={(v) => setView(v as View)} />
        )}
        {currentCompanyId && (
          <DailyReportPrompt companyId={currentCompanyId} userId={user?.id} />
        )}

        {!currentCompanyId && NAV_GROUPS.flatMap(g => g.items).some(i => i.id === view && i.requiresCompany) && (
          <div className="section"><div className="empty-state">
            <p>{t("لا توجد شركات. أنشئ شركة جديدة أولاً.")}</p>
            <button className="btn btn-primary" onClick={() => setView('companies')}>{t("الشركات")}</button>
          </div></div>
        )}

        {view === 'dashboard' && currentCompanyId && (
          <div className="section"><DashboardSection companyId={currentCompanyId} userId={user?.id} onNavigate={(v) => setView(v as View)} /></div>
        )}
        {view === 'companies' && (
          <div className="section">
            <CompaniesSection onSelect={handleCompanySelect} userId={user?.id} />
          </div>
        )}

        {view === 'projects' && (
          <div className="section"><ProjectsSection companyId={currentCompanyId} /></div>
        )}
        {view === 'providers' && (
          <div className="section">
            <ProvidersSection />
          </div>
        )}

        {view === 'employees' && currentCompanyId && (
          <div className="section">
            <EmployeesSection companyId={currentCompanyId} />
          </div>
        )}

        {view === 'tasks' && currentCompanyId && (
          <div className="section">
            <TasksSection companyId={currentCompanyId} userId={user?.id} />
          </div>
        )}

        {view === 'approvals' && currentCompanyId && (
          <div className="section">
            <ApprovalsSection companyId={currentCompanyId} />
          </div>
        )}

        {view === 'budgets' && currentCompanyId && (
          <div className="section">
            <BudgetsSection companyId={currentCompanyId} />
          </div>
        )}

        {view === 'tools' && currentCompanyId && (
          <div className="section">
            <ToolsSection companyId={currentCompanyId} />
          </div>
        )}

        {view === 'memory' && currentCompanyId && (
          <div className="section">
            <MemorySection companyId={currentCompanyId} />
          </div>
        )}

        {view === 'office' && currentCompanyId && (
          <div className="section">
            <OfficeSection companyId={currentCompanyId} />
          </div>
        )}

        {view === 'team' && currentCompanyId && (
          <div className="section">
            <TeamSection companyId={currentCompanyId} />
          </div>
        )}

        {view === 'departments' && currentCompanyId && (
          <div className="section">
            <DepartmentsSection companyId={currentCompanyId} myRole={myRole} />
          </div>
        )}

        {view === 'boards' && currentCompanyId && (
          <div className="section">
            <BoardsSection companyId={currentCompanyId} myRole={myRole} />
          </div>
        )}

        {view === 'chat' && currentCompanyId && (
          <div className="section">
            <ChatSection companyId={currentCompanyId} myRole={myRole} userId={user?.id || ''} />
          </div>
        )}
        {view === 'skills' && currentCompanyId && (
          <div className="section"><SkillsSection companyId={currentCompanyId} /></div>
        )}
        {view === 'pair' && (<div className="section"><LocalNetworkSection /></div>)}
        {view === 'updates' && (<div className="section"><UpdatesSection /></div>)}
        {view === 'adminboard' && currentCompanyId && (
          <div className="section"><AdminBoardSection companyId={currentCompanyId} /></div>
        )}
        {view === 'features7' && currentCompanyId && (
          <div className="section"><Features7Section companyId={currentCompanyId} onCompanyCreated={(id) => handleCompanySelect(id)} /></div>
        )}
      </Suspense></ErrorBoundary></main>

      <CommandPalette open={paletteOpen} onClose={() => setPaletteOpen(false)} companyId={currentCompanyId}
        onNavigate={(v) => setView(v as View)} onSelectCompany={(id) => handleCompanySelect(id)} />
      <footer className="app-footer">
        <p>{t("نيكسوس آي يعمل على جهازك. بياناتك تبقى عندك.")}</p>
      </footer>
      {customizeOpen && (
        <CustomizePanel
          prefs={prefs}
          onChange={setPrefs}
          navItems={NAV_GROUPS.flatMap(g => g.items).map(i => ({ id: i.id, label: t(i.label) }))}
          navGroups={NAV_GROUPS.map(g => ({
            label: t(g.label),
            items: g.items.map(i => ({ id: i.id, label: t(i.label) })),
          }))}
          cards={[
            { id: 'employees', label: t("الموظفون") },
            { id: 'running', label: t("مهام جارية") },
            { id: 'completed', label: t("مهام مكتملة") },
            { id: 'approvals', label: t("موافقات معلقة") },
            { id: 'admin', label: t("يحتاج ردك") },
            { id: 'spent', label: t("المنفق هذا الشهر") },
          ]}
          onClose={() => setCustomizeOpen(false)}
        />
      )}
      {shortcutsOpen && <ShortcutsHelp onClose={() => setShortcutsOpen(false)} />}
      {tourOpen && (
        <InteractiveTour
          userId={user?.id}
          onNavigate={(v) => {
            const item = NAV_GROUPS.flatMap(g => g.items).find(i => i.id === v)
            if (item && (!item.requiresCompany || currentCompanyId)) setView(v as View)
          }}
          onClose={() => setTourOpen(false)}
        />
      )}
      {wizardOpen && (
        <GettingStartedWizard
          userId={user?.id}
          initialStep={wizardInitialStep}
          onClose={handleWizardClose}
        />
      )}
    </div>
    </ToastProvider>
  )
}

export default App