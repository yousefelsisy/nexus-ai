// UX bundle chrome: UI customization (15), simple/advanced mode (9),
// keyboard-shortcut help (8) and the reopenable interactive tour (7).
import { useEffect, useRef, useState } from 'react'
import { t } from '../i18n'
import {
  ACCENT_CHOICES, DEFAULT_PREFS, ESSENTIAL_NAV, applyOrder,
  type UiPrefs,
} from '../shared/uxPrefs'

export interface NavChoice { id: string; label: string }
export interface CardChoice { id: string; label: string }

/**
 * Move `id` one step within its own group while preserving the rest
 * of the global sidebar order (other groups keep their saved ranks).
 */
export function moveWithinGroup(
  order: string[], groupIds: string[], id: string, dir: -1 | 1,
): string[] {
  const groupOrdered = applyOrder(groupIds.map(x => ({ id: x })), order).map(x => x.id)
  const i = groupOrdered.indexOf(id)
  const j = i + dir
  if (i < 0 || j < 0 || j >= groupOrdered.length) return order
  const other = groupOrdered[j]
  // Materialize a full order first so every id has a rank to swap.
  const full = [...order]
  for (const gid of groupIds) if (!full.includes(gid)) full.push(gid)
  const a = full.indexOf(id)
  const b = full.indexOf(other)
  ;[full[a], full[b]] = [full[b], full[a]]
  return full
}

function OrderList({
  title, items, order, hidden, onOrder, onToggleHidden, lockedIds = [],
}: {
  title: string
  items: NavChoice[]
  order: string[]
  hidden: string[]
  onOrder: (order: string[]) => void
  onToggleHidden: (id: string) => void
  /** Ids that may be reordered but never hidden (essential nav). */
  lockedIds?: string[]
}) {
  const ordered = applyOrder(items, order)
  const allIds = items.map(i => i.id)
  return (
    <div className="ux-custom-group">
      <h4>{title}</h4>
      <ul className="ux-order-list">
        {ordered.map((item, i) => (
          <li key={item.id} className={hidden.includes(item.id) ? 'is-hidden' : ''}>
            <span className="ux-order-label">{item.label}</span>
            <span className="ux-order-controls">
              <button type="button" className="btn btn-secondary btn-sm" disabled={i === 0}
                aria-label={`${t("نقل لأعلى")}: ${item.label}`}
                onClick={() => onOrder(moveWithinGroup(order, allIds, item.id, -1))}>↑</button>
              <button type="button" className="btn btn-secondary btn-sm" disabled={i === ordered.length - 1}
                aria-label={`${t("نقل لأسفل")}: ${item.label}`}
                onClick={() => onOrder(moveWithinGroup(order, allIds, item.id, 1))}>↓</button>
              <button type="button" className="btn btn-secondary btn-sm"
                disabled={lockedIds.includes(item.id) && !hidden.includes(item.id)}
                aria-pressed={!hidden.includes(item.id)}
                aria-label={`${hidden.includes(item.id) ? t("إظهار") : t("إخفاء")}: ${item.label}`}
                onClick={() => onToggleHidden(item.id)}>
                {hidden.includes(item.id) ? t("إظهار") : t("إخفاء")}
              </button>
            </span>
          </li>
        ))}
      </ul>
    </div>
  )
}

/**
 * Modal focus lifecycle: move focus into the dialog on open and
 * return it to the element that opened it on close. Without this,
 * keyboard focus stayed on the (now covered) trigger while the
 * panel was open, and Escape dropped focus to <body>, losing the
 * user's place entirely (real-use sweep 2026-12-30 19:54).
 */
function useModalFocus() {
  const overlayRef = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const previouslyFocused = document.activeElement as HTMLElement | null
    const first = overlayRef.current?.querySelector<HTMLElement>(
      'button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), a[href]',
    )
    first?.focus()
    return () => {
      if (previouslyFocused && document.contains(previouslyFocused)) {
        previouslyFocused.focus()
      }
    }
  }, [])
  return overlayRef
}

export function CustomizePanel({
  prefs, onChange, navItems, navGroups, cards, onClose,
}: {
  prefs: UiPrefs
  onChange: (p: UiPrefs) => void
  navItems: NavChoice[]
  /** Sidebar groups in render order. When given, reordering is
   *  offered per group — the sidebar renders groups in fixed order,
   *  so a flat list would let users "move" an item across a group
   *  boundary with no visible effect. */
  navGroups?: Array<{ label: string; items: NavChoice[] }>
  cards: CardChoice[]
  onClose: () => void
}) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose() }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])
  const overlayRef = useModalFocus()
  const toggleIn = (list: string[], id: string) =>
    list.includes(id) ? list.filter(x => x !== id) : [...list, id]

  return (
    <div ref={overlayRef} className="modal-overlay" onClick={onClose} role="dialog" aria-modal="true" aria-label={t("تخصيص الواجهة")}>
      <div className="modal ux-modal ux-customize" onClick={e => e.stopPropagation()}>
        <div className="ux-modal-head">
          <h3>{t("تخصيص الواجهة")}</h3>
          <button type="button" className="btn btn-secondary btn-sm" onClick={onClose} aria-label={t("إغلاق")}>×</button>
        </div>
        <p className="muted">{t("تُحفظ هذه الاختيارات على هذا الجهاز لحسابك فقط.")}</p>

        <div className="ux-custom-group">
          <h4>{t("وضع الواجهة")}</h4>
          <div className="ux-segmented" role="group" aria-label={t("وضع الواجهة")}>
            <button type="button" aria-pressed={prefs.mode === 'simple'}
              className={prefs.mode === 'simple' ? 'active' : ''}
              onClick={() => onChange({ ...prefs, mode: 'simple' })}>
              {t("بسيط")}
            </button>
            <button type="button" aria-pressed={prefs.mode === 'advanced'}
              className={prefs.mode === 'advanced' ? 'active' : ''}
              onClick={() => onChange({ ...prefs, mode: 'advanced' })}>
              {t("متقدم")}
            </button>
          </div>
          <p className="muted">
            {prefs.mode === 'simple'
              ? t("الوضع البسيط يخفي الأقسام المتقدمة من الشريط الجانبي؛ تبقى متاحة من البحث.")
              : t("الوضع المتقدم يعرض كل الأقسام والأدوات.")}
          </p>
        </div>

        <div className="ux-custom-group">
          <h4>{t("لون التمييز")}</h4>
          <div className="ux-swatches">
            {ACCENT_CHOICES.map(color => (
              <button key={color} type="button" className="ux-swatch"
                style={{ background: color }}
                aria-label={`${t("لون التمييز")} ${color}`}
                aria-pressed={prefs.accent === color}
                onClick={() => onChange({ ...prefs, accent: color })} />
            ))}
            <label className="ux-color-input">
              <span>{t("لون مخصص")}</span>
              <input type="color" value={prefs.accent}
                onChange={e => onChange({ ...prefs, accent: e.target.value })} />
            </label>
          </div>
        </div>

        <div className="ux-custom-group">
          <h4>{t("حجم الخط")}</h4>
          <div className="ux-font-row">
            <span aria-hidden="true">A</span>
            <input type="range" min={0.9} max={1.25} step={0.05} value={prefs.fontScale}
              aria-label={t("حجم الخط")}
              aria-valuetext={`${Math.round(prefs.fontScale * 100)}%`}
              onChange={e => onChange({ ...prefs, fontScale: Number(e.target.value) })} />
            <span aria-hidden="true" style={{ fontSize: '1.3em' }}>A</span>
            <span dir="ltr">{Math.round(prefs.fontScale * 100)}%</span>
          </div>
        </div>

        {navGroups
          ? navGroups.map(group => (
            <OrderList
              key={group.label}
              title={`${t("ترتيب الشريط الجانبي")} · ${group.label}`}
              items={group.items}
              order={prefs.sidebarOrder}
              hidden={prefs.hiddenNav}
              lockedIds={ESSENTIAL_NAV}
              onOrder={sidebarOrder => onChange({ ...prefs, sidebarOrder })}
              onToggleHidden={id => onChange({ ...prefs, hiddenNav: toggleIn(prefs.hiddenNav, id) })}
            />
          ))
          : (
            <OrderList
              title={t("ترتيب الشريط الجانبي")}
              items={navItems}
              order={prefs.sidebarOrder}
              hidden={prefs.hiddenNav}
              lockedIds={ESSENTIAL_NAV}
              onOrder={sidebarOrder => onChange({ ...prefs, sidebarOrder })}
              onToggleHidden={id => onChange({ ...prefs, hiddenNav: toggleIn(prefs.hiddenNav, id) })}
            />
          )}
        <OrderList
          title={t("بطاقات نظرة عامة")}
          items={cards}
          order={prefs.cardOrder}
          hidden={prefs.hiddenCards}
          onOrder={cardOrder => onChange({ ...prefs, cardOrder })}
          onToggleHidden={id => onChange({ ...prefs, hiddenCards: toggleIn(prefs.hiddenCards, id) })}
        />

        <div className="ux-actions">
          <button type="button" className="btn btn-secondary"
            onClick={() => onChange({ ...DEFAULT_PREFS, sidebarOrder: [], hiddenNav: [], cardOrder: [], hiddenCards: [] })}>
            {t("استعادة الافتراضي")}
          </button>
          <button type="button" className="btn btn-primary" onClick={onClose}>{t("تم")}</button>
        </div>
      </div>
    </div>
  )
}

// ------------------------------------------------------------ shortcuts

export const SHORTCUTS: Array<{ keys: string; label: string }> = [
  { keys: 'Ctrl/⌘ + K', label: "بحث شامل" },
  { keys: 'Alt + N', label: "مهمة جديدة" },
  { keys: 'Alt + D', label: "نظرة عامة" },
  { keys: 'Alt + T', label: "المهام" },
  { keys: 'Alt + A', label: "الموافقات" },
  { keys: 'Alt + C', label: "المحادثات" },
  { keys: 'Alt + O', label: "المكتب" },
  { keys: 'Alt + 1…9', label: "التنقل بين الأقسام" },
  { keys: 'A / R', label: "موافقة / رفض أول طلب معلّق (في صفحة الموافقات)" },
  { keys: '?', label: "اختصارات لوحة المفاتيح" },
  { keys: 'Esc', label: "إغلاق" },
]

export function ShortcutsHelp({ onClose }: { onClose: () => void }) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose() }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])
  const overlayRef = useModalFocus()
  return (
    <div ref={overlayRef} className="modal-overlay" onClick={onClose} role="dialog" aria-modal="true" aria-label={t("اختصارات لوحة المفاتيح")}>
      <div className="modal ux-modal ux-shortcuts" onClick={e => e.stopPropagation()}>
        <div className="ux-modal-head">
          <h3>{t("اختصارات لوحة المفاتيح")}</h3>
          <button type="button" className="btn btn-secondary btn-sm" onClick={onClose} aria-label={t("إغلاق")}>×</button>
        </div>
        <table className="ux-table">
          <tbody>
            {SHORTCUTS.map(s => (
              <tr key={s.keys}>
                <td><kbd className="kbd" dir="ltr">{s.keys}</kbd></td>
                <td>{t(s.label)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}

// ------------------------------------------------------------------ tour

export interface TourStep {
  view: string
  /** data-tour attribute value to highlight, if present on screen. */
  target?: string
  title: string
  body: string
}

export const TOUR_STEPS: TourStep[] = [
  {
    view: 'dashboard', target: 'presence',
    title: "من يعمل الآن؟",
    body: "هذا الشريط يعرض حالة فريقك لحظة بلحظة: من يعمل، ومن ينتظر ردك، والمهام الجارية. اضغط أي بطاقة للانتقال لمكان التصرف.",
  },
  {
    view: 'dashboard', target: 'notifications',
    title: "إشعارات قابلة للتصرف",
    body: "كل إشعار يقول ما حدث وما المطلوب منك، مع زر ينقلك مباشرة لمكان القرار.",
  },
  {
    view: 'tasks', target: 'nav',
    title: "المهام ومعاينة الخطة",
    body: "قبل تشغيل مهمة يمكنك معاينة خطتها: الخطوات والرموز والتكلفة المتوقعة، وهل تحتاج موافقتك.",
  },
  {
    view: 'approvals',
    title: "الموافقات",
    body: "طلبات الموافقة المعلّقة تظهر هنا. من لوحة المفاتيح: A للموافقة وR للرفض على أول طلب.",
  },
  {
    view: 'budgets',
    title: "الاستخدام والميزانية",
    body: "هنا ترى الرموز والتكلفة المسجلة حسب الموديل والموظف، والمتبقي من ميزانية شركتك.",
  },
  {
    view: 'dashboard', target: 'customize',
    title: "اجعلها على ذوقك",
    body: "غيّر ترتيب الشريط الجانبي والبطاقات والألوان وحجم الخط، أو بدّل بين الوضع البسيط والمتقدم. واضغط ؟ في أي وقت لاختصارات لوحة المفاتيح.",
  },
]

const TOUR_KEY = 'nexus-tour-done-v1'

export function markTourDone(userId?: string | null) {
  try { localStorage.setItem(userId ? `${TOUR_KEY}:${userId}` : TOUR_KEY, '1') } catch { /* ignore */ }
}

/**
 * Interactive tour: navigates the real app step by step and highlights
 * the real element (data-tour). Reopenable any time from the sidebar;
 * finishing/skipping only records completion, it never locks the tour.
 */
export function InteractiveTour({
  onNavigate, onClose, userId,
}: {
  onNavigate: (view: string) => void
  onClose: () => void
  userId?: string | null
}) {
  const [index, setIndex] = useState(0)
  const step = TOUR_STEPS[index]
  const cardRef = useRef<HTMLDivElement>(null)
  const prevFocusRef = useRef<HTMLElement | null>(document.activeElement instanceof HTMLElement ? document.activeElement : null)

  useEffect(() => {
    onNavigate(step.view)
    const timer = setTimeout(() => {
      document.querySelectorAll('.tour-highlight').forEach(el => el.classList.remove('tour-highlight'))
      if (step.target) {
        const el = document.querySelector(`[data-tour="${step.target}"]`)
        el?.classList.add('tour-highlight')
        el?.scrollIntoView({ block: 'center', behavior: 'smooth' })
      }
      cardRef.current?.focus()
    }, 350)
    return () => {
      clearTimeout(timer)
      document.querySelectorAll('.tour-highlight').forEach(el => el.classList.remove('tour-highlight'))
    }
  }, [index])

  const finish = () => {
    markTourDone(userId); onClose()
    // Closing (Escape/Skip/Finish) unmounts the focused card and
    // dropped focus to <body>. Return it to the opener, or to the
    // current page heading when the tour navigated away from it.
    requestAnimationFrame(() => {
      if (prevFocusRef.current?.isConnected) { prevFocusRef.current.focus(); return }
      const h = document.querySelector<HTMLElement>('.app-content h2, main h2, h2')
      if (h) { h.tabIndex = -1; h.focus() }
    })
  }
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') finish() }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [userId])
  const last = index === TOUR_STEPS.length - 1

  return (
    <div className="tour-card" role="dialog" aria-modal="false" aria-label={t("جولة تعريفية")}
      ref={cardRef} tabIndex={-1}>
      <p className="tour-progress">
        {t("جولة تعريفية")} · <span dir="ltr">{index + 1} / {TOUR_STEPS.length}</span>
      </p>
      <h3>{t(step.title)}</h3>
      <p>{t(step.body)}</p>
      <div className="ux-actions">
        <button type="button" className="btn btn-secondary" onClick={finish}>{t("تخطي")}</button>
        {index > 0 && (
          <button type="button" className="btn btn-secondary" onClick={() => setIndex(index - 1)}>
            {t("السابق")}
          </button>
        )}
        <button type="button" className="btn btn-primary"
          onClick={() => (last ? finish() : setIndex(index + 1))}>
          {last ? t("إنهاء") : t("التالي")}
        </button>
      </div>
    </div>
  )
}
