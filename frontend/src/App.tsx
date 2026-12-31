import { useState, useEffect, useCallback, useRef, lazy, Suspense } from 'react'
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
const SettingsSection = lazy(() => import('./components/SettingsSection').then(m => ({ default: m.SettingsSection })))
import { CommandPalette } from './components/CommandPalette'
import { CustomizePanel, InteractiveTour, ShortcutsHelp } from './components/UxChrome'
import { DailyReportPrompt } from './components/UxPanels'
import { ADVANCED_ONLY_VIEWS, ESSENTIAL_NAV, applyOrder, useUiPrefs } from './shared/uxPrefs'
import { requestNewTask } from './shared/newTask'
import { COUNTS_REFRESH_EVENT } from './shared/countsRefresh'
import { startCompanySync, SYNC_EVENT, notificationActionLabel, notificationTitle, notificationView, stashNotificationFocus, type ActionableNotification } from './api/ux'
import { notifyAction } from './components/Toasts'
import { ToastProvider } from './components/Toasts'
import { NotificationsCenter } from './components/Round4'
import { ErrorBoundary } from './components/ErrorBoundary'
import { SkeletonCards } from './components/uiStates'
import { adminBoard } from './api/skills'
import { listCompanies } from './api/companies'
import { listProjects } from './api/projects'
import { listTasks } from './api/tasks'
import { listEmployees } from './api/employees'
import { ThemeToggle } from './components/ThemeToggle'
import { checkForUpdate } from './api/updates'
import { listMembers } from './api/collab'
import { accessTokenExpiresAt, apiFetch, clearTokens, getAccessToken, getCurrentUser, getRefreshToken, logout, refreshSession, type AuthResponse, type UserPublic } from './api/auth'
import { GettingStartedWizard } from './components/GettingStartedWizard'
import { shouldAutoOpenWizardForAccount } from './components/gettingStartedState'
import { pickInitialCompany, readSelectedCompany, writeSelectedCompany } from './shared/selectedCompany'
import { useViewportProfile } from './shared/viewport'
import { trapTabInModal } from './shared/focusTrap'
import { getDirection, getLocale, t } from './i18n'

type View = 'login' | 'dashboard' | 'companies' | 'providers' | 'employees' | 'tasks' | 'approvals' | 'budgets' | 'tools' | 'memory' | 'office' | 'office2d' | 'office3d' | 'team' | 'departments' | 'boards' | 'chat' | 'skills' | 'adminboard' | 'pair' | 'features7' | 'projects' | 'updates' | 'settings'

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
      { id: 'dashboard', label: "نظرة عامة", icon: <IconGrid />, requiresCompany: true },
      { id: 'companies', label: "الشركات", icon: <IconBuilding /> },
      { id: 'projects', label: "المشاريع", icon: <IconFolder /> },
      { id: 'tasks', label: "المهام", icon: <IconTask />, requiresCompany: true },
      { id: 'boards', label: "اللوحات", icon: <IconBoard />, requiresCompany: true },
      { id: 'approvals', label: "الموافقات", icon: <IconApproval />, requiresCompany: true },
      { id: 'memory', label: "الذاكرة", icon: <IconMemory />, requiresCompany: true },
    ],
  },
  {
    label: "الفريق",
    items: [
      { id: 'employees', label: "الموظفون", icon: <IconUsers />, requiresCompany: true },
      { id: 'departments', label: "الأقسام", icon: <IconLayout />, requiresCompany: true },
      { id: 'team', label: "الفريق", icon: <IconUserGroup />, requiresCompany: true },
      { id: 'features7', label: "الاجتماعات والنمو", icon: <IconCalendar />, requiresCompany: true },
      { id: 'chat', label: "المحادثات", icon: <IconChat />, requiresCompany: true },
      { id: 'adminboard', label: "لوحة الأدمن", icon: <IconAdmin />, requiresCompany: true },
    ],
  },
  {
    label: "المكتب",
    items: [
      { id: 'office2d', label: "مكتب ثنائي الأبعاد", icon: <IconOffice />, requiresCompany: true },
      { id: 'office3d', label: "مكتب ثلاثي الأبعاد", icon: <IconCube />, requiresCompany: true },
    ],
  },
  {
    label: "النظام",
    items: [
      { id: 'skills', label: "المهارات وMCP", icon: <IconSkill />, requiresCompany: true },
      { id: 'providers', label: "مزودو الخدمة", icon: <IconProvider /> },
      { id: 'tools', label: "الأدوات", icon: <IconTool />, requiresCompany: true },
      { id: 'budgets', label: "الميزانية", icon: <IconBudget />, requiresCompany: true },
      { id: 'pair', label: "الشبكة المحلية", icon: <IconLan /> },
      { id: 'updates', label: "التحديثات والنسخ الاحتياطي", icon: <IconRefresh /> },
      { id: 'settings', label: "الإعدادات", icon: <IconSettings /> },
    ],
  },
]

// SVG Icons (inline, stroke currentColor, 20px)
function IconGrid({ className = '' }: { className?: string }) {
  return (<svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" className={className} aria-hidden="true"><rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/></svg>)
}
function IconFolder({ className = '' }: { className?: string }) {
  return (<svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" className={className} aria-hidden="true"><path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/></svg>)
}
function IconCalendar({ className = '' }: { className?: string }) {
  return (<svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" className={className} aria-hidden="true"><rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4"/></svg>)
}
function IconCube({ className = '' }: { className?: string }) {
  return (<svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" className={className} aria-hidden="true"><path d="M12 2.5 21 7v10l-9 4.5L3 17V7z"/><path d="M3 7l9 4.5L21 7M12 11.5V21.5"/></svg>)
}
function IconRefresh({ className = '' }: { className?: string }) {
  return (<svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" className={className} aria-hidden="true"><path d="M21 12a9 9 0 1 1-2.64-6.36M21 3v6h-6"/></svg>)
}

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

function IconSettings({ className = '' }: { className?: string }) {
  return (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" className={className} aria-hidden="true">
      <circle cx="12" cy="12" r="3" />
      <path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z" />
    </svg>
  )
}

/** Browser-tab title for a section, so tabs/history are distinguishable. */
export function sectionDocumentTitle(view: View): string {
  const item = NAV_GROUPS.flatMap(g => g.items).find(i => i.id === view)
  return item ? `${t(item.label)} · NEXUS AI` : 'NEXUS AI'
}

function App() {
  const [view, setView] = useState<View>('login')
  const [user, setUser] = useState<UserPublic | null>(null)
  const [selectedCompany, setSelectedCompany] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [authUnreachable, setAuthUnreachable] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [healthStatus, setHealthStatus] = useState<'connected' | 'disconnected' | 'checking'>('checking')
  const [, setLastHealthCheck] = useState<Date | null>(null)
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
  const [mobileNavOpen, setMobileNavOpen] = useState(false)
  const viewportProfile = useViewportProfile()
  const [appbarHidden, setAppbarHidden] = useState(false)
  const topbarRef = useRef<HTMLDivElement>(null)
  const [companyName, setCompanyName] = useState<string | null>(null)
  const [navCounts, setNavCounts] = useState<Record<string, number>>({})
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

  // Modal focus trap: Tab must cycle inside an open aria-modal
  // dialog instead of escaping into the page behind it.
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => { trapTabInModal(e) }
    document.addEventListener('keydown', onKeyDown, true)
    return () => document.removeEventListener('keydown', onKeyDown, true)
  }, [])

  // Scrolling the page while a number field (budget, port, tokens…)
  // still has focus silently steps its value in the browser; blur
  // it on wheel so a scroll can never change a number unnoticed.
  useEffect(() => {
    const onWheel = () => {
      const el = document.activeElement as HTMLInputElement | null
      if (el && el.tagName === 'INPUT' && el.type === 'number') el.blur()
    }
    document.addEventListener('wheel', onWheel, { passive: true })
    return () => document.removeEventListener('wheel', onWheel)
  }, [])

  // Session expired mid-use (refresh token gone/rejected): return to
  // the login screen instead of a shell that banners 401s forever.
  // Autosaved drafts stay on the device for after re-login.
  useEffect(() => {
    const onExpired = () => {
      void logout()
      setUser(null)
      setSelectedCompany(null)
      setCompanyName(null)
      setWizardOpen(false)
      setCustomizeOpen(false)
      setShortcutsOpen(false)
      setTourOpen(false)
      setPaletteOpen(false)
      setView('login')
    }
    window.addEventListener('nexus-session-expired', onExpired)
    return () => window.removeEventListener('nexus-session-expired', onExpired)
  }, [])

  // Appbar slides up out of the way while scrolling down and slides
  // back down on scroll up (desktop, tablet and phone alike). It
  // always shows near the top and while focus is inside it, so
  // keyboard users never lose the controls they are using.
  useEffect(() => {
    if (view === 'login') { setAppbarHidden(false); return }
    let lastY = window.scrollY
    let ticking = false
    const onScroll = () => {
      if (ticking) return
      ticking = true
      requestAnimationFrame(() => {
        ticking = false
        const y = window.scrollY
        const delta = y - lastY
        if (y < 72) setAppbarHidden(false)
        else if (delta > 6 && !topbarRef.current?.contains(document.activeElement)) {
          setAppbarHidden(true)
        } else if (delta < -6) setAppbarHidden(false)
        if (Math.abs(delta) > 2) lastY = y
      })
    }
    window.addEventListener('scroll', onScroll, { passive: true })
    return () => window.removeEventListener('scroll', onScroll)
  }, [view])
  useEffect(() => { setAppbarHidden(false) }, [view])
  // Mega hunt 2026-12-31 cycle 6: opening the mobile drawer left
  // focus on the Menu button (after the drawer in DOM order), so Tab
  // walked the topbar/page behind the backdrop and never reached the
  // nav. Move focus into the drawer; closing returns it to Menu.
  const drawerWasOpen = useRef(false)
  useEffect(() => {
    if (mobileNavOpen) {
      drawerWasOpen.current = true
      const target = document.querySelector<HTMLElement>(
        '.app-header .nav_button.active:not(:disabled), .app-header .nav_button:not(:disabled)',
      )
      target?.focus()
    } else if (drawerWasOpen.current) {
      drawerWasOpen.current = false
      if (document.activeElement?.closest('.app-header')) {
        document.querySelector<HTMLElement>('.mobile-menu-btn')?.focus()
      }
    }
  }, [mobileNavOpen])
  useEffect(() => { document.title = sectionDocumentTitle(view) }, [view])

  // Browser back/forward: each section is a history entry, so Back returns
  // to the previous section instead of leaving the app on a blank page.
  useEffect(() => {
    if (view === 'login') return
    if (history.state?.nexusView !== view) {
      // A manual hash edit already created a history entry for this
      // exact hash; pushing another one makes Back land on the same
      // section twice. Stamp the existing entry instead.
      if (location.hash === `#${view}`) {
        history.replaceState({ nexusView: view }, '', `#${view}`)
      } else {
        history.pushState({ nexusView: view }, '', `#${view}`)
      }
    }
  }, [view])
  useEffect(() => {
    // Sweep 2026-12-30 12:54: browser Back with the Ctrl+K palette
    // open changed the page behind it and left the palette floating
    // over the new section. History/hash navigation closes overlays.
    const closeOverlays = () => {
      setPaletteOpen(false)
      setCustomizeOpen(false)
      setShortcutsOpen(false)
      setTourOpen(false)
      // Sweep 2026-12-30 17:54: the mobile nav drawer stayed open
      // over the new section after hash/history navigation.
      setMobileNavOpen(false)
    }
    // Mega hunt 2026-12-31 cycle 6: an unknown hash (#nonexistent,
    // #tasks/123) or wrong case (#OFFICE2D) left the URL pointing at
    // a section that is not on screen, and Back kept landing on the
    // dead hash. Normalise: lowercase, drop any /suffix, and rewrite
    // unknown hashes to the section actually shown.
    const parseHash = (): View | null => {
      const raw = location.hash.replace('#', '').split('/')[0].toLowerCase()
      const item = NAV_GROUPS.flatMap(g => g.items).find(i => i.id === raw)
      if (!item || (item.requiresCompany && !selectedCompany)) return null
      if (location.hash !== `#${raw}`) {
        history.replaceState({ nexusView: raw }, '', `#${raw}`)
      }
      return raw as View
    }
    const onPop = (e: PopStateEvent) => {
      closeOverlays()
      const v = (e.state?.nexusView as View | undefined)
        // Entries created by a manual hash edit carry no state; the
        // hash itself names the section.
        ?? parseHash()
      const item = NAV_GROUPS.flatMap(g => g.items).find(i => i.id === v)
      // Sweep 2026-12-29 09:54: Back/Forward (and a hash edit after a
      // failed sign-in) could land a signed-out visitor in the app
      // shell with "Not authenticated" sections. No session, no shell.
      if (user && item && v && v !== 'login' && (!item.requiresCompany || selectedCompany)) {
        setView(v)
      } else if (user && view !== 'login') {
        history.replaceState({ nexusView: view }, '', `#${view}`)
      }
    }
    // Manual hash edit / pasted #section link in the same tab: pushState
    // above does not fire hashchange, so this only catches real edits.
    const onHash = () => {
      closeOverlays()
      if (view === 'login' || !user) return
      const v = parseHash()
      if (v) setView(v)
      else history.replaceState({ nexusView: view }, '', `#${view}`)
    }
    window.addEventListener('popstate', onPop)
    window.addEventListener('hashchange', onHash)
    return () => {
      window.removeEventListener('popstate', onPop)
      window.removeEventListener('hashchange', onHash)
    }
  }, [view, selectedCompany, user])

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
    const cid = selectedCompany || readSelectedCompany(user?.id)
    if (!user || !cid) { setMyRole('viewer'); return }
    let alive = true
    listMembers(cid)
      .then(r => { if (alive) setMyRole(r.my_role || 'viewer') })
      .catch(() => { if (alive) setMyRole('viewer') })
    return () => { alive = false }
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
    // LAN presence heartbeat: keeps this device listed as connected
    // on the host's Local Network page while the app sits open, and
    // lets a disconnected device drop off within the expiry window.
    const heartbeat = () => { apiFetch('/lan/heartbeat', { method: 'POST' }).catch(() => {}) }
    heartbeat()
    const hb = setInterval(heartbeat, 60_000)
    return () => { clearInterval(interval); clearInterval(hb) }
  }, [user])

  // Device sync (feature 14): one SSE subscription per selected
  // company (polling fallback inside startCompanySync). Pages are
  // broadcast to the work-status strip / notifications center; a
  // genuinely new notification also gets an actionable toast.
  const syncCompanyId = selectedCompany || readSelectedCompany(user?.id)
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

  // Sidebar counts + current company name (reference shell). Real
  // figures only; a failed fetch simply leaves that count hidden.
  useEffect(() => {
    if (!user) return
    const cid = selectedCompany || readSelectedCompany(user.id)
    let alive = true
    // Sweep 2026-12-29 10:54: badges only refetched on view/company
    // change, so creating/deleting an employee left the sidebar
    // count stale on the same page. Refetch on sync events and on
    // a slow interval (same pattern as PresenceStrip).
    const load = () => {
    listCompanies().then(cs => {
      if (!alive) return
      const active = cs.filter(c => c.status !== 'archived')
      setNavCounts(prev => ({ ...prev, companies: active.length }))
      // A stored company that no longer exists or was archived/
      // deleted (here or on another device) must not leave every
      // company page fetching a dead id and locked. Re-point the
      // selection at the next active company; only an account with
      // no active company at all ends up unselected.
      const picked = pickInitialCompany(cs, cid, user.default_company_id)
      setCompanyName(active.find(c => c.id === picked)?.name ?? null)
      if (picked !== cid) {
        writeSelectedCompany(user.id, picked)
        setSelectedCompany(picked)
      }
    }).catch(() => { /* keep previous name/counts on refetch error */ })
    if (!cid) {
      // No company selected (e.g. the selected one was just deleted):
      // company-scoped badges must not keep the dead company's counts.
      setNavCounts(prev => ({ ...prev, tasks: 0, employees: 0 }))
    }
    {
      // Projects are not company-scoped in the sidebar: unlinked
      // projects (no company) still count, so fetch them unfiltered
      // (sweep 2026-12-28: badge read 0 with an active unlinked one).
      const jobs: Promise<unknown>[] = [listProjects()]
      if (cid) jobs.push(listTasks(cid), listEmployees(cid))
      Promise.allSettled(jobs)
        .then(([pr, tk, em]) => {
          if (!alive) return
          setNavCounts(prev => ({
            ...prev,
            ...(pr.status === 'fulfilled' && Array.isArray(pr.value) ? { projects: (pr.value as { status: string }[]).filter(x => x.status === 'active' || x.status === 'unfinished').length } : {}),
            ...(tk?.status === 'fulfilled' && Array.isArray(tk.value) ? { tasks: (tk.value as { status: string }[]).filter(x => ['queued', 'running'].includes(x.status)).length } : {}),
            ...(em?.status === 'fulfilled' && Array.isArray(em.value) ? { employees: (em.value as { status: string }[]).filter(x => x.status === 'active').length } : {}),
          }))
        })
    }
    }
    load()
    let debounce: ReturnType<typeof setTimeout> | null = null
    const onSync = () => {
      if (debounce) clearTimeout(debounce)
      debounce = setTimeout(load, 800)
    }
    window.addEventListener(SYNC_EVENT, onSync)
    window.addEventListener(COUNTS_REFRESH_EVENT, onSync)
    const interval = setInterval(load, 15000)
    return () => {
      alive = false
      window.removeEventListener(SYNC_EVENT, onSync)
      window.removeEventListener(COUNTS_REFRESH_EVENT, onSync)
      clearInterval(interval)
      if (debounce) clearTimeout(debounce)
    }
  }, [user, selectedCompany, view])

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null
      const typing = !!target && (target.tagName === 'INPUT' || target.tagName === 'TEXTAREA' || target.tagName === 'SELECT' || target.isContentEditable)
      // While any overlay is open, navigation shortcuts must not act
      // on the page behind it (and '?' must not stack a second modal).
      const overlayOpen = paletteOpen || customizeOpen || shortcutsOpen || tourOpen || wizardOpen
        || !!document.querySelector('.modal-overlay, .nx-modal-overlay, .drawer-overlay, .language-dropdown:not(.is-closing), .notif-panel:not(.is-closing)')
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
        if (!overlayOpen || paletteOpen) { e.preventDefault(); setPaletteOpen(o => !o) }
        return
      }
      // Sweep 2026-12-30 17:54: Escape did not close the mobile nav
      // drawer (every other overlay closes with it). Only when no
      // higher overlay is up — those handle their own Escape.
      if (e.key === 'Escape' && mobileNavOpen && !overlayOpen) {
        e.preventDefault(); setMobileNavOpen(false); return
      }
      if (typing || overlayOpen) return
      if (e.key === '?' && !e.ctrlKey && !e.metaKey && !e.altKey) { e.preventDefault(); setShortcutsOpen(o => !o); return }
      if (e.altKey && !e.ctrlKey && !e.metaKey) {
        const hasCompany = !!(selectedCompany || readSelectedCompany(user?.id))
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
          case 'o': go('office2d'); break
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
  }, [prefs, paletteOpen, customizeOpen, shortcutsOpen, tourOpen, wizardOpen, mobileNavOpen, selectedCompany, user])

  const checkAuth = async (authData?: AuthResponse) => {
    try {
      // Session-only logins keep tokens in sessionStorage, remembered
      // ones in localStorage; an expired access token with a live
      // refresh token is renewed inside getCurrentUser().
      if (!authData && !getAccessToken() && !getRefreshToken()) {
        setView('login')
        return
      }

      // Login/register responses carry the account state (default
      // company + onboarding) alongside the tokens: use it directly
      // so company pages unlock immediately, with no /auth/me or
      // GET /companies round trip gating the first paint. A plain
      // reload goes through /auth/me, which carries the same fields.
      const userData = authData?.user ?? await getCurrentUser()
      setAuthUnreachable(false)
      setUser(userData)
      const stored = readSelectedCompany(userData.id)
      const defaultId = userData.default_company_id ?? authData?.default_company_id ?? null
      // Immediate unlock from the server default (or the remembered
      // pick); the list fetch below only reconciles names/counts and
      // drops a stored pick that was archived/deleted elsewhere.
      const immediate = stored ?? defaultId
      if (immediate) {
        setSelectedCompany(immediate)
        if (userData.default_company?.id === immediate) {
          setCompanyName(userData.default_company.name)
        }
      }
      let companies: Awaited<ReturnType<typeof listCompanies>> | null = null
      try {
        companies = await listCompanies()
      } catch {
        companies = null
      }
      const picked = companies
        ? pickInitialCompany(companies, stored, defaultId)
        : immediate
      if (companies) writeSelectedCompany(userData.id, picked)
      setSelectedCompany(picked)
      setCompanyName(
        companies?.find(c => c.id === picked)?.name
        ?? (userData.default_company?.id === picked ? userData.default_company.name : null),
      )
      // Honor a #section deep link / reload on the same section instead of
      // always landing on Companies with a mismatched hash.
      const hashView = location.hash.replace('#', '') as View
      const known = NAV_GROUPS.flatMap(g => g.items).some(i => i.id === hashView)
      const hashNeedsCompany = NAV_GROUPS.flatMap(g => g.items)
        .some(i => i.id === hashView && i.requiresCompany)
      setView(
        ['pair', 'lan'].includes(new URLSearchParams(location.search).get('view') || '')
          ? 'pair'
          : known && (!hashNeedsCompany || picked)
            ? hashView
            : picked
              ? 'dashboard'
              : 'companies',
      )
      // Getting Started auto-opens iff the server says so for this
      // account (onboarding.should_show): first-ever per account,
      // never for legacy/finished accounts on a new device. Local
      // inference is only a fallback for a backend without the field.
      // ?wizard=1 / ?wizardStep=N reopen it explicitly.
      const params = new URLSearchParams(location.search)
      const stepParam = params.get('wizardStep')
      const serverShouldShow = userData.onboarding
        ? userData.onboarding.should_show
        : authData?.onboarding_should_show
      if (stepParam !== null && /^\d+$/.test(stepParam)) {
        setWizardInitialStep(Number(stepParam))
        setWizardOpen(true)
      } else if (
        params.has('wizard') ||
        serverShouldShow === true ||
        (serverShouldShow === undefined && companies !== null &&
          shouldAutoOpenWizardForAccount(userData.id, companies))
      ) {
        setWizardInitialStep(undefined)
        setWizardOpen(true)
      }
    } catch (err) {
      // A rejected session (401/403) ends the login; a network or
      // server failure must not: reloading while offline used to
      // clear a remembered session permanently. Keep the tokens and
      // offer a retry instead of the login form.
      const status = (err as { status?: number } | null)?.status
      if (status !== undefined && [400, 401, 403].includes(status)) {
        clearTokens()
        setAuthUnreachable(false)
        setView('login')
      } else if (getAccessToken() || getRefreshToken()) {
        setAuthUnreachable(true)
        setView('login')
      } else {
        setAuthUnreachable(false)
        setView('login')
      }
    } finally {
      setLoading(false)
    }
  }

  const handleLogout = () => {
    void logout()
    setUser(null)
    // Per-account selection stays stored for this account's next
    // login; the next account must not inherit it in memory.
    setSelectedCompany(null)
    setCompanyName(null)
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
    else if (!selectedCompany) setView('companies')
    // The wizard is a full page; closing it (Escape/Skip) unmounted
    // the focused control and dropped focus to <body>.
    requestAnimationFrame(() => {
      const h = document.querySelector<HTMLElement>('.app-content h2, main h2, h2')
      if (h) { h.tabIndex = -1; h.focus() }
    })
    // Returning user continuing with current data (companyId null but a
    // company already selected) stays in their workspace view.
  }

  const handleCompanySelect = (companyId: string | null) => {
    setSelectedCompany(companyId)
    writeSelectedCompany(user?.id, companyId)
    setView(companyId ? 'dashboard' : 'companies')
  }

  // Selected company deleted/left from the Companies page: re-point
  // the selection without navigating away from that page.
  const handleSelectedRemoved = (nextId: string | null) => {
    setSelectedCompany(nextId)
    writeSelectedCompany(user?.id, nextId)
    if (!nextId) setCompanyName(null)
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

  if (view === 'login' && authUnreachable) {
    return (
      <div lang={getLocale()} dir={getDirection()} style={{ minHeight: '100vh', display: 'flex', alignItems: 'flex-start', justifyContent: 'center', padding: 'var(--spacing-xl) var(--spacing-md)', boxSizing: 'border-box' }}>
          <div className="card" style={{ width: 'min(480px, 100%)', padding: 'var(--spacing-lg)', display: 'flex', flexDirection: 'column', gap: 'var(--spacing-md)' }}>
            <h1 style={{ margin: 0, fontSize: '1.25rem' }}>NEXUS AI</h1>
            <p style={{ margin: 0 }}>{t("تعذر الاتصال بالخادم. تأكد أنه يعمل ثم أعد المحاولة.")}</p>
            <button
              className="btn btn-primary"
              onClick={() => { setLoading(true); void checkAuth() }}
            >
              {t("إعادة المحاولة")}
            </button>
          </div>
      </div>
    )
  }

  // Signed out always means the login page, whatever the hash or
  // history entry says (sweep 2026-12-29 09:54).
  if (view === 'login' || !user) {
    return (
      <LoginPage onLogin={checkAuth} />
    )
  }

  // Getting Started is a full page of its own, not an overlay on top
  // of the shell.
  if (wizardOpen) {
    return (
      <ToastProvider>
        <GettingStartedWizard
          userId={user?.id}
          onboarding={user?.onboarding ?? null}
          initialStep={wizardInitialStep}
          onClose={handleWizardClose}
        />
      </ToastProvider>
    )
  }

  const currentCompanyId = selectedCompany || readSelectedCompany(user?.id)

  // Flatten nav items for rendering with group context
  const allNavItems = NAV_GROUPS.flatMap(group =>
    group.items.map(item => ({ ...item, groupLabel: group.label }))
  )
  const currentNav = allNavItems.find(i => i.id === view)
    || allNavItems.find(i => i.id === 'office2d')
  const userName = (user?.email || '').split('@')[0] || 'Owner'
  const userInitials = userName.replace(/[^a-zA-Z\u0600-\u06FF ]/g, ' ').trim().split(/\s+/)
    .slice(0, 2).map(w => [...w][0]).join('').toUpperCase() || 'N'
  const companyInitials = (companyName || t("الشركات")).trim().split(/\s+/)
    .slice(0, 2).map(w => [...w][0]).join('').toUpperCase()
  const roleLabel = myRole === 'owner' ? t("مالك") : myRole === 'member' ? t("عضو")
    : myRole === 'viewer' ? t("مشاهد") : myRole
  const navCount = (id: string): number | null => {
    if (id === 'adminboard') return adminCount > 0 ? adminCount : null
    const n = navCounts[id]
    return typeof n === 'number' ? n : null
  }
  const goView = (v: View) => { setView(v); setMobileNavOpen(false) }

  return (
    <ToastProvider>
    <div className={`app ${sidebarCollapsed ? 'sidebar-collapsed' : ''} ${mobileNavOpen ? 'mobile-nav-open' : ''}`} data-viewport={viewportProfile} lang={getLocale()} dir={getDirection()}>
      {mobileNavOpen && (
        <button type="button" className="sidebar-backdrop" aria-label={t("إغلاق")}
          onClick={() => setMobileNavOpen(false)} />
      )}
      <header className="app-header" role="navigation" aria-label={t("التنقل الرئيسي")}>
        <div className="brand-block">
          <div className="brand-mark" aria-hidden="true">N</div>
          {!sidebarCollapsed && (
            <div className="brand-text">
              <h1 className="app-title">NEXUS AI</h1>
            </div>
          )}
          <button type="button"
            className={`sidebar-collapse-btn${sidebarCollapsed ? ' is-collapsed' : ''}`}
            onClick={toggleSidebar}
            aria-label={sidebarCollapsed ? t("توسيع الشريط الجانبي") : t("طي الشريط الجانبي")}
            aria-expanded={!sidebarCollapsed}
            title={sidebarCollapsed ? t("توسيع الشريط الجانبي") : t("طي الشريط الجانبي")}>
            <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
              <path d="M14.5 5.5 8 12l6.5 6.5" />
            </svg>
          </button>
        </div>

        <button type="button" className="company-switcher" onClick={() => goView('companies')}
          aria-label={companyName || t("الشركات")}
          title={companyName || t("الشركات")}>
          <span className="company-avatar" aria-hidden="true">{companyInitials}</span>
          {!sidebarCollapsed && (
            <>
              <span className="company-switcher-text">
                <strong dir="auto">{companyName || t("الشركات")}</strong>
                <small><span className={`health-dot ${healthStatus}`} aria-hidden="true" />{t("مساحة عمل محلية")}</small>
              </span>
            </>
          )}
        </button>

        <nav className="nav_tabs" data-tour="nav" aria-label={t("أقسام التطبيق")}>
          {NAV_GROUPS.map((group) => {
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
                const isActive = view === item.id || (view === 'office' && item.id === 'office2d')
                const isDisabled = item.requiresCompany && !currentCompanyId
                const count = navCount(item.id)
                return (
                  <button
                    key={item.id}
                    className={`nav_button ${isActive ? 'active' : ''} ${isDisabled ? 'disabled' : ''}`}
                    onClick={() => !isDisabled && goView(item.id)}
                    disabled={isDisabled}
                    title={isDisabled ? t("لا توجد شركات. أنشئ شركة جديدة أولاً.") : sidebarCollapsed ? t(item.label) : undefined}
                    aria-label={t(item.label)}
                    aria-current={isActive ? 'page' : undefined}
                    aria-disabled={isDisabled}
                  >
                    <span className="nav_icon" aria-hidden="true">{item.icon}</span>
                    {!sidebarCollapsed && <span className="nav_label">{t(item.label)}</span>}
                    {!sidebarCollapsed && count !== null && (
                      <span className="nav_badge">{count}</span>
                    )}
                  </button>
                )
              })}
              </div>
            </div>
            )
          })}
        </nav>

        <div className="sidebar-footer">
          {!sidebarCollapsed && (
            <div className="local-first-pill" role="status"
              title={healthStatus === 'connected' ? t("متصل") : t("غير متصل")}>
              <span className={`health-dot ${healthStatus}`} aria-hidden="true" />
              <span>{t("المحلي أولًا")} · {healthStatus === 'connected' ? t("متصل") : t("غير متصل")}</span>
            </div>
          )}
          <div className="sidebar-user">
            <span className="user-avatar" aria-hidden="true">{userInitials}</span>
            {!sidebarCollapsed && (
              <span className="sidebar-user-text">
                <strong>{userName}</strong>
                <small>{roleLabel}</small>
              </span>
            )}
            <button
              className="nav_logout"
              onClick={handleLogout}
              title={t("تسجيل الخروج")}
              aria-label={t("تسجيل الخروج")}
            >
              <svg className="nav_logout-icon" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                <path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4" />
                <polyline points="16 17 21 12 16 7" />
                <line x1="21" y1="12" x2="9" y2="12" />
              </svg>
            </button>
          </div>
        </div>
      </header>

      <div className="app-main">
      <div className={`topbar${appbarHidden ? ' appbar-hidden' : ''}`} ref={topbarRef}>
        <button type="button" className="topbar-icon-btn mobile-menu-btn"
          onClick={() => setMobileNavOpen(true)} aria-label={t("القائمة")}
          aria-expanded={mobileNavOpen}>
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true"><path d="M4 6h16M4 12h16M4 18h16" /></svg>
        </button>
        <nav className="breadcrumb" aria-label={t("التنقل الرئيسي")}>
          <span className="breadcrumb-group">{currentNav ? t(currentNav.groupLabel) : ''}</span>
          <span className="breadcrumb-sep" aria-hidden="true">›</span>
          <span className="breadcrumb-current" aria-current="page">{currentNav ? t(currentNav.label) : ''}</span>
        </nav>
        <div className="topbar-actions">
          <button type="button" className="search-trigger" onClick={() => setPaletteOpen(true)} aria-label={t("بحث شامل")}>
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="M21 21l-4.3-4.3"/></svg>
            <span className="search-trigger-label">{t("ابحث عن الموظفين والمشاريع...")}</span>
            <kbd className="kbd">⌘K</kbd>
          </button>
          <ThemeToggle />
          <NotificationsCenter companyId={currentCompanyId} view={view} onNavigate={(v) => setView(v as View)} />
          <span className="user-avatar topbar-avatar" title={user?.email || userName} aria-hidden="true">{userInitials}</span>
        </div>
      </div>
      {currentCompanyId && (
        <PresenceStrip companyId={currentCompanyId} onNavigate={(v) => setView(v as View)} />
      )}
      <main className="app-content" role="main"><div key={view} className="page-transition"><ErrorBoundary key={view}><Suspense fallback={<SkeletonCards count={4} />}>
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
            <CompaniesSection onSelect={handleCompanySelect} userId={user?.id} selectedCompanyId={currentCompanyId} onSelectedRemoved={handleSelectedRemoved} onRenamed={(id, name) => { if (id === currentCompanyId) setCompanyName(name) }} />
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

        {(view === 'office' || view === 'office2d' || view === 'office3d') && currentCompanyId && (
          <div className="section">
            <OfficeSection key="office" companyId={currentCompanyId}
              initialViewMode={view === 'office3d' ? '3d' : '2d'}
              onViewModeChange={(m) => setView(m === '3d' ? 'office3d' : 'office2d')} />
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
        {view === 'settings' && (
          <div className="section"><SettingsSection
            onCustomize={() => setCustomizeOpen(true)}
            onGettingStarted={() => { setWizardInitialStep(undefined); setWizardOpen(true) }}
            onTour={() => setTourOpen(true)}
            onShortcuts={() => setShortcutsOpen(true)}
          /></div>
        )}
        {view === 'adminboard' && currentCompanyId && (
          <div className="section"><AdminBoardSection companyId={currentCompanyId} /></div>
        )}
        {view === 'features7' && currentCompanyId && (
          <div className="section"><Features7Section companyId={currentCompanyId} onCompanyCreated={(id) => handleCompanySelect(id)} /></div>
        )}
      </Suspense></ErrorBoundary></div></main>

      <footer className="app-footer">
        <p>{t("نيكسوس آي يعمل على جهازك. بياناتك تبقى عندك.")}</p>
      </footer>
      </div>
      <CommandPalette open={paletteOpen} onClose={() => setPaletteOpen(false)} companyId={currentCompanyId}
        onNavigate={(v) => setView(v as View)} onSelectCompany={(id) => handleCompanySelect(id)} />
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
            { id: 'employees', label: t("موظفون نشطون") },
            { id: 'projects', label: t("مشاريع جارية") },
            { id: 'running', label: t("مهام جارية") },
            { id: 'completed', label: t("مهام اكتملت اليوم") },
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
            const item = NAV_GROUPS.flatMap(g => g.items).find(i => i.id === v || (v === 'office' && i.id === 'office2d'))
            if (item && (!item.requiresCompany || currentCompanyId)) setView(v as View)
          }}
          onClose={() => setTourOpen(false)}
        />
      )}
    </div>
    </ToastProvider>
  )
}

export default App