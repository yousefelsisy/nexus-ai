import { useEffect, useMemo, useRef, useState } from 'react'
import { listCompanies } from '../api/companies'
import { listEmployees } from '../api/employees'
import { listTasks } from '../api/tasks'
import { listDepartments } from '../api/org'
import { t, tDynamic } from '../i18n'

interface Item { kind: string; label: string; hint: string; view: string; companyId?: string; alt?: string }

// Search must work in either language: an English UI still answers
// to the Arabic source names, and a multi-word query
// matches token by token instead of needing label+hint glued
// together with no spaces.
export function paletteMatches(item: Item, query: string): boolean {
  const norm = (v: string) => v.normalize('NFKC').replace(/[\u064b-\u0652\u0640]/g, '').toLowerCase()
  const hay = norm([item.label, item.hint, item.kind, item.alt ?? '', item.view].join(' '))
  return norm(query).split(/\s+/).filter(Boolean).every(tok => hay.includes(tok))
}

export function CommandPalette({ open, onClose, companyId, onNavigate, onSelectCompany }: {
  open: boolean; onClose: () => void; companyId: string | null
  onNavigate: (v: string) => void; onSelectCompany: (id: string) => void
}) {
  const [q, setQ] = useState('')
  const [items, setItems] = useState<Item[]>([])
  const [sel, setSel] = useState(0)
  const [loading, setLoading] = useState(false)
  const inputRef = useRef<HTMLInputElement>(null)
  const prevFocusRef = useRef<HTMLElement | null>(null)
  const navigatedRef = useRef(false)

  // Closing the palette (Escape, backdrop, or choosing a result) must
  // return keyboard focus to whatever had it before Ctrl+K, instead
  // of dropping it to the page body.
  useEffect(() => {
    if (open) {
      prevFocusRef.current = document.activeElement instanceof HTMLElement ? document.activeElement : null
    } else if (navigatedRef.current) {
      // Mega hunt cycle 8: choosing a result navigated but focus
      // fell to BODY (the pre-palette element was often body).
      // Land on the new section heading instead.
      navigatedRef.current = false
      prevFocusRef.current = null
      // The target section may render lazily; retry briefly.
      const land = (attempt: number) => {
        const h = document.querySelector<HTMLElement>('main h2')
        if (h) { h.tabIndex = -1; h.focus() }
        else if (attempt < 6) window.setTimeout(() => land(attempt + 1), 100)
      }
      requestAnimationFrame(() => land(0))
    } else if (prevFocusRef.current?.isConnected && prevFocusRef.current !== document.body) {
      prevFocusRef.current.focus()
      prevFocusRef.current = null
    } else {
      // Opened by Ctrl+K while focus sat on <body> (e.g. right after
      // hash navigation): Escape used to drop focus back to the body,
      // losing the keyboard user's place (sweep 2026-12-31 04:54).
      // Land on the search trigger instead.
      prevFocusRef.current = null
      document.querySelector<HTMLElement>('.search-trigger')?.focus()
    }
  }, [open])

  // Escape must close the palette wherever focus is inside it.
  // Tab moves focus from the search input to a result button, and
  // the input's own key handler no longer sees the key then.
  // Capture phase + stopPropagation: the palette can open over a
  // modal (Ctrl+K), and one Escape must close only the palette,
  // not the modal underneath it as well (sweep 2026-12-30 15:54).
  useEffect(() => {
    if (!open) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') { e.stopPropagation(); onClose() }
    }
    window.addEventListener('keydown', onKey, true)
    return () => window.removeEventListener('keydown', onKey, true)
  }, [open, onClose])

  // Arrow keys move the selection while focus stays in the input,
  // so the browser never scrolls the list: keep the active row
  // visible inside the scrollable results (sweep 2026-12-30 15:54,
  // the 12th row sat ~250px below the list's visible bottom).
  const listRef = useRef<HTMLUListElement>(null)
  useEffect(() => {
    if (!open) return
    listRef.current?.querySelector('.palette-item.active')
      ?.scrollIntoView?.({ block: 'nearest' })
  }, [open, sel])

  useEffect(() => {
    if (!open) return
    let alive = true
    setQ(''); setSel(0); setLoading(true)
    setTimeout(() => inputRef.current?.focus(), 30)
    const jobs: Promise<Item[]>[] = [
      listCompanies().then(cs => cs.map(c => ({ kind: t("شركة"), alt: "شركة company", label: c.name, hint: c.description || '', view: 'dashboard', companyId: c.id }))).catch(() => []),
    ]
    if (companyId) {
      jobs.push(listEmployees(companyId).then(es => es.map(e => ({ kind: t("موظف"), alt: "موظف employee", label: e.name, hint: (e as any).role || '', view: 'employees' }))).catch(() => []))
      jobs.push(listTasks(companyId).then(ts => ts.map(x => ({ kind: t("مهمة"), alt: "مهمة task", label: x.title, hint: tDynamic(x.status), view: 'tasks' }))).catch(() => []))
      jobs.push(listDepartments(companyId).then(ds => ds.map(d => ({ kind: t("قسم"), alt: "قسم department", label: d.name, hint: '', view: 'departments' }))).catch(() => []))
    }
    Promise.all(jobs).then(r => { if (alive) { setItems(r.flat()); setLoading(false) } })
    return () => { alive = false }
  }, [open, companyId])

  const filtered = useMemo(() => {
    const needle = q.trim().toLowerCase()
    const pageNames: Record<string,string> = { dashboard: "نظرة عامة", companies: "الشركات", projects: "المشاريع", employees: "الموظفون", departments: "الأقسام", tasks: "المهام", boards: "اللوحات", approvals: "الموافقات", adminboard: "لوحة الأدمن", office: "المكتب", chat: "المحادثات", memory: "الذاكرة", skills: "المهارات وMCP", tools: "الأدوات", budgets: "الميزانية", team: "الفريق", providers: "مزودو الخدمة", features7: "الاجتماعات والنمو", pair: "الشبكة المحلية", updates: "التحديثات والنسخ الاحتياطي", settings: "الإعدادات" }
    const pages: Item[] = Object.entries(pageNames).map(([v, ar]) => ({ kind: t("صفحة"), label: t(ar), hint: v, view: v, alt: ar + ' صفحة page' }))
    const all = [...items, ...pages]
    return (needle ? all.filter(i => paletteMatches(i, needle)) : all).slice(0, 12)
  }, [q, items])

  if (!open) return null
  const choose = (i: Item) => { navigatedRef.current = true; if (i.companyId) onSelectCompany(i.companyId); else onNavigate(i.view); onClose() }
  return (
    <div className="palette-backdrop" onClick={onClose}>
      <div className="palette" role="dialog" aria-modal="true" aria-label={t("بحث شامل")} onClick={e => e.stopPropagation()}>
        <input ref={inputRef} value={q} placeholder={t("ابحث عن شركة أو موظف أو مهمة أو قسم...")} aria-label={t("بحث شامل")}
          onChange={e => { setQ(e.target.value); setSel(0) }}
          onKeyDown={e => {
            if (e.key === 'Escape') onClose()
            if (e.key === 'ArrowDown') { e.preventDefault(); setSel(s => Math.min(s + 1, filtered.length - 1)) }
            if (e.key === 'ArrowUp') { e.preventDefault(); setSel(s => Math.max(s - 1, 0)) }
            // The Enter that confirms an IME composition must not
            // navigate away with the half-composed query.
            if (e.key === 'Enter' && !e.nativeEvent.isComposing && filtered[sel]) choose(filtered[sel])
          }} />
        <ul className="palette-list" role="listbox" ref={listRef}>
          {filtered.map((i, idx) => (
            <li key={i.kind + i.label + idx}>
              <button type="button" role="option" aria-selected={idx === sel} className={idx === sel ? 'palette-item active' : 'palette-item'}
                onMouseEnter={() => setSel(idx)} onClick={() => choose(i)}>
                <span className="badge">{i.kind}</span><strong>{i.label}</strong>{i.hint && <small>{i.hint}</small>}
              </button>
            </li>
          ))}
          {filtered.length === 0 && <li className="palette-empty">{loading ? t("جاري التحميل...") : t("لا نتائج")}</li>}
        </ul>
        <div className="palette-footer">Ctrl+K · ↑↓ · Enter · Esc</div>
      </div>
    </div>
  )
}
