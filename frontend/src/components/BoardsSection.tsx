import { useState, useEffect, useCallback, useRef } from 'react'
import { notify, undoableDelete } from './Toasts'
import { friendlyError } from '../shared/errors'
import {
  getTaskBoard,
  createBoardCard,
  updateBoardCard,
  deleteBoardCard,
  getMemoryBoard,
  BoardCardPublic,
  BoardCardCreate,
  BoardCardUpdate,
  TaskBoardResponse,
  TaskBoardColumn,
  getColumnTitle,
  getColumnOrder,
} from '../api/boards'
import { listHiringRequests, createHiringRequest, proposeHiringRequest, approveHiringRequest, rejectHiringRequest, HiringRequestPublic } from '../api/hiring'
import { listProposals, decideProposal, ProposalPublic, ProposalDecision } from '../api/actions'
import { listEmployees, EmployeePublic } from '../api/employees'
import { t } from '../i18n'

interface BoardsSectionProps {
  companyId: string
  myRole: string
}

const canManage = (role: string) => role === 'owner' || role === 'admin' || role === 'member'
// Task-generated board entries are synthetic "task_<id>" cards; every
// real board_cards row is a manual card, even one that links a task
// (task_id set). Manual cards stay movable/editable/deletable — the
// backend fix (extra sweep 2026-12-29 late) allows it, and hiding the
// buttons for any task_id left linked manual cards stuck in the UI
// (sweep 2026-12-30 00:54).
const isTaskGenerated = (card: BoardCardPublic) => card.id.startsWith('task_')
const canApprove = (role: string) => role === 'owner' || role === 'admin'

// Moving/deleting a card unmounts the button that had keyboard
// focus, dropping focus to <body> and losing the keyboard user's
// place (sweep 2026-12-30 20:54). Restore focus after the
// re-render when focus was inside the card being moved/deleted.
const focusWasInCard = (cardId: string) =>
  !!document.activeElement?.closest?.(`[data-card-id="${cardId}"]`)
const focusAfterRender = (selector: string) => {
  window.setTimeout(() => {
    document.querySelector<HTMLElement>(selector)?.focus()
  }, 0)
}

export function BoardsSection({ companyId, myRole }: BoardsSectionProps) {
  const [activeTab, setActiveTab] = useState<'tasks' | 'memory' | 'hr' | 'proposals'>('tasks')

  // Task Board State
  const [taskBoard, setTaskBoard] = useState<TaskBoardResponse | null>(null)
  const [taskBoardLoading, setTaskBoardLoading] = useState(true)
  const [taskBoardError, setTaskBoardError] = useState<string | null>(null)

  // Memory Board State
  const [memoryCards, setMemoryCards] = useState<BoardCardPublic[]>([])
  const [memoryLoading, setMemoryLoading] = useState(false)
  const [memoryError, setMemoryError] = useState<string | null>(null)
  const [selectedEmployeeId, setSelectedEmployeeId] = useState<string | null>(null)
  const [employees, setEmployees] = useState<EmployeePublic[]>([])

  // HR Board State
  const [hiringRequests, setHiringRequests] = useState<HiringRequestPublic[]>([])
  const [hrLoading, setHrLoading] = useState(true)
  const [hrError, setHrError] = useState<string | null>(null)

  // Create Hiring Request Form
  const [showCreateHiring, setShowCreateHiring] = useState(false)
  const [hiringTitle, setHiringTitle] = useState('')
  const [hiringRole, setHiringRole] = useState('')
  const [hiringDeptId, setHiringDeptId] = useState('')
  const [hiringJustification, setHiringJustification] = useState('')
  const [hiringError, setHiringError] = useState<string | null>(null)

  // Proposals Inbox
  const [proposals, setProposals] = useState<ProposalPublic[]>([])
  const [proposalsLoading, setProposalsLoading] = useState(false)
  const [proposalsError, setProposalsError] = useState<string | null>(null)
  const seqRef = useRef({ employees: 0, tasks: 0, memory: 0, hr: 0, proposals: 0 })

  // Add Card Modal (for task board)
  const [showAddCard, setShowAddCard] = useState(false)
  const [addCardColumn, setAddCardColumn] = useState('planned')
  const [addCardTitle, setAddCardTitle] = useState('')
  const [addCardBody, setAddCardBody] = useState('')
  const [addCardError, setAddCardError] = useState<string | null>(null)
  const [creatingCard, setCreatingCard] = useState(false)
  const [dragCardId, setDragCardId] = useState<string | null>(null)
  const [dropColumn, setDropColumn] = useState<string | null>(null)
  // Sweep 2026-12-31 03:54: Escape did not close the add-card modal
  // (every other modal closes), and Cancel/backdrop dropped focus
  // to <body>. Close like the others and hand focus back to the
  // column's + Card button.
  const closeAddCard = useCallback(() => {
    setShowAddCard(false)
    focusAfterRender(`[data-add-card-column="${addCardColumn}"]`)
  }, [addCardColumn])
  useEffect(() => {
    if (!showAddCard) return
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') closeAddCard() }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [showAddCard, closeAddCard])
  // Inline edit for manual cards (incl. ones linked to a task)
  const [editingCardId, setEditingCardId] = useState<string | null>(null)
  const [editCardTitle, setEditCardTitle] = useState('')
  const [editCardBody, setEditCardBody] = useState('')
  const [savingCard, setSavingCard] = useState(false)

  // Employee options for memory board filter
  useEffect(() => {
    // Company switch: previous company's board data and employee
    // filter must not render or act under the new company.
    seqRef.current = { employees: seqRef.current.employees + 1, tasks: seqRef.current.tasks + 1, memory: seqRef.current.memory + 1, hr: seqRef.current.hr + 1, proposals: seqRef.current.proposals + 1 }
    setTaskBoard(null); setMemoryCards([]); setHiringRequests([]); setProposals([])
    setEmployees([]); setSelectedEmployeeId(null)
    const seq = ++seqRef.current.employees
    listEmployees(companyId)
      .then(emps => { if (seqRef.current.employees === seq) setEmployees(emps) })
      .catch(() => { /* keep previous employees on refetch error */ })
  }, [companyId])

  // Load task board
  const loadTaskBoard = useCallback(async () => {
    const seq = ++seqRef.current.tasks
    setTaskBoardLoading(true)
    try {
      const board = await getTaskBoard(companyId)
      if (seqRef.current.tasks !== seq) return
      setTaskBoard(board); setTaskBoardError(null)
    } catch (err) {
      if (seqRef.current.tasks === seq) setTaskBoardError(friendlyError(err, t("فشل تحميل لوحة المهام")))
    } finally {
      if (seqRef.current.tasks === seq) setTaskBoardLoading(false)
    }
  }, [companyId])

  useEffect(() => {
    if (activeTab === 'tasks') loadTaskBoard()
  }, [activeTab, loadTaskBoard])

  // Load memory board
  const loadMemoryBoard = useCallback(async () => {
    const seq = ++seqRef.current.memory
    setMemoryLoading(true)
    try {
      const cards = await getMemoryBoard(companyId, selectedEmployeeId || undefined)
      if (seqRef.current.memory !== seq) return
      setMemoryCards(cards); setMemoryError(null)
    } catch (err) {
      if (seqRef.current.memory === seq) setMemoryError(friendlyError(err, t("فشل تحميل لوحة الذاكرة")))
    } finally {
      if (seqRef.current.memory === seq) setMemoryLoading(false)
    }
  }, [companyId, selectedEmployeeId])

  useEffect(() => {
    if (activeTab === 'memory') loadMemoryBoard()
  }, [activeTab, loadMemoryBoard, selectedEmployeeId])

  // Load hiring requests
  const loadHiringRequests = useCallback(async () => {
    const seq = ++seqRef.current.hr
    setHrLoading(true)
    try {
      const requests = await listHiringRequests(companyId)
      if (seqRef.current.hr !== seq) return
      setHiringRequests(requests); setHrError(null)
    } catch (err) {
      if (seqRef.current.hr === seq) setHrError(friendlyError(err, t("فشل تحميل طلبات التوظيف")))
    } finally {
      if (seqRef.current.hr === seq) setHrLoading(false)
    }
  }, [companyId])

  useEffect(() => {
    if (activeTab === 'hr') loadHiringRequests()
  }, [activeTab, loadHiringRequests])

  // Load proposals
  const loadProposals = useCallback(async () => {
    const seq = ++seqRef.current.proposals
    setProposalsLoading(true)
    try {
      const props = await listProposals(companyId)
      if (seqRef.current.proposals !== seq) return
      setProposals(props); setProposalsError(null)
    } catch (err) {
      if (seqRef.current.proposals === seq) setProposalsError(friendlyError(err, t("فشل تحميل المقترحات")))
    } finally {
      if (seqRef.current.proposals === seq) setProposalsLoading(false)
    }
  }, [companyId])

  useEffect(() => {
    if (activeTab === 'proposals') loadProposals()
  }, [activeTab, loadProposals])

  // Task Board Actions
  const handleMoveCard = async (card: BoardCardPublic, newColumn: string) => {
    const restoreFocus = focusWasInCard(card.id)
    try {
      await updateBoardCard(companyId, card.id, { column: newColumn })
      setTaskBoard(prev => {
        if (!prev) return null
        return {
          ...prev,
          columns: prev.columns.map(col => ({
            ...col,
            cards: col.column === card.column
              ? col.cards.filter(c => c.id !== card.id)
              : col.column === newColumn
                ? [...col.cards, { ...card, column: newColumn }].sort((a, b) => a.position - b.position)
                : col.cards,
          })),
        }
      })
      if (restoreFocus) focusAfterRender(`[data-card-id="${card.id}"]`)
    } catch (err) {
      setTaskBoardError(friendlyError(err, t("فشل نقل البطاقة")))
      loadTaskBoard()
    }
  }

  const handleCreateCard = async () => {
    // Guard against double-clicks: the modal stays open until the
    // request lands, so a second click used to create a twin card
    // (sweep 2026-12-28 20:54, reproduced live).
    if (creatingCard) return
    if (!addCardTitle.trim()) { setAddCardError(t("أدخل عنوان البطاقة")); document.getElementById('add-card-title-input')?.focus(); return }
    setCreatingCard(true)
    try {
      setAddCardError(null)
      const data: BoardCardCreate = {
        board: 'tasks',
        column: addCardColumn,
        title: addCardTitle.trim(),
        body: addCardBody.trim() || undefined,
        position: 0,
      }
      const card = await createBoardCard(companyId, data)
      notify('success', t("تمت إضافة البطاقة"))
      setTaskBoard(prev => {
        if (!prev) return null
        return {
          ...prev,
          columns: prev.columns.map(col =>
            col.column === addCardColumn
              ? { ...col, cards: [...col.cards, card].sort((a, b) => a.position - b.position) }
              : col
          ),
        }
      })
      setShowAddCard(false)
      // The modal unmounts with focus inside it; land on the new
      // card instead of dropping focus to <body>.
      focusAfterRender(`[data-card-id="${card.id}"]`)
      setAddCardTitle('')
      setAddCardBody('')
      setAddCardColumn('planned')
    } catch (err) {
      setAddCardError(friendlyError(err, t("فشل إنشاء البطاقة")))
    } finally {
      setCreatingCard(false)
    }
  }

  const handleSaveCardEdit = async (card: BoardCardPublic) => {
    if (savingCard || !editCardTitle.trim()) return
    setSavingCard(true)
    try {
      const updated = await updateBoardCard(companyId, card.id, {
        title: editCardTitle.trim(),
        body: editCardBody.trim(),
      })
      setTaskBoard(prev => prev ? {
        ...prev,
        columns: prev.columns.map(col => ({
          ...col,
          cards: col.cards.map(c => c.id === card.id ? { ...c, ...updated } : c),
        })),
      } : prev)
      setEditingCardId(null)
      focusAfterRender(`[data-card-id="${card.id}"]`)
    } catch (err) {
      setTaskBoardError(friendlyError(err, t("فشل تحديث البطاقة")))
    } finally {
      setSavingCard(false)
    }
  }

  const handleDeleteCard = (card: BoardCardPublic) => {
    // Undoable delete (feature 5): hidden now, API delete sent only
    // after the undo window; Undo cancels before anything is deleted.
    const restoreFocus = focusWasInCard(card.id)
    setTaskBoard(prev => {
      if (!prev) return null
      return {
        ...prev,
        columns: prev.columns.map(col => ({
          ...col,
          cards: col.cards.filter(c => c.id !== card.id),
        })),
      }
    })
    undoableDelete({
      message: t("حُذفت البطاقة «{0}».", { 0: card.title }),
      commit: () => deleteBoardCard(companyId, card.id),
      // Re-insert only this card: restoring a whole-board snapshot
      // would wipe cards created/moved during the undo window.
      onRestore: () => setTaskBoard(prev => {
        if (!prev) return prev
        if (prev.columns.some(col => col.cards.some(c => c.id === card.id))) return prev
        return {
          ...prev,
          columns: prev.columns.map(col =>
            col.column === card.column
              ? { ...col, cards: [...col.cards, card].sort((a, b) => a.position - b.position) }
              : col),
        }
      }),
    })
    if (restoreFocus) focusAfterRender(`[data-add-card-column="${card.column}"]`)
  }

  // HR Board Actions
  const handleCreateHiringRequest = async () => {
    if (!hiringTitle.trim() || !hiringRole.trim()) { setHiringError(t("أدخل عنوان طلب التوظيف والدور")); document.getElementById(!hiringTitle.trim() ? 'hiring-title' : 'hiring-role')?.focus(); return }
    try {
      setHiringError(null)
      const hr = await createHiringRequest(companyId, {
        title: hiringTitle.trim(),
        role_needed: hiringRole.trim(),
        department_id: hiringDeptId || undefined,
        justification: hiringJustification.trim() || undefined,
      })
      setHiringRequests(prev => [hr, ...prev.filter(x => x.id !== hr.id)])
      notify('success', t("تم إرسال طلب التوظيف"))
      setShowCreateHiring(false)
      setHiringTitle('')
      setHiringRole('')
      setHiringDeptId('')
      setHiringJustification('')
    } catch (err) {
      setHiringError(friendlyError(err, t("فشل إنشاء طلب التوظيف")))
    }
  }

  const handlePropose = async (hrId: string) => {
    try {
      const hr = await proposeHiringRequest(companyId, hrId)
      setHiringRequests(hiringRequests.map(r => r.id === hrId ? hr : r))
    } catch (err) {
      setHrError(friendlyError(err, t("فشل إنشاء المقترح")))
    }
  }

  const handleApprove = async (hrId: string) => {
    try {
      const hr = await approveHiringRequest(companyId, hrId)
      setHiringRequests(hiringRequests.map(r => r.id === hrId ? hr : r))
    } catch (err) {
      setHrError(friendlyError(err, t("فشل الموافقة على طلب التوظيف")))
    }
  }

  const handleReject = async (hrId: string) => {
    try {
      const hr = await rejectHiringRequest(companyId, hrId)
      setHiringRequests(hiringRequests.map(r => r.id === hrId ? hr : r))
    } catch (err) {
      setHrError(friendlyError(err, t("فشل رفض طلب التوظيف")))
    }
  }

  // Proposals Actions
  const handleDecideProposal = async (proposalId: string, decision: 'approve' | 'reject' | 'forward') => {
    try {
      const prop = await decideProposal(companyId, proposalId, { decision })
      setProposals(prev => prev.map(p => p.id === proposalId ? prop : p))
    } catch (err) {
      setProposalsError(friendlyError(err, t("فشل اتخاذ القرار")))
    }
  }

  // Task Board Render
  const renderTaskBoard = () => {
    if (taskBoardLoading && !taskBoard) return <div className="section-loading" role="status">{t("جاري تحميل لوحة المهام...")}</div>
    if (!taskBoard) return taskBoardError ? (
      <div className="error-message error-state" role="alert"><span>{taskBoardError}</span>
        <button type="button" className="btn btn-secondary btn-sm" onClick={loadTaskBoard}>{t("إعادة المحاولة")}</button></div>
    ) : null

    return (
      <div className="board-kanban" style={{ display: 'flex', gap: 'var(--spacing-md)', overflowX: 'auto', padding: 'var(--spacing-sm)', minHeight: '500px' }} tabIndex={0} aria-label={t("اللوحات")}>
        {getColumnOrder().map(columnKey => {
          const column = taskBoard.columns.find(c => c.column === columnKey)
          if (!column) return null
          return (
            <div key={columnKey} className="board-column" data-board-column={columnKey}
              onDragOver={e => { if (dragCardId) { e.preventDefault(); setDropColumn(columnKey) } }}
              onDragLeave={() => setDropColumn(prev => prev === columnKey ? null : prev)}
              onDrop={e => {
                e.preventDefault()
                const cardId = e.dataTransfer.getData('text/plain') || dragCardId
                setDragCardId(null); setDropColumn(null)
                const card = taskBoard.columns.flatMap(c => c.cards).find(c => c.id === cardId)
                if (card && !isTaskGenerated(card) && card.column !== columnKey) void handleMoveCard(card, columnKey)
              }}
              style={{
              outline: dropColumn === columnKey ? '2px dashed var(--color-primary)' : undefined,
              outlineOffset: -2,
              flex: '1 0 min(300px, 82vw)',
              minWidth: 'min(280px, 82vw)',
              backgroundColor: 'var(--color-bg-secondary)',
              borderRadius: 'var(--border-radius)',
              padding: 'var(--spacing-md)',
              display: 'flex',
              flexDirection: 'column',
              minHeight: '400px',
            }}>
              <div style={{
                display: 'flex',
                justifyContent: 'space-between',
                alignItems: 'center',
                marginBottom: 'var(--spacing-md)',
                paddingBottom: 'var(--spacing-sm)',
                borderBottom: '2px solid var(--color-border)',
              }}>
                <h4 style={{ margin: 0, display: 'flex', alignItems: 'center', gap: 'var(--spacing-sm)' }}>
                  {getColumnTitle(columnKey)}
                  <span className="status-badge" style={{
                    backgroundColor: columnKey === 'planned' ? '#96600a' :
                                   columnKey === 'in_progress' ? '#0e7490' : '#146c43',
                    // Dark badge backgrounds need light text: the
                    // inherited ink made the count unreadable
                    // (sweep 2026-12-29 09:54).
                    color: '#fff',
                    fontSize: '0.82rem',
                    padding: '2px 8px',
                  }}>{column.cards.length}</span>
                </h4>
                {canManage(myRole) && (
                  <button
                    className="btn btn-primary"
                    data-add-card-column={columnKey}
                    onClick={() => { setAddCardColumn(columnKey); setShowAddCard(true); }}
                    style={{ fontSize: '0.82rem', padding: 'var(--spacing-xs) var(--spacing-sm)' }}
                  >
                    {t("+ بطاقة")}
                  </button>
                )}
              </div>
              <div style={{ flex: 1, display: 'flex', flexDirection: 'column', gap: 'var(--spacing-sm)', minHeight: '200px' }}>
                {column.cards.length === 0 ? (
                  <div style={{
                    flex: 1,
                    display: 'flex',
                    flexDirection: 'column',
                    alignItems: 'center',
                    justifyContent: 'center',
                    color: 'var(--color-text-secondary)',
                    fontSize: '0.875rem',
                    padding: 'var(--spacing-lg)',
                    border: '2px dashed var(--color-border)',
                    borderRadius: 'var(--border-radius)',
                    textAlign: 'center',
                  }}>
                    {t("لا توجد بطاقات")}
                  </div>
                ) : (
                  column.cards.map((card, index) => (
                    <div key={card.id} className="board-card" data-card-id={card.id} tabIndex={-1}
                      draggable={!isTaskGenerated(card) && editingCardId !== card.id}
                      onDragStart={e => { setDragCardId(card.id); e.dataTransfer.setData('text/plain', card.id); e.dataTransfer.effectAllowed = 'move' }}
                      onDragEnd={() => { setDragCardId(null); setDropColumn(null) }}
                      style={{
                      cursor: isTaskGenerated(card) ? undefined : 'grab',
                      opacity: dragCardId === card.id ? 0.55 : undefined,
                      backgroundColor: 'var(--color-bg-primary)',
                      border: '1px solid var(--color-border)',
                      borderRadius: 'var(--border-radius)',
                      padding: 'var(--spacing-md)',
                      boxShadow: 'var(--shadow-sm)',
                      animation: `fadeSlideIn 0.3s ease-out ${index * 0.03}s both`,
                    }}>
                      {editingCardId === card.id ? (
                        <div>
                          <div className="form-group">
                            <label htmlFor={`edit-card-title-${card.id}`}>{t("العنوان *")}</label>
                            <input id={`edit-card-title-${card.id}`} type="text" value={editCardTitle} onChange={e => setEditCardTitle(e.target.value)} autoFocus
                              aria-describedby={!editCardTitle.trim() ? `edit-card-title-hint-${card.id}` : undefined} />
                            {!editCardTitle.trim() && (
                              <p id={`edit-card-title-hint-${card.id}`} className="muted" role="status" style={{ margin: '6px 0 0' }}>
                                {t("لا يمكن ترك هذا الحقل فارغًا.")}
                              </p>
                            )}
                          </div>
                          <div className="form-group">
                            <label htmlFor={`edit-card-body-${card.id}`}>{t("الوصف")}</label>
                            <textarea id={`edit-card-body-${card.id}`} value={editCardBody} onChange={e => setEditCardBody(e.target.value)} rows={3} />
                          </div>
                          <div style={{ display: 'flex', gap: 'var(--spacing-xs)', flexWrap: 'wrap' }}>
                            <button className="btn btn-primary" disabled={savingCard || !editCardTitle.trim()} onClick={() => handleSaveCardEdit(card)} style={{ fontSize: '0.82rem', padding: '2px 8px' }}>{t("حفظ")}</button>
                            <button className="btn btn-secondary" onClick={() => setEditingCardId(null)} style={{ fontSize: '0.82rem', padding: '2px 8px' }}>{t("إلغاء")}</button>
                          </div>
                        </div>
                      ) : (
                        <>
                          <h5 style={{ margin: '0 0 var(--spacing-xs)', fontSize: '0.875rem' }}>{card.title}</h5>
                          {card.body && (
                            <p style={{ margin: '0 0 var(--spacing-sm)', fontSize: '0.82rem', color: 'var(--color-text-secondary)', lineHeight: 1.4 }}>
                              {card.body}
                            </p>
                          )}
                        </>
                      )}
                      {card.task_id && (
                        <span className="status-badge status-warning" style={{ fontSize: '0.82rem' }}>{t("مهمة حقيقية")}</span>
                      )}
                      <div style={{
                        display: 'flex',
                        justifyContent: 'space-between',
                        alignItems: 'center',
                        flexWrap: 'wrap',
                        gap: 'var(--spacing-xs)',
                        marginTop: 'var(--spacing-sm)',
                        paddingTop: 'var(--spacing-sm)',
                        borderTop: '1px solid var(--color-border)',
                        fontSize: '0.82rem',
                        color: 'var(--color-text-secondary)',
                      }}>
                        {card.employee_id && <span>{employees.find(e => e.id === card.employee_id)?.name || t("الموظف")}</span>}
                        {/* Wrap: two move buttons + Edit + Delete are
                            wider than a narrow column card and used to
                            spill past the card border (sweep
                            2026-12-30 01:54). */}
                        <div style={{ display: 'flex', gap: 'var(--spacing-xs)', flexWrap: 'wrap' }}>
                          {/* Task-generated cards follow the task's status;
                              the backend rejects moving them (sweep
                              2026-12-28: move PATCH 404'd on task_<id>).
                              Only manual cards get move buttons, like
                              delete below. */}
                          {!isTaskGenerated(card) && getColumnOrder().filter(c => c !== card.column).map(col => (
                            <button
                              key={col}
                              className="btn btn-secondary"
                              onClick={() => handleMoveCard(card, col)}
                              style={{ fontSize: '0.82rem', padding: '2px 8px' }}
                            >
                              → {getColumnTitle(col)}
                            </button>
                          ))}
                          {!isTaskGenerated(card) && canManage(myRole) && editingCardId !== card.id && (
                            <button
                              className="btn btn-secondary"
                              onClick={() => { setEditingCardId(card.id); setEditCardTitle(card.title); setEditCardBody(card.body || '') }}
                              style={{ fontSize: '0.82rem', padding: '2px 8px' }}
                            >
                              {t("تعديل")}
                            </button>
                          )}
                          {!isTaskGenerated(card) && canManage(myRole) && (
                            <button
                              className="btn btn-danger"
                              onClick={() => handleDeleteCard(card)}
                              style={{ fontSize: '0.82rem', padding: '2px 8px' }}
                            >
                              {t("حذف")}
                            </button>
                          )}
                        </div>
                      </div>
                    </div>
                  ))
                )}
              </div>
            </div>
          )
        })}
      </div>
    )
  }

  // Memory Board Render
  const renderMemoryBoard = () => {
    if (memoryLoading && memoryCards.length === 0) return <div className="section-loading" role="status">{t("جاري تحميل لوحة الذاكرة...")}</div>

    // Group by column
    const columns: Record<string, BoardCardPublic[]> = {}
    memoryCards.forEach(card => {
      if (!columns[card.column]) columns[card.column] = []
      columns[card.column].push(card)
    })

    return (
      <div style={{ marginBottom: 'var(--spacing-lg)' }}>
        <div style={{ display: 'flex', gap: 'var(--spacing-md)', flexWrap: 'wrap', alignItems: 'center', marginBottom: 'var(--spacing-md)' }}>
          <label style={{ display: 'flex', alignItems: 'center', gap: 'var(--spacing-sm)', fontSize: '0.875rem' }}>
            {t("تصفية بموظف:")}
            <select
              value={selectedEmployeeId || ''}
              onChange={e => setSelectedEmployeeId(e.target.value || null)}
              style={{ padding: 'var(--spacing-xs) var(--spacing-sm)', borderRadius: 'var(--border-radius)', border: '1px solid var(--color-border)' }}
            >
              <option value="">{t("— جميع الموظفين —")}</option>
              {employees.map(emp => (
                <option key={emp.id} value={emp.id}>{emp.name} ({emp.role})</option>
              ))}
            </select>
          </label>
          {selectedEmployeeId && (
            <button className="btn btn-secondary" onClick={() => setSelectedEmployeeId(null)} style={{ fontSize: '0.82rem' }}>
              {t("مسح التصفية")}
            </button>
          )}
        </div>

        <div className="board-kanban" style={{ display: 'flex', gap: 'var(--spacing-md)', overflowX: 'auto', padding: 'var(--spacing-sm)' }} tabIndex={0} aria-label={t("اللوحات")}>
          {Object.entries(columns).map(([colName, cards]) => (
            <div key={colName} className="board-column" style={{ flex: '1 0 min(300px, 82vw)', minWidth: 'min(280px, 82vw)' }}>
              <h4 style={{ marginBottom: 'var(--spacing-sm)', display: 'flex', alignItems: 'center', gap: 'var(--spacing-sm)' }}>
                {colName}
                <span className="status-badge" style={{ fontSize: '0.82rem' }}>{cards.length}</span>
              </h4>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--spacing-sm)' }}>
                {cards.map((card, index) => (
                  <div key={card.id} className="board-card" style={{
                    backgroundColor: 'var(--color-bg-primary)',
                    border: '1px solid var(--color-border)',
                    borderRadius: 'var(--border-radius)',
                    padding: 'var(--spacing-md)',
                    boxShadow: 'var(--shadow-sm)',
                    animation: `fadeSlideIn 0.3s ease-out ${index * 0.03}s both`,
                  }}>
                    <h5 style={{ margin: '0 0 var(--spacing-xs)', fontSize: '0.875rem' }}>{card.title}</h5>
                    {card.body && (
                      <p style={{ margin: '0 0 var(--spacing-sm)', fontSize: '0.82rem', color: 'var(--color-text-secondary)', lineHeight: 1.4 }}>
                        {card.body}
                      </p>
                    )}
                    <div style={{ fontSize: '0.82rem', color: 'var(--color-text-secondary)' }}>
                      {card.memory_id ? t("الذاكرة") : t("بطاقة يدوية")}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          ))}
        </div>
      </div>
    )
  }

  // HR Board Render
  const renderHRBoard = () => {
    if (hrLoading && hiringRequests.length === 0) return <div className="section-loading" role="status">{t("جاري تحميل طلبات التوظيف...")}</div>

    const STATUS_LABELS: Record<string, string> = {
      open: t("مفتوح"),
      proposed: t("مقترح"),
      approved: t("موافق عليه"),
      rejected: t("مرفوض"),
      hired: t("تم التعيين"),
    }

    const STATUS_COLORS: Record<string, string> = {
      open: '#96600a',
      proposed: '#0e7490',
      approved: '#146c43',
      rejected: '#dc2626',
      hired: '#7c3aed',
    }

    return (
      <div>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 'var(--spacing-lg)' }}>
          <h3>{t("طلبات التوظيف")}</h3>
          {canManage(myRole) && (
            <button className="btn btn-primary" onClick={() => setShowCreateHiring(true)}>
              {t("طلب توظيف جديد")}
            </button>
          )}
        </div>

        {showCreateHiring && (
          <div className="modal-overlay" onClick={() => setShowCreateHiring(false)} role="dialog" aria-modal="true" aria-labelledby="create-hiring-title">
            <div className="card modal-card" onClick={e => e.stopPropagation()} style={{ maxWidth: '500px' }}>
              <h3 id="create-hiring-title">{t("طلب توظيف جديد")}</h3>
              {hiringError && <div className="error-message small">{hiringError}</div>}
              <div className="form-group">
                <label htmlFor="hiring-title">{t("عنوان الطلب *")}</label>
                <input id="hiring-title" type="text" value={hiringTitle} onChange={e => setHiringTitle(e.target.value)} placeholder={t("مثال: توظيف مطور واجهات أمامية")} autoFocus />
              </div>
              <div className="form-group">
                <label htmlFor="hiring-role">{t("الدور المطلوب *")}</label>
                <input id="hiring-role" type="text" value={hiringRole} onChange={e => setHiringRole(e.target.value)} placeholder={t("مثال: Frontend Developer")} />
              </div>
              <div className="form-group">
                <label htmlFor="hiring-dept">{t("القسم")}</label>
                <select id="hiring-dept" value={hiringDeptId} onChange={e => setHiringDeptId(e.target.value)} style={{ width: '100%' }}>
                  <option value="">{t("— لا يوجد —")}</option>
                </select>
              </div>
              <div className="form-group">
                <label htmlFor="hiring-justification">{t("السبب")}</label>
                <textarea id="hiring-justification" value={hiringJustification} onChange={e => setHiringJustification(e.target.value)} rows={3} placeholder={t("سبب الحاجة لهذا الموظف")} />
              </div>
              <div className="modal-actions">
                <button className="btn btn-secondary" onClick={() => setShowCreateHiring(false)}>{t("إلغاء")}</button>
                <button className="btn btn-primary" onClick={handleCreateHiringRequest}>{t("إنشاء")}</button>
              </div>
            </div>
          </div>
        )}

        {hiringRequests.length === 0 ? (
          <p style={{ color: 'var(--color-text-secondary)', textAlign: 'center', padding: 'var(--spacing-xl)' }}>{t("لا توجد طلبات توظيف")}</p>
        ) : (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--spacing-md)' }}>
            {hiringRequests.map((hr, index) => (
              <div key={hr.id} className="card" style={{
                borderLeft: `4px solid ${STATUS_COLORS[hr.status] || '#64748b'}`,
                animation: `fadeSlideIn 0.3s ease-out ${index * 0.05}s both`,
              }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: 'var(--spacing-sm)' }}>
                  <div>
                    <h4 style={{ margin: '0 0 var(--spacing-xs)' }}>{hr.title}</h4>
                    <p style={{ margin: 0, color: 'var(--color-text-secondary)', fontSize: '0.875rem' }}>{t("الدور:") + ' '}{hr.role_needed}</p>
                  </div>
                  <span className="status-badge" style={{ backgroundColor: STATUS_COLORS[hr.status] || '#64748b', color: '#fff', fontSize: '0.82rem' }}>
                    {STATUS_LABELS[hr.status] || hr.status}
                  </span>
                </div>
                {hr.justification && (
                  <p style={{ margin: '0 0 var(--spacing-sm)', color: 'var(--color-text-secondary)', fontSize: '0.875rem' }}>{hr.justification}</p>
                )}
                {hr.proposed_name && (
                  <div style={{ backgroundColor: 'var(--color-bg-secondary)', padding: 'var(--spacing-sm)', borderRadius: 'var(--border-radius)', marginBottom: 'var(--spacing-sm)', fontSize: '0.875rem' }}>
                    <strong>{t("المقترح:")}</strong> {hr.proposed_name} {t("— الرتبة:") + ' '}{hr.proposed_rank}
                  </div>
                )}
                <div style={{ display: 'flex', gap: 'var(--spacing-sm)', flexWrap: 'wrap' }}>
                  {hr.status === 'open' && canManage(myRole) && (
                    <button className="btn btn-primary" onClick={() => handlePropose(hr.id)} style={{ fontSize: '0.82rem' }}>{t("إنشاء مقترح")}</button>
                  )}
                  {hr.status === 'proposed' && canApprove(myRole) && (
                    <>
                      <button className="btn btn-success" onClick={() => handleApprove(hr.id)} style={{ fontSize: '0.82rem' }}>{t("موافقة وتعيين")}</button>
                      <button className="btn btn-danger" onClick={() => handleReject(hr.id)} style={{ fontSize: '0.82rem' }}>{t("رفض")}</button>
                    </>
                  )}
                  {hr.status === 'hired' && (
                    <span className="status-badge status-completed" style={{ fontSize: '0.82rem' }}>{t("تم التعيين:")} {employees.find(e => e.id === hr.approved_employee_id)?.name || hr.proposed_name || ''}</span>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    )
  }

  // Proposals Inbox Render
  const renderProposalsInbox = () => {
    if (proposalsLoading && proposals.length === 0) return <div className="section-loading" role="status">{t("جاري تحميل المقترحات...")}</div>

    const STATUS_LABELS: Record<string, string> = {
      pending: t("قيد المراجعة"),
      forwarded: t("مُحول"),
      approved: t("موافق عليه"),
      rejected: t("مرفوض"),
      executed: t("تم التنفيذ"),
    }

    const STATUS_COLORS: Record<string, string> = {
      pending: '#96600a',
      forwarded: '#0e7490',
      approved: '#146c43',
      rejected: '#dc2626',
      executed: '#7c3aed',
    }

    return (
      <div>
        <h3>{t("صندوق المقترحات الواردة")}</h3>
        {proposals.length === 0 ? (
          <p style={{ color: 'var(--color-text-secondary)', textAlign: 'center', padding: 'var(--spacing-xl)' }}>{t("لا توجد مقترحات")}</p>
        ) : (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--spacing-md)' }}>
            {proposals.map((prop, index) => (
              <div key={prop.id} className="card" style={{
                borderLeft: `4px solid ${STATUS_COLORS[prop.status] || '#64748b'}`,
                animation: `fadeSlideIn 0.3s ease-out ${index * 0.05}s both`,
              }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: 'var(--spacing-sm)' }}>
                  <div>
                    <h4 style={{ margin: '0 0 var(--spacing-xs)' }}>{t("إجراء:") + ' '}{prop.action}</h4>
                    <p style={{ margin: 0, color: 'var(--color-text-secondary)', fontSize: '0.875rem' }}>{t("من موظف:")} {employees.find(e => e.id === prop.from_employee_id)?.name || t("الموظف")}</p>
                  </div>
                  <span className="status-badge" style={{ backgroundColor: STATUS_COLORS[prop.status] || '#64748b', color: '#fff', fontSize: '0.82rem' }}>
                    {STATUS_LABELS[prop.status] || prop.status}
                  </span>
                </div>
                <details style={{ marginBottom: 'var(--spacing-sm)' }}>
                  <summary style={{ cursor: 'pointer', color: 'var(--color-primary)', fontSize: '0.875rem' }}>{t("عرض البيانات")}</summary>
                  <pre style={{ marginTop: 'var(--spacing-sm)', fontSize: '0.82rem', backgroundColor: 'var(--color-bg-secondary)', padding: 'var(--spacing-sm)', borderRadius: 'var(--border-radius)', overflowX: 'auto' }}>
                    {prop.payload}
                  </pre>
                </details>
                {prop.history && prop.history !== '[]' && (
                  <details>
                    <summary style={{ cursor: 'pointer', color: 'var(--color-primary)', fontSize: '0.875rem' }}>{t("سلسلة الموافقة")}</summary>
                    <pre style={{ marginTop: 'var(--spacing-sm)', fontSize: '0.82rem', backgroundColor: 'var(--color-bg-secondary)', padding: 'var(--spacing-sm)', borderRadius: 'var(--border-radius)', overflowX: 'auto' }}>
                      {prop.history}
                    </pre>
                  </details>
                )}
                {prop.status === 'pending' && (
                  <div style={{ display: 'flex', gap: 'var(--spacing-sm)' }}>
                    <button className="btn btn-success" onClick={() => handleDecideProposal(prop.id, 'approve')} style={{ fontSize: '0.82rem' }}>{t("موافقة")}</button>
                    <button className="btn btn-danger" onClick={() => handleDecideProposal(prop.id, 'reject')} style={{ fontSize: '0.82rem' }}>{t("رفض")}</button>
                    <button className="btn btn-secondary" onClick={() => handleDecideProposal(prop.id, 'forward')} style={{ fontSize: '0.82rem' }}>{t("تحويل")}</button>
                  </div>
                )}
              </div>
            ))}
          </div>
        )}
      </div>
    )
  }

  if (taskBoardLoading && activeTab === 'tasks' && !taskBoard) {
    return <div className="section-loading" role="status">{t("جاري التحميل...")}</div>
  }

  return (
    <section className="section boards-section">
      <div className="section-header">
        <h2>{t("اللوحات")}</h2>
      </div>

      {/* Tab Navigation */}
      <div className="board-tabs" role="tablist" aria-label={t("اللوحات")}
        onKeyDown={e => {
          const tabs = Array.from(e.currentTarget.querySelectorAll<HTMLElement>('[role="tab"]'))
          const idx = tabs.indexOf(document.activeElement as HTMLElement)
          if (idx === -1) return
          const rtl = document.documentElement.dir === 'rtl'
          let next: number | null = null
          if (e.key === 'ArrowRight') next = idx + (rtl ? -1 : 1)
          else if (e.key === 'ArrowLeft') next = idx + (rtl ? 1 : -1)
          else if (e.key === 'Home') next = 0
          else if (e.key === 'End') next = tabs.length - 1
          if (next === null) return
          e.preventDefault()
          const clamped = Math.max(0, Math.min(tabs.length - 1, next))
          tabs[clamped].focus()
          setActiveTab((['tasks', 'memory', 'hr', 'proposals'] as const)[clamped])
        }}
        style={{
        display: 'flex',
        flexWrap: 'wrap',
        gap: 'var(--spacing-sm)',
        marginBottom: 'var(--spacing-lg)',
        borderBottom: '2px solid var(--color-border)',
        paddingBottom: 'var(--spacing-sm)',
      }}>
        <button
          role="tab" aria-selected={activeTab === 'tasks'}
          className={`btn ${activeTab === 'tasks' ? 'btn-primary' : 'btn-secondary'}`}
          onClick={() => setActiveTab('tasks')}
          style={{ padding: 'var(--spacing-sm) var(--spacing-md)' }}
        >
          {t("المهام (كانبان)")}
        </button>
        <button
          role="tab" aria-selected={activeTab === 'memory'}
          className={`btn ${activeTab === 'memory' ? 'btn-primary' : 'btn-secondary'}`}
          onClick={() => setActiveTab('memory')}
          style={{ padding: 'var(--spacing-sm) var(--spacing-md)' }}
        >
          {t("الذاكرة")}
        </button>
        <button
          role="tab" aria-selected={activeTab === 'hr'}
          className={`btn ${activeTab === 'hr' ? 'btn-primary' : 'btn-secondary'}`}
          onClick={() => setActiveTab('hr')}
          style={{ padding: 'var(--spacing-sm) var(--spacing-md)' }}
        >
          {t("الموارد البشرية")}
        </button>
        <button
          role="tab" aria-selected={activeTab === 'proposals'}
          className={`btn ${activeTab === 'proposals' ? 'btn-primary' : 'btn-secondary'}`}
          onClick={() => setActiveTab('proposals')}
          style={{ padding: 'var(--spacing-sm) var(--spacing-md)' }}
        >
          {t("المقترحات")}
        </button>
      </div>

      {(() => {
        const err = activeTab === 'tasks' ? taskBoardError : activeTab === 'memory' ? memoryError
          : activeTab === 'hr' ? hrError : proposalsError
        const retry = activeTab === 'tasks' ? loadTaskBoard : activeTab === 'memory' ? loadMemoryBoard
          : activeTab === 'hr' ? loadHiringRequests : loadProposals
        const hasData = activeTab === 'tasks' ? !!taskBoard : activeTab === 'memory' ? memoryCards.length > 0
          : activeTab === 'hr' ? hiringRequests.length > 0 : proposals.length > 0
        return err && hasData ? (
          <div className="error-message error-state" role="alert"><span>{err}</span>
            <button type="button" className="btn btn-secondary btn-sm" onClick={retry}>{t("إعادة المحاولة")}</button></div>
        ) : err && activeTab !== 'tasks' ? (
          <div className="error-message error-state" role="alert"><span>{err}</span>
            <button type="button" className="btn btn-secondary btn-sm" onClick={retry}>{t("إعادة المحاولة")}</button></div>
        ) : null
      })()}
      {activeTab === 'tasks' && renderTaskBoard()}
      {activeTab === 'memory' && renderMemoryBoard()}
      {activeTab === 'hr' && renderHRBoard()}
      {activeTab === 'proposals' && renderProposalsInbox()}

      {/* Add Card Modal */}
      {showAddCard && (
        <div className="modal-overlay" onClick={closeAddCard} role="dialog" aria-modal="true" aria-labelledby="add-card-title">
          <div className="card modal-card" onClick={e => e.stopPropagation()} style={{ maxWidth: '500px' }}>
            <h3 id="add-card-title">{t("إضافة بطاقة يدوية")}</h3>
            {addCardError && <div className="error-message small">{addCardError}</div>}
            <div className="form-group">
              <label htmlFor="add-card-column">{t("العمود")}</label>
              <select id="add-card-column" value={addCardColumn} onChange={e => setAddCardColumn(e.target.value)} style={{ width: '100%' }}>
                {getColumnOrder().map(col => (
                  <option key={col} value={col}>{getColumnTitle(col)}</option>
                ))}
              </select>
            </div>
            <div className="form-group">
              <label htmlFor="add-card-title-input">{t("العنوان *")}</label>
              <input id="add-card-title-input" type="text" value={addCardTitle} onChange={e => setAddCardTitle(e.target.value)} placeholder={t("عنوان البطاقة")} autoFocus />
            </div>
            <div className="form-group">
              <label htmlFor="add-card-body">{t("الوصف")}</label>
              <textarea id="add-card-body" value={addCardBody} onChange={e => setAddCardBody(e.target.value)} rows={3} placeholder={t("تفاصيل البطاقة")} />
            </div>
            <div className="modal-actions">
              <button className="btn btn-secondary" onClick={closeAddCard}>{t("إلغاء")}</button>
              <button className="btn btn-primary" onClick={handleCreateCard} disabled={creatingCard}>{t("إضافة")}</button>
            </div>
          </div>
        </div>
      )}
    </section>
  )
}