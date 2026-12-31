import { describe, it, expect, vi, afterEach, beforeEach } from 'vitest'
import { render, screen, cleanup, fireEvent, act, waitFor } from '@testing-library/react'
import {
  notificationBody, notificationNeeded, notificationTitle, notificationView,
  startCompanySync, type ActionableNotification,
} from '../api/ux'
import * as uxApi from '../api/ux'
import { draftKey, loadDraft, saveDraft, clearDraft, useDraftState } from '../shared/drafts'
import { applyOrder, moveId, loadPrefs, savePrefs, DEFAULT_PREFS } from '../shared/uxPrefs'
import { ToastProvider, notify, undoableDelete } from './Toasts'
import { DailyReportButton, DailyReportPrompt, UsagePanel, PlanPreviewView, localizePlanText } from './UxPanels'
import { CustomizePanel, InteractiveTour, ShortcutsHelp, moveWithinGroup } from './UxChrome'
import { NotificationsCenter } from './Round4'

vi.mock('../api/ux', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../api/ux')>()
  return {
    ...actual,
    getDailyReport: vi.fn(),
    getUsage: vi.fn(),
    listActionableNotifications: vi.fn(),
    markNotificationReadUx: vi.fn().mockResolvedValue({}),
    markAllNotificationsRead: vi.fn().mockResolvedValue({}),
    deleteNotification: vi.fn().mockResolvedValue({ deleted: 1 }),
    clearNotifications: vi.fn().mockResolvedValue({ deleted: 1 }),
  }
})
vi.mock('../api/skills', () => ({ adminBoard: vi.fn().mockResolvedValue({ count: 0, items: [] }) }))

const mockDaily = vi.mocked(uxApi.getDailyReport)
const mockUsage = vi.mocked(uxApi.getUsage)
const mockNotifs = vi.mocked(uxApi.listActionableNotifications)

afterEach(() => { cleanup(); vi.clearAllMocks(); localStorage.clear(); sessionStorage.clear() })
beforeEach(() => { localStorage.clear() })

const approvalNotif: ActionableNotification = {
  id: 'n1', company_id: 'c1', user_id: 'u1', kind: 'approval_needed',
  title: 'Approval needed', body: 'Budget approval for Launch',
  is_read: false, related_type: 'approval', related_id: 'a1',
  data: { task_id: 't1' },
  action: { type: 'open_approval', label: 'Review approval', route: 'approvals', params: { approval_id: 'a1', task_id: 't1' } },
  created_at: new Date().toISOString(), updated_at: new Date().toISOString(),
}

describe('actionable notifications (3)', () => {
  it('maps backend routes to app views and explains what is needed', () => {
    expect(notificationView(approvalNotif)).toBe('approvals')
    expect(notificationView({ ...approvalNotif, action: { type: 'open_task', label: 'Open task', route: 'tasks' } })).toBe('tasks')
    expect(notificationView({ ...approvalNotif, action: { type: 'open_devices', label: 'Review devices', route: 'lan_devices' } })).toBe('pair')
    expect(notificationView({ ...approvalNotif, action: null })).toBeNull()
    expect(notificationNeeded(approvalNotif)).toContain('المطلوب منك')
    expect(notificationNeeded({ ...approvalNotif, kind: 'info', action: null })).toBeNull()
  })

  it('renders what/needed/direct button and navigates with focus params', async () => {
    mockNotifs.mockResolvedValue({ notifications: [approvalNotif], unread_count: 1 })
    const onNavigate = vi.fn()
    render(<NotificationsCenter companyId="c1" onNavigate={onNavigate} />)
    fireEvent.click(screen.getByRole('button', { name: /الإشعارات/ }))
    // Backend English title is localized, not rendered raw.
    expect(await screen.findByText('موافقة يدوية مطلوبة')).toBeTruthy()
    expect(screen.queryByText('Approval needed')).toBeNull()
    expect(screen.getByText(/المطلوب منك/)).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'مراجعة طلب الموافقة' }))
    expect(onNavigate).toHaveBeenCalledWith('approvals')
    expect(JSON.parse(sessionStorage.getItem('nexus-focus') || '{}').approval_id).toBe('a1')
  })

  it('deletes a single notification and clears all, with panel animation classes', async () => {
    const second = { ...approvalNotif, id: 'n2', is_read: true }
    mockNotifs.mockResolvedValue({ notifications: [approvalNotif, second], unread_count: 1 })
    const { container } = render(<NotificationsCenter companyId="c1" onNavigate={vi.fn()} />)
    fireEvent.click(screen.getByRole('button', { name: /الإشعارات/ }))
    const panel = await screen.findByRole('dialog', { name: 'الإشعارات' })
    expect(panel.className).toContain('is-opening')
    const deleteButtons = screen.getAllByRole('button', { name: /حذف الإشعار/ })
    expect(deleteButtons).toHaveLength(2)
    fireEvent.click(deleteButtons[0])
    await waitFor(() => expect(uxApi.deleteNotification).toHaveBeenCalledWith('c1', 'n1'))
    await waitFor(() => expect(screen.getAllByRole('button', { name: /حذف الإشعار/ })).toHaveLength(1))
    fireEvent.click(screen.getByRole('button', { name: 'مسح كل الإشعارات' }))
    await waitFor(() => expect(uxApi.clearNotifications).toHaveBeenCalledWith('c1'))
    await waitFor(() => expect(screen.getByText('لا إشعارات جديدة')).toBeTruthy())
    // Close animates before unmounting.
    fireEvent.click(screen.getByRole('button', { name: 'إغلاق' }))
    expect(container.querySelector('.notif-panel')?.className).toContain('is-closing')
  })

  // Mega hunt cycle 8: Escape from inside the panel dropped focus to BODY.
  it('Escape returns focus to the bell', async () => {
    mockNotifs.mockResolvedValue({ notifications: [approvalNotif], unread_count: 1 })
    render(<NotificationsCenter companyId="c1" onNavigate={vi.fn()} />)
    const bell = screen.getByRole('button', { name: /الإشعارات/ })
    fireEvent.click(bell)
    const close = await screen.findByRole('button', { name: 'إغلاق' })
    close.focus()
    fireEvent.keyDown(document, { key: 'Escape' })
    await waitFor(() => expect(document.activeElement).toBe(bell))
  })

  it('closes the panel when the app view changes (hash/shortcut navigation)', async () => {
    mockNotifs.mockResolvedValue({ notifications: [approvalNotif], unread_count: 1 })
    const { rerender } = render(
      <NotificationsCenter companyId="c1" view="dashboard" onNavigate={vi.fn()} />,
    )
    fireEvent.click(screen.getByRole('button', { name: /الإشعارات/ }))
    expect(await screen.findByRole('dialog', { name: 'الإشعارات' })).toBeTruthy()
    rerender(<NotificationsCenter companyId="c1" view="tasks" onNavigate={vi.fn()} />)
    await waitFor(() =>
      expect(screen.queryByRole('dialog', { name: 'الإشعارات' })).toBeNull())
  })
})

describe('autosave drafts (6)', () => {
  it('keys drafts per company and user and round-trips', () => {
    const k1 = draftKey('task-create', 'c1', 'u1')
    const k2 = draftKey('task-create', 'c2', 'u1')
    expect(k1).not.toBe(k2)
    saveDraft(k1, { title: 'Hello' })
    expect(loadDraft(k1)).toEqual({ title: 'Hello' })
    expect(loadDraft(k2)).toBeNull()
    clearDraft(k1)
    expect(loadDraft(k1)).toBeNull()
  })

  it('restores a saved draft and reports it', async () => {
    vi.useFakeTimers()
    const key = draftKey('chat-x', 'c1', 'u1')
    saveDraft(key, 'draft text')
    function Probe() {
      const [value, setValue, meta] = useDraftState(key, '')
      return (
        <div>
          <span>{value}</span>
          <span>{meta.restored ? 'restored' : 'fresh'}</span>
          <button onClick={() => setValue('changed')}>change</button>
          <button onClick={meta.discard}>discard</button>
        </div>
      )
    }
    render(<Probe />)
    expect(screen.getByText('draft text')).toBeTruthy()
    expect(screen.getByText('restored')).toBeTruthy()
    fireEvent.click(screen.getByText('change'))
    act(() => { vi.advanceTimersByTime(400) })
    expect(loadDraft(key)).toBe('changed')
    fireEvent.click(screen.getByText('discard'))
    expect(loadDraft(key)).toBeNull()
    vi.useRealTimers()
  })
})

describe('undo (5)', () => {
  it('delayed delete: undo cancels before the API call, expiry commits', async () => {
    vi.useFakeTimers()
    const commit = vi.fn().mockResolvedValue(undefined)
    const restore = vi.fn()
    render(<ToastProvider><div /></ToastProvider>)
    act(() => { undoableDelete({ message: 'Deleted X', commit, onRestore: restore, windowMs: 5000 }) })
    expect(screen.getByText('Deleted X')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'تراجع' }))
    expect(restore).toHaveBeenCalledTimes(1)
    act(() => { vi.advanceTimersByTime(6000) })
    expect(commit).not.toHaveBeenCalled()

    act(() => { undoableDelete({ message: 'Deleted Y', commit, onRestore: restore, windowMs: 5000 }) })
    act(() => { vi.advanceTimersByTime(6000) })
    expect(commit).toHaveBeenCalledTimes(1)
    vi.useRealTimers()
  })

  it('failed delayed delete restores the item', async () => {
    vi.useFakeTimers()
    const commit = vi.fn().mockRejectedValue(new Error('nope'))
    const restore = vi.fn()
    render(<ToastProvider><div /></ToastProvider>)
    act(() => { undoableDelete({ message: 'Deleted Z', commit, onRestore: restore, windowMs: 1000 }) })
    await act(async () => { vi.advanceTimersByTime(2000) })
    expect(restore).toHaveBeenCalled()
    vi.useRealTimers()
  })
})

describe('ui prefs: simple/advanced + customization (9, 15)', () => {
  it('orders, moves and persists prefs per user', () => {
    const items = [{ id: 'a' }, { id: 'b' }, { id: 'c' }]
    expect(applyOrder(items, ['c', 'a']).map(i => i.id)).toEqual(['c', 'a', 'b'])
    expect(moveId([], ['a', 'b', 'c'], 'a', 1)).toEqual(['b', 'a', 'c'])
    savePrefs({ ...DEFAULT_PREFS, mode: 'simple', accent: '#22d3ee', fontScale: 1.1 }, 'u1')
    expect(loadPrefs('u1').mode).toBe('simple')
    expect(loadPrefs('other').mode).toBe('advanced')
    expect(document.documentElement.dataset.uiMode).toBe('simple')
  })

  it('customize panel switches mode and reorders sidebar', () => {
    const onChange = vi.fn()
    render(
      <CustomizePanel
        prefs={{ ...DEFAULT_PREFS }}
        onChange={onChange}
        navItems={[{ id: 'dashboard', label: 'Overview' }, { id: 'tasks', label: 'Tasks' }]}
        cards={[{ id: 'employees', label: 'Employees' }]}
        onClose={() => {}}
      />,
    )
    fireEvent.click(screen.getByRole('button', { name: 'بسيط' }))
    expect(onChange).toHaveBeenCalledWith(expect.objectContaining({ mode: 'simple' }))
    fireEvent.click(screen.getAllByRole('button', { name: /نقل لأسفل/ })[0])
    expect(onChange).toHaveBeenCalledWith(expect.objectContaining({ sidebarOrder: ['tasks', 'dashboard'] }))
    // Mega hunt cycle 8: Hide/Show buttons were all named just
    // "Hide" for screen readers; font slider read "1" not "100%".
    expect(screen.getByRole('button', { name: /إخفاء: Tasks/ })).toBeTruthy()
    expect(screen.getByRole('slider').getAttribute('aria-valuetext')).toBe('100%')
  })
})

const dailyReport = {
  company_id: 'c1', date: '2026-12-25', timezone_label: 'UTC+02:00', is_complete_day: true,
  summary: 'x',
  tasks: { created: 2, started: 2, finished: 1, completed: 1, failed: 0, cancelled: 0, open_now: 1 },
  approvals: { requested: 1, approved: 0, rejected: 0, pending_now: 1 },
  notifications: { received: 3, unread_now: 1 },
  employees: [],
  usage: {
    totals: { tasks_finished: 1, tasks_with_usage: 1, tasks_without_recorded_usage: 0, prompt_tokens: 10, completion_tokens: 5, total_tokens: 15, recorded_cost_usd: 0.01, cost_complete: true },
    by_employee: [], by_model: [],
    budget: { monthly_budget_usd: null, current_month_costs_usd: 0, total_costs_usd: 0, remaining_monthly_budget_usd: null, budget_percent_used: null, note: '' },
    provider_quota: { status: 'unknown', remaining_tokens: null, remaining_requests: null, note: '' },
    usage_scope: 'tasks_only', excluded_sources: ['chat'], note: '',
  },
} as never

describe('daily report prompt (10)', () => {
  it('asks once, opens the report, and does not ask again the same day', async () => {
    mockDaily.mockResolvedValue(dailyReport)
    const first = render(<DailyReportPrompt companyId="c1" userId="u1" />)
    expect(await screen.findByText('يوجد تقرير عن اليوم الماضي. هل تريد عرضه؟')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'عرض التقرير' }))
    expect(await screen.findByRole('dialog')).toBeTruthy()
    first.unmount()
    render(<DailyReportPrompt companyId="c1" userId="u1" />)
    await act(async () => {})
    expect(screen.queryByText('يوجد تقرير عن اليوم الماضي. هل تريد عرضه؟')).toBeNull()
  })

  // Regression (sweep 2026-12-29 11:54): answering for one company
  // re-asked for every other company the same day.
  it('does not re-ask for a different company the same day', async () => {
    mockDaily.mockResolvedValue(dailyReport)
    const first = render(<DailyReportPrompt companyId="c1" userId="u1" />)
    expect(await screen.findByText('يوجد تقرير عن اليوم الماضي. هل تريد عرضه؟')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'لاحقًا' }))
    first.unmount()
    render(<DailyReportPrompt companyId="c2" userId="u1" />)
    await act(async () => {})
    expect(screen.queryByText('يوجد تقرير عن اليوم الماضي. هل تريد عرضه؟')).toBeNull()
  })
})

describe('daily report button label', () => {
  // Sweep 2026-12-31 06:54: the button said "Export report" with a
  // download arrow but only opened the report modal.
  it('says View report, not Export, and opens the modal', async () => {
    mockDaily.mockResolvedValue(dailyReport)
    render(<DailyReportButton companyId="c1" />)
    expect(screen.queryByRole('button', { name: /تصدير التقرير/ })).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'عرض التقرير' }))
    expect(await screen.findByRole('dialog')).toBeTruthy()
  })
})

describe('usage + plan preview honesty (12)', () => {
  it('shows unknown provider quota and shared company remaining', async () => {
    mockUsage.mockResolvedValue({
      ...(dailyReport as { usage: object }).usage,
      company_id: 'c1', generated_at: '',
      period: { kind: 'last_30_days', start_at: null, end_at: '', timezone: 'UTC' },
      by_model: [{
        provider_connection_id: 'p1', provider_name: 'Prov', model_id: 'mystery-model',
        model_label: 'mystery-model', pricing_known: false, employee_ids: [],
        remaining_budget_usd: null, remaining_budget_scope: 'company',
        company_remaining_monthly_budget_usd: 42,
        provider_quota: { status: 'unknown', remaining_tokens: null, remaining_requests: null, note: '' },
        tasks_finished: 1, tasks_with_usage: 1, tasks_without_recorded_usage: 0,
        prompt_tokens: 10, completion_tokens: 5, total_tokens: 15,
        recorded_cost_usd: 0, cost_complete: false,
      }],
    } as never)
    render(<UsagePanel companyId="c1" />)
    expect(await screen.findByText('mystery-model')).toBeTruthy()
    expect(screen.getByText('غير معروف')).toBeTruthy()
    expect(screen.getAllByText(/ميزانية الشركة المشتركة/).length).toBeGreaterThan(0)
    expect(screen.getByText(/حصة مزود الخدمة/)).toBeTruthy()
  })

  it('plan preview shows estimates, approval need and estimate disclaimer', () => {
    render(
      <PlanPreviewView preview={{
        company_id: 'c1', title: 'T', goal: 'G', creates_nothing: true, executed: false,
        steps: [{
          index: 0, title: 'Step 1', prompt: 'do', employee: { id: 'e1', name: 'Sara', role: 'Dev', status: 'active' },
          provider_name: null, model_id: 'm1',
          estimate: { prompt_tokens: 100, completion_tokens: 2000, total_tokens: 2100, estimated_cost_usd: null, pricing_known: false, is_estimate: true, method: '' },
          budget_check: { employee_per_task_cap_usd: null, within_employee_cap: null },
          provider_quota: { status: 'unknown', remaining_tokens: null, remaining_requests: null, note: '' },
          warnings: ['Model pricing is unknown locally'],
        }],
        totals: { steps: 1, prompt_tokens: 100, completion_tokens: 2000, total_tokens: 2100, estimated_cost_usd: null, known_cost_subtotal_usd: 0, pricing_complete: false, is_estimate: true },
        budget: { monthly_budget_usd: 50, current_month_costs_usd: 8, total_costs_usd: 8, remaining_monthly_budget_usd: 42, budget_percent_used: 16, note: '', projected_remaining_monthly_budget_usd: null, within_company_budget: null },
        approval_required: true, approval_reasons: ['Budget impact unknown'],
        can_run: true, blockers: [],
        provider_quota: { status: 'unknown', remaining_tokens: null, remaining_requests: null, note: '' },
        assumptions: [],
      }} />,
    )
    expect(screen.getByText(/ستحتاج هذه الخطة موافقتك/)).toBeTruthy()
    expect(screen.getByText(/هذا تقدير فقط/)).toBeTruthy()
    expect(screen.getAllByText('غير معروف').length).toBeGreaterThan(0)
  })
})

describe('tour + shortcuts (7, 8)', () => {
  it('tour navigates steps and can be reopened/finished', () => {
    vi.useFakeTimers()
    const onNavigate = vi.fn()
    const onClose = vi.fn()
    render(<InteractiveTour onNavigate={onNavigate} onClose={onClose} userId="u1" />)
    expect(screen.getByText('من يعمل الآن؟')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'التالي' }))
    expect(screen.getByText('إشعارات قابلة للتصرف')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'تخطي' }))
    expect(onClose).toHaveBeenCalled()
    expect(localStorage.getItem('nexus-tour-done-v1:u1')).toBe('1')
    vi.useRealTimers()
  })

  it('shortcuts help lists search/new task/approve', () => {
    render(<ShortcutsHelp onClose={() => {}} />)
    expect(screen.getByText('Ctrl/⌘ + K')).toBeTruthy()
    expect(screen.getByText('Alt + N')).toBeTruthy()
    expect(screen.getByText(/موافقة \/ رفض أول طلب/)).toBeTruthy()
  })
})

describe('audit fixes: drafts', () => {
  it('blank object draft (unchecked checkbox) is not saved or restored', () => {
    vi.useFakeTimers()
    const key = draftKey('task-create', 'c1', 'u1')
    function Probe() {
      const [value, , meta] = useDraftState(key, { title: '', prompt: '', employeeId: '', requiresApproval: false })
      return <span>{meta.restored ? 'restored' : 'fresh'}:{value.title}</span>
    }
    const first = render(<Probe />)
    act(() => { vi.advanceTimersByTime(1000) })
    expect(loadDraft(key)).toBeNull()
    first.unmount()
    render(<Probe />)
    expect(screen.getByText('fresh:')).toBeTruthy()
    vi.useRealTimers()
  })

  it('flushes on unmount and on key switch; never paints the old text', () => {
    vi.useFakeTimers()
    const kA = draftKey('chat-a', 'c1', 'u1')
    const kB = draftKey('chat-b', 'c1', 'u1')
    saveDraft(kB, 'B text')
    function Probe({ k }: { k: string }) {
      const [value, setValue] = useDraftState(k, '')
      return (
        <div>
          <span>{value}</span>
          <button onClick={() => setValue('typed in A')}>type</button>
        </div>
      )
    }
    const view = render(<Probe k={kA} />)
    fireEvent.click(screen.getByText('type'))
    // Switch before the 300ms debounce fires: A must be flushed under
    // its own key and B shown immediately (no A text in B's composer).
    view.rerender(<Probe k={kB} />)
    expect(screen.getByText('B text')).toBeTruthy()
    expect(screen.queryByText('typed in A')).toBeNull()
    expect(loadDraft(kA)).toBe('typed in A')
    expect(loadDraft(kB)).toBe('B text')
    view.unmount()
    vi.useRealTimers()
  })

  it('a stale discard from before a switch does not wipe the new form', () => {
    vi.useFakeTimers()
    const kA = draftKey('task-create', 'c1', 'u1')
    const kB = draftKey('task-create', 'c2', 'u1')
    saveDraft(kB, 'company B draft')
    let staleDiscard: () => void = () => {}
    function Probe({ k }: { k: string }) {
      const [value, , meta] = useDraftState(k, '')
      if (k === kA) staleDiscard = meta.discard
      return <span>{value}</span>
    }
    const view = render(<Probe k={kA} />)
    view.rerender(<Probe k={kB} />)
    expect(screen.getByText('company B draft')).toBeTruthy()
    act(() => { staleDiscard() })
    expect(screen.getByText('company B draft')).toBeTruthy()
    act(() => { vi.advanceTimersByTime(1000) })
    expect(loadDraft(kB)).toBe('company B draft')
    vi.useRealTimers()
  })
})

describe('audit fixes: undo toasts', () => {
  it('plain toasts never evict an Undo toast', () => {
    vi.useFakeTimers()
    const commit = vi.fn().mockResolvedValue(undefined)
    render(<ToastProvider><div /></ToastProvider>)
    act(() => { undoableDelete({ message: 'Deleted X', commit, onRestore: () => {}, windowMs: 8000 }) })
    act(() => { for (let i = 0; i < 8; i++) notify('info', `noise ${i}`) })
    expect(screen.getByText('Deleted X')).toBeTruthy()
    expect(screen.getByRole('button', { name: 'تراجع' })).toBeTruthy()
    vi.useRealTimers()
  })
})

describe('audit fixes: i18n leaks', () => {
  it('localizes backend notification templates, keeps user task title', () => {
    const n = {
      ...approvalNotif, kind: 'approval_requested',
      title: 'Approval required', body: 'Task "Launch" is waiting for your approval.',
      data: { task_title: 'Launch', approval_type: 'manual' },
    }
    expect(notificationTitle(n)).toBe('موافقة يدوية مطلوبة')
    expect(notificationBody(n)).toContain('Launch')
    expect(notificationBody(n)).not.toContain('waiting for your approval')
    const device = {
      ...approvalNotif, kind: 'new_device', title: 'New device signed in',
      body: 'A new device signed in to your account from 192.168.1.5 (Mozilla). If this was not you, disconnect it.',
      data: {},
    }
    expect(notificationTitle(device)).not.toContain('New device')
    expect(notificationBody(device)).toContain('192.168.1.5')
  })

  it('localizes backend plan warnings/blockers/reasons', () => {
    expect(localizePlanText('No employee assigned; model and cost are unknown.')).not.toContain('No employee')
    expect(localizePlanText('Step 2: no employee assigned.')).toContain('#2')
    expect(localizePlanText('Step 1: estimated $1.5000 exceeds the employee per-task cap $1.0000.'))
      .toContain('$1.5000')
    expect(localizePlanText('Model pricing is unknown locally; cost cannot be estimated (not $0).'))
      .not.toContain('Model pricing')
    expect(localizePlanText('Employee is archived and cannot run tasks.')).toContain('مؤرشف')
  })
})

describe('audit fixes: customization', () => {
  it('moveWithinGroup preserves other groups order', () => {
    const order = ['dashboard', 'companies', 'tasks', 'approvals']
    // Move companies above dashboard (same group); tasks/approvals ranks stay.
    expect(moveWithinGroup(order, ['dashboard', 'companies'], 'companies', -1))
      .toEqual(['companies', 'dashboard', 'tasks', 'approvals'])
    // At the group edge, moving further is a no-op (no cross-group lie).
    expect(moveWithinGroup(order, ['dashboard', 'companies'], 'companies', 1)).toEqual(order)
  })

  it('essential nav cannot be hidden from customize', () => {
    render(
      <CustomizePanel
        prefs={{ ...DEFAULT_PREFS }}
        onChange={() => {}}
        navItems={[{ id: 'companies', label: 'Companies' }, { id: 'tasks', label: 'Tasks' }]}
        cards={[]}
        onClose={() => {}}
      />,
    )
    const hideButtons = screen.getAllByRole('button', { name: /^إخفاء: / })
    expect((hideButtons[0] as HTMLButtonElement).disabled).toBe(true)
    expect((hideButtons[1] as HTMLButtonElement).disabled).toBe(false)
  })

  it('customize/shortcuts panels take focus on open and return it on close', () => {
    // Regression (real-use sweep 2026-12-30 19:54): focus stayed on the
    // covered trigger while the panel was open, and Escape dropped
    // focus to <body> instead of returning to the trigger.
    const trigger = document.createElement('button')
    trigger.textContent = 'Open panel'
    document.body.appendChild(trigger)
    trigger.focus()
    const panel = render(
      <CustomizePanel
        prefs={{ ...DEFAULT_PREFS }}
        onChange={() => {}}
        navItems={[{ id: 'tasks', label: 'Tasks' }]}
        cards={[]}
        onClose={() => {}}
      />,
    )
    expect(screen.getByRole('dialog').contains(document.activeElement)).toBe(true)
    panel.unmount()
    expect(document.activeElement).toBe(trigger)

    trigger.focus()
    const help = render(<ShortcutsHelp onClose={() => {}} />)
    expect(screen.getByRole('dialog').contains(document.activeElement)).toBe(true)
    help.unmount()
    expect(document.activeElement).toBe(trigger)
    trigger.remove()
  })

  it('tour closes with Escape', () => {
    const onClose = vi.fn()
    render(<InteractiveTour onNavigate={() => {}} onClose={onClose} userId="u1" />)
    fireEvent.keyDown(window, { key: 'Escape' })
    expect(onClose).toHaveBeenCalled()
  })
})

describe('audit fixes: device sync', () => {
  it('polling fallback: no overlap, nothing delivered after stop', async () => {
    vi.useFakeTimers()
    let resolveFetch: (v: unknown) => void = () => {}
    const fetchMock = vi.fn(() => new Promise(res => { resolveFetch = res }))
    vi.stubGlobal('fetch', fetchMock)
    const onPage = vi.fn()
    // jsdom has no EventSource, so this exercises the polling fallback.
    const stop = startCompanySync('c1', 'u1', onPage)
    expect(fetchMock).toHaveBeenCalledTimes(1)
    await act(async () => { vi.advanceTimersByTime(30000) })
    expect(fetchMock).toHaveBeenCalledTimes(1)
    stop()
    await act(async () => {
      resolveFetch({
        ok: true,
        json: async () => ({
          company_id: 'c1', generated_at: '', events: [], next_cursor: 'x',
          has_more: false, page_direction: 'forward',
          unread_notifications: 0, pending_approvals: 0, snapshot: null,
        }),
      })
    })
    expect(onPage).not.toHaveBeenCalled()
    vi.unstubAllGlobals()
    vi.useRealTimers()
  })
})

describe('tour focus restore (mega 2026-12-31)', () => {
  it('Escape returns focus to the opener instead of body', async () => {
    const opener = document.createElement('button')
    opener.textContent = 'Guided tour'
    document.body.appendChild(opener)
    opener.focus()
    const onClose = vi.fn()
    const view = render(<InteractiveTour onNavigate={() => {}} onClose={onClose} userId="u1" />)
    fireEvent.keyDown(window, { key: 'Escape' })
    expect(onClose).toHaveBeenCalled()
    view.unmount()
    await act(async () => { await new Promise(r => requestAnimationFrame(r)) })
    expect(document.activeElement).toBe(opener)
    opener.remove()
  })
})
