import { useState, useEffect, useRef, useCallback } from 'react'
import { notify } from './Toasts'
import { friendlyError } from '../shared/errors'
import {
  listChatThreads,
  getChatThread,
  getThreadMessages,
  postMessage,
  ChatThreadPublic,
  ChatMessagePublic,
  isArabicText,
} from '../api/chat'
import { listEmployees, EmployeePublic } from '../api/employees'
import { executeAgentAction } from '../api/actions'
import { t, formatTime } from '../i18n'
import { draftKey, saveDraft, useDraftState } from '../shared/drafts'
import { avatarInitials } from '../shared/initials'
import { useModalFocus } from '../shared/modalFocus'

interface ChatSectionProps {
  companyId: string
  myRole: string
  userId: string
}

const RANK_LABELS: Record<string, string> = {
  ceo: "الرئيس التنفيذي",
  department_head: "رئيس قسم",
  team_lead: "قائد فريق",
  senior: "كبير",
  member: "عضو",
  intern: "متدرب",
}

export function ChatSection({ companyId, myRole, userId }: ChatSectionProps) {
  const [threads, setThreads] = useState<ChatThreadPublic[]>([])
  const [activeThread, setActiveThread] = useState<ChatThreadPublic | null>(null)
  const [messages, setMessages] = useState<ChatMessagePublic[]>([])
  const [loading, setLoading] = useState(true)
  const [sending, setSending] = useState(false)
  const [error, setError] = useState<string | null>(null)
  // Autosave draft (feature 6), separate per company+user+thread.
  const [newMessage, setNewMessage, messageDraft] = useDraftState<string>(
    draftKey(`chat-${activeThread?.id || 'none'}`, companyId, userId), '',
  )
  const [employees, setEmployees] = useState<EmployeePublic[]>([])
  const [showNewChat, setShowNewChat] = useState(false)
  const newChatOverlayRef = useModalFocus(showNewChat)

  // Escape closes the new-chat dialog like the other sections' modals.
  useEffect(() => {
    if (!showNewChat) return
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') setShowNewChat(false) }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [showNewChat])
  const [selectedEmployeeId, setSelectedEmployeeId] = useState<string | null>(null)

  const activeThreadRef = useRef<ChatThreadPublic | null>(null)
  activeThreadRef.current = activeThread
  const messagesEndRef = useRef<HTMLDivElement>(null)
  const typingTimeoutRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  const [isTyping, setIsTyping] = useState(false)

  // Company switch: clear the previous company's threads/messages at
  // once (the composer draft is keyed per company+thread already).
  useEffect(() => {
    setThreads([])
    setActiveThread(null)
    setMessages([])
    setEmployees([])
    setShowNewChat(false)
    setSelectedEmployeeId(null)
    setError(null)
  }, [companyId])

  // Load employees for new chat and CEO quick actions
  useEffect(() => {
    let alive = true
    const fetchEmployees = async () => {
      try {
        const emps = await listEmployees(companyId)
        if (alive) setEmployees(emps)
      } catch (err) {
        console.error('Failed to load employees:', err)
      }
    }
    fetchEmployees()
    return () => { alive = false }
  }, [companyId])

  // Load threads
  const threadsSeqRef = useRef(0)
  const loadThreads = useCallback(async () => {
    const seq = ++threadsSeqRef.current
    try {
      setLoading(true)
      const ts = await listChatThreads(companyId)
      if (threadsSeqRef.current === seq) setThreads(ts)
    } catch (err) {
      if (threadsSeqRef.current === seq) setError(friendlyError(err, t("فشل تحميل المحادثات")))
    } finally {
      if (threadsSeqRef.current === seq) setLoading(false)
    }
  }, [companyId])

  useEffect(() => {
    loadThreads()
  }, [loadThreads])

  // Load messages when thread changes
  useEffect(() => {
    if (!activeThread) { setMessages([]); return }
    const threadId = activeThread.id
    const embedded = activeThread.messages || []
    if (embedded.length > 0) setMessages(embedded)
    let cancelled = false
    getThreadMessages(companyId, threadId)
      .then(msgs => {
        if (cancelled || activeThreadRef.current?.id !== threadId) return
        // An empty response must not wipe messages already on screen
        // for this thread (stale/partial reads made chats vanish).
        setMessages(prev => (msgs.length > 0 ? msgs : prev.length > 0 ? prev : embedded))
      })
      .catch(() => {
        if (!cancelled && activeThreadRef.current?.id === threadId) {
          setMessages(prev => (prev.length > 0 ? prev : embedded))
        }
      })
    return () => { cancelled = true }
  }, [activeThread, companyId])

  // Scroll to bottom when messages change
  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages])

  // Typing indicator simulation
  const simulateTyping = useCallback(() => {
    setIsTyping(true)
    if (typingTimeoutRef.current) clearTimeout(typingTimeoutRef.current)
    typingTimeoutRef.current = setTimeout(() => setIsTyping(false), 1500 + Math.random() * 1000)
  }, [])

  const handleSendMessage = async () => {
    if (!newMessage.trim() || !activeThread || sending) return

    const content = newMessage.trim()
    const sentCompanyId = companyId
    const sentThread = activeThread
    setNewMessage('')
    messageDraft.clear()
    setSending(true)
    simulateTyping()

    try {
      const reply = await postMessage(sentCompanyId, sentThread.id, content)
      notify('success', t("وصل رد الموظف"))
      // Only paint into the thread/company the message belongs to;
      // the user may have switched while it was sending.
      if (activeThreadRef.current?.id === sentThread.id) {
        setMessages(prev => [...prev, { id: `temp-${Date.now()}`, thread_id: sentThread.id, role: 'user', content, is_visible: true, created_at: new Date().toISOString() }, reply])
        const updatedThread = await getChatThread(sentCompanyId, sentThread.employee_id)
        if (activeThreadRef.current?.id === sentThread.id) {
          setActiveThread(updatedThread)
          setThreads(prev => prev.some(t => t.id === updatedThread.id) ? prev.map(t => t.id === updatedThread.id ? updatedThread : t) : [updatedThread, ...prev])
        }
      }
    } catch (err) {
      // Restore into the original thread's draft, never into whatever
      // composer happens to be open now.
      if (activeThreadRef.current?.id === sentThread.id) setNewMessage(content)
      else saveDraft(draftKey(`chat-${sentThread.id}`, sentCompanyId, userId), content)
      setError(friendlyError(err, t("فشل إرسال الرسالة")))
    } finally {
      setSending(false)
      setIsTyping(false)
      // Mega hunt cycle 8: the composer is disabled while sending,
      // so focus dropped to BODY and the next message needed a
      // click. Return focus to the composer for the same thread.
      if (activeThreadRef.current?.id === sentThread.id) {
        requestAnimationFrame(() => document.getElementById('chat-composer')?.focus())
      }
    }
  }

  const handleKeyDown = (e: React.KeyboardEvent) => {
    // Enter that confirms an IME composition (Arabic/CJK input) must
    // not send the half-composed message.
    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault()
      handleSendMessage()
    }
  }

  // Chat is text-only: pasting/dropping a file used to do nothing at
  // all, silently (real-use sweep 2026-12-29 11:54). Say so plainly
  // instead of letting the user think the image was attached.
  const warnAttachmentsUnsupported = () =>
    notify('info', t("المحادثة نصية فقط: لا يمكن إرفاق صور أو ملفات هنا بعد."))
  const handlePaste = (e: React.ClipboardEvent) => {
    if (e.clipboardData && e.clipboardData.files.length > 0) {
      e.preventDefault()
      warnAttachmentsUnsupported()
    }
  }
  const handleDrop = (e: React.DragEvent) => {
    if (e.dataTransfer && e.dataTransfer.files.length > 0) {
      e.preventDefault()
      warnAttachmentsUnsupported()
    }
  }

  const startNewChat = async (employeeId?: string) => {
    const targetId = employeeId || selectedEmployeeId
    if (!targetId) return
    try {
      const thread = await getChatThread(companyId, targetId)
      setActiveThread(thread)
      setThreads(prev => prev.some(t => t.id === thread.id) ? prev : [thread, ...prev])
      setShowNewChat(false)
      setSelectedEmployeeId(null)
    } catch (err) {
      setError(friendlyError(err, t("فشل بدء المحادثة")))
    }
  }

  // CEO Quick Actions
  const handleQuickAction = async (action: 'hire' | 'department') => {
    if (myRole !== 'owner' && myRole !== 'admin') return
    try {
      const ceoEmployee = employees.find(e => e.rank === 'ceo')
      if (!ceoEmployee) {
        setError(t("لا يوجد موظف برتبة الرئيس التنفيذي"))
        return
      }

      if (action === 'hire') {
        // Create a hiring request via agent action
        await executeAgentAction(companyId, {
          employee_id: ceoEmployee.id,
          action: 'hire_employee',
          payload: { hire_data: { name: 'New Hire', role: 'Developer', rank: 'member' } },
        })
      } else if (action === 'department') {
        await executeAgentAction(companyId, {
          employee_id: ceoEmployee.id,
          action: 'create_department',
          payload: { dept_data: { name: 'New Department' } },
        })
      }
      loadThreads()
    } catch (err) {
      setError(friendlyError(err, t("فشل الإجراء السريع")))
    }
  }

  if (loading && threads.length === 0) {
    return <div className="section-loading">{t("جاري التحميل...")}</div>
  }

  return (
    <section className="section chat-section">
      <div className="section-header">
        <h2>{t("المحادثات")}</h2>
      </div>

      {error && <div className="error-message">{error}</div>}

      <div className="chat-layout" style={{ display: 'flex', gap: 'var(--spacing-lg)', height: 'calc(100vh - 250px)', minHeight: '440px' }}>
        {/* Thread List Sidebar */}
        <aside className="chat-sidebar" style={{
          width: '320px',
          minWidth: '280px',
          backgroundColor: 'var(--color-bg-primary)',
          border: '1px solid var(--color-border)',
          borderRadius: 'var(--border-radius)',
          display: 'flex',
          flexDirection: 'column',
          overflow: 'hidden',
        }}>
          <div style={{
            padding: 'var(--spacing-md)',
            borderBottom: '1px solid var(--color-border)',
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
          }}>
            <h3 style={{ margin: 0 }}>{t("المحادثات")}</h3>
            {canManage(myRole) && (
              <button className="btn btn-primary" onClick={() => setShowNewChat(true)} style={{ fontSize: '0.82rem', padding: 'var(--spacing-xs) var(--spacing-sm)' }}>
                {t("محادثة جديدة")}
              </button>
            )}
          </div>

          {/* CEO Quick Actions */}
          {(myRole === 'owner' || myRole === 'admin') && (
            <div style={{
              padding: 'var(--spacing-md)',
              borderBottom: '1px solid var(--color-border)',
              backgroundColor: 'var(--color-bg-secondary)',
            }}>
              <h4 style={{ margin: '0 0 var(--spacing-sm)', fontSize: '0.82rem', color: 'var(--color-primary)' }}>{t("إجراءات الرئيس التنفيذي السريعة")}</h4>
              <div style={{ display: 'flex', gap: 'var(--spacing-xs)', flexWrap: 'wrap' }}>
                <button className="btn btn-secondary" onClick={() => handleQuickAction('hire')} style={{ fontSize: '0.82rem', padding: 'var(--spacing-xs) var(--spacing-sm)' }}>
                  {t("طلب توظيف")}
                </button>
                <button className="btn btn-secondary" onClick={() => handleQuickAction('department')} style={{ fontSize: '0.82rem', padding: 'var(--spacing-xs) var(--spacing-sm)' }}>
                  {t("قسم جديد")}
                </button>
              </div>
            </div>
          )}

          <div style={{ flex: 1, overflowY: 'auto' }}>
            {threads.length === 0 ? (
              <div style={{ padding: 'var(--spacing-xl)', textAlign: 'center', color: 'var(--color-text-secondary)' }}>
                {t("لا توجد محادثات. ابدأ محادثة جديدة مع موظف.")}
              </div>
            ) : (
              <ul style={{ listStyle: 'none', padding: 0, margin: 0 }}>
                {threads.map(thread => {
                  const employee = employees.find(e => e.id === thread.employee_id)
                  const lastMessage = thread.messages[thread.messages.length - 1]
                  const isActive = activeThread?.id === thread.id
                  return (
                    <li key={thread.id}>
                      <button
                        className={`chat-thread-item ${isActive ? 'active' : ''}`}
                        onClick={() => setActiveThread(thread)}
                        style={{
                          width: '100%',
                          textAlign: 'right',
                          padding: 'var(--spacing-md)',
                          borderBottom: '1px solid var(--color-border)',
                          backgroundColor: isActive ? 'var(--color-bg-secondary)' : 'transparent',
                          borderRight: isActive ? '3px solid var(--color-primary)' : 'none',
                          display: 'flex',
                          flexDirection: 'column',
                          gap: 'var(--spacing-xs)',
                          cursor: 'pointer',
                          transition: 'background-color 0.2s',
                        }}
                      >
                        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
                          <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--spacing-sm)' }}>
                            <span className={`presence-dot ${employee?.status === 'active' ? 'online' : 'offline'}`} style={{
                              width: '10px', height: '10px', borderRadius: '50%',
                              backgroundColor: employee?.status === 'active' ? 'var(--color-success)' : 'var(--color-text-secondary)',
                              animation: employee?.status === 'active' ? 'pulse 2s ease-in-out infinite' : 'none',
                            }}></span>
                            <div>
                              <strong style={{ fontSize: '0.875rem' }}>{employee?.name || t("موظف")}</strong>
                              <br />
                              <span style={{ fontSize: '0.82rem', color: 'var(--color-text-secondary)' }}>
                                {employee ? RANK_LABELS[employee.rank] ? t(RANK_LABELS[employee.rank]) : employee.rank : ''}
                              </span>
                            </div>
                          </div>
                          {thread.last_message_at && (
                            <span style={{ fontSize: '0.82rem', color: 'var(--color-text-secondary)', whiteSpace: 'nowrap' }}>
                              {formatTime(thread.last_message_at)}
                            </span>
                          )}
                        </div>
                        {lastMessage && (
                          <div style={{ fontSize: '0.82rem', color: 'var(--color-text-secondary)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', direction: isArabicText(lastMessage.content) ? 'rtl' : 'ltr' }}>
                            {lastMessage.role === 'user' ? t("أنت:") : lastMessage.role === 'employee' ? t("{0}:", { 0: employee?.name || t("الموظف") }) : t("النظام:")}
                            {' '}
                            {lastMessage.content.slice(0, 50)}
                          </div>
                        )}
                      </button>
                    </li>
                  )
                })}
              </ul>
            )}
          </div>
        </aside>

        {/* Chat Area */}
        <div className="chat-area" style={{ flex: 1, display: 'flex', flexDirection: 'column', backgroundColor: 'var(--color-bg-primary)', border: '1px solid var(--color-border)', borderRadius: 'var(--border-radius)', overflow: 'hidden' }}>
          {activeThread ? (
            <>
              {/* Chat Header */}
              <div style={{
                padding: 'var(--spacing-md)',
                borderBottom: '1px solid var(--color-border)',
                backgroundColor: 'var(--color-bg-secondary)',
                display: 'flex',
                alignItems: 'center',
                gap: 'var(--spacing-md)',
              }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--spacing-sm)' }}>
                  <span className={`presence-dot ${employees.find(e => e.id === activeThread.employee_id)?.status === 'active' ? 'online' : 'offline'}`} style={{
                    width: '12px', height: '12px', borderRadius: '50%',
                    backgroundColor: employees.find(e => e.id === activeThread.employee_id)?.status === 'active' ? 'var(--color-success)' : 'var(--color-text-secondary)',
                    animation: employees.find(e => e.id === activeThread.employee_id)?.status === 'active' ? 'pulse 2s ease-in-out infinite' : 'none',
                  }}></span>
                  <div>
                    <h3 style={{ margin: 0, fontSize: '1rem' }}>{employees.find(e => e.id === activeThread.employee_id)?.name || t("موظف")}</h3>
                    <span style={{ fontSize: '0.82rem', color: 'var(--color-text-secondary)' }}>
                      {employees.find(e => e.id === activeThread.employee_id) ? t(RANK_LABELS[employees.find(e => e.id === activeThread.employee_id)!.rank] || '') : ''}
                    </span>
                  </div>
                </div>
                {isTyping && (
                  <span className="typing-indicator" style={{
                    display: 'flex', alignItems: 'center', gap: '4px',
                    color: 'var(--color-primary)', fontSize: '0.82rem',
                  }}>
                    <span style={{ width: '6px', height: '6px', borderRadius: '50%', backgroundColor: 'currentColor', animation: 'typingBounce 1.4s infinite ease-in-out' }}></span>
                    <span style={{ width: '6px', height: '6px', borderRadius: '50%', backgroundColor: 'currentColor', animation: 'typingBounce 1.4s infinite ease-in-out 0.2s' }}></span>
                    <span style={{ width: '6px', height: '6px', borderRadius: '50%', backgroundColor: 'currentColor', animation: 'typingBounce 1.4s infinite ease-in-out 0.4s' }}></span>
                    <span>{t("يكتب...")}</span>
                  </span>
                )}
              </div>

              {/* Messages */}
              <div className="chat-messages" style={{ flex: 1, overflowY: 'auto', padding: 'var(--spacing-md)', display: 'flex', flexDirection: 'column', gap: 'var(--spacing-md)' }}>
                {messages.length === 0 ? (
                  <div style={{ flex: 1, display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', color: 'var(--color-text-secondary)', textAlign: 'center', padding: 'var(--spacing-xl)' }}>
                    <p>{t("لا توجد رسائل بعد")}</p>
                    <p style={{ fontSize: '0.875rem' }}>{t("ابدأ المحادثة بإرسال رسالة أدناه")}</p>
                  </div>
                ) : (
                  messages.map((msg) => {
                    const senderName = msg.role === 'user' ? t("أنت") : msg.role === 'employee' ? (employees.find(e => e.id === activeThread.employee_id)?.name || t("الموظف")) : t("النظام")
                    return (
                    <div key={msg.id} className={`chat-bubble ${msg.role}`}>
                      <span className="bubble-sender">
                        <span className="bubble-avatar" aria-hidden="true">{avatarInitials(senderName)}</span>
                        {senderName}
                      </span>
                      <p className="bubble-content">{msg.content}</p>
                      <span className="bubble-time">
                        {formatTime(msg.created_at)}
                      </span>
                    </div>
                    )
                  })
                )}
                <div ref={messagesEndRef} />
              </div>

              {/* Message Input */}
              <div style={{
                padding: 'var(--spacing-md)',
                borderTop: '1px solid var(--color-border)',
                backgroundColor: 'var(--color-bg-secondary)',
              }}>
                <div style={{ display: 'flex', gap: 'var(--spacing-sm)', alignItems: 'flex-end' }}>
                  <textarea
                    id="chat-composer"
                    value={newMessage}
                    onChange={e => setNewMessage(e.target.value)}
                    onKeyDown={handleKeyDown}
                    onPaste={handlePaste}
                    onDrop={handleDrop}
                    dir="auto"
                    placeholder={t("اكتب رسالة... (Enter للإرسال، Shift+Enter لسطر جديد)")}
                    rows={1}
                    style={{
                      flex: 1,
                      minHeight: '44px',
                      maxHeight: '120px',
                      padding: 'var(--spacing-sm) var(--spacing-md)',
                      border: '1px solid var(--color-border)',
                      borderRadius: 'var(--border-radius)',
                      backgroundColor: 'var(--color-bg-primary)',
                      color: 'var(--color-text-primary)',
                      fontSize: '0.875rem',
                      resize: 'none',
                      fontFamily: 'inherit',
                    }}
                    disabled={sending}
                  />
                  <button
                    className="btn btn-primary"
                    onClick={handleSendMessage}
                    disabled={!newMessage.trim() || sending}
                    style={{ padding: 'var(--spacing-sm) var(--spacing-md)', whiteSpace: 'nowrap' }}
                  >
                    {sending ? t("جاري الإرسال...") : t("إرسال")}
                  </button>
                </div>
                {messageDraft.restored && newMessage && (
                  <p className="ux-draft-note" role="status">
                    {t("استُعيدت مسودة محفوظة تلقائيًا على هذا الجهاز.")}
                    <button type="button" className="btn btn-secondary btn-sm" onClick={messageDraft.discard}>
                      {t("تجاهل المسودة")}
                    </button>
                  </p>
                )}
              </div>
            </>
          ) : (() => {
            const emptyMsg1 = t("اختر محادثة")
            const emptyMsg2 = t("اختر موظفًا من الأزرار بالأسفل لبدء محادثة معه، أو انقر على محادثة جديدة.")
            return (
              <div style={{ flex: 1, display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', color: 'var(--color-text-secondary)', textAlign: 'center', padding: 'var(--spacing-xl)', gap: 'var(--spacing-md)' }}>
                <h3 style={{ margin: 0 }}>{emptyMsg1}</h3>
                <p style={{ maxWidth: '440px', margin: 0, lineHeight: 1.9 }}>{emptyMsg2}</p>
                {employees.length > 0 && (
                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: 'var(--spacing-sm)', justifyContent: 'center', maxWidth: '560px' }}>
                    {employees.map(emp => (
                      <button key={emp.id} className="btn btn-secondary" onClick={() => startNewChat(emp.id)}>
                        {emp.name}
                      </button>
                    ))}
                  </div>
                )}
                {canManage(myRole) && (
                  <button className="btn btn-primary" onClick={() => setShowNewChat(true)}>
                    {t("محادثة جديدة")}
                  </button>
                )}
              </div>
            )
          })()}
        </div>
      </div>

      {/* New Chat Modal */}
      {showNewChat && (
        <div ref={newChatOverlayRef} className="modal-overlay" onClick={() => setShowNewChat(false)} role="dialog" aria-modal="true" aria-labelledby="new-chat-title">
          <div className="card modal-card" onClick={e => e.stopPropagation()} style={{ maxWidth: '400px' }}>
            <h3 id="new-chat-title">{t("محادثة جديدة")}</h3>
            <p style={{ color: 'var(--color-text-secondary)', marginBottom: 'var(--spacing-md)' }}>{t("اختر موظفًا لبدء محادثة خاصة:")}</p>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--spacing-sm)', maxHeight: '300px', overflowY: 'auto' }}>
              {employees.map(emp => (
                <button
                  key={emp.id}
                  onClick={() => { setSelectedEmployeeId(emp.id); startNewChat(emp.id); }}
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    gap: 'var(--spacing-sm)',
                    padding: 'var(--spacing-sm) var(--spacing-md)',
                    border: '1px solid var(--color-border)',
                    borderRadius: 'var(--border-radius)',
                    backgroundColor: 'var(--color-bg-primary)',
                    textAlign: 'right',
                    cursor: 'pointer',
                    transition: 'background-color 0.2s',
                  }}
                >
                  <span className={`presence-dot ${emp.status === 'active' ? 'online' : 'offline'}`} style={{
                    width: '10px', height: '10px', borderRadius: '50%',
                    backgroundColor: emp.status === 'active' ? 'var(--color-success)' : 'var(--color-text-secondary)',
                    animation: emp.status === 'active' ? 'pulse 2s ease-in-out infinite' : 'none',
                  }}></span>
                  <div>
                    <strong>{emp.name}</strong>
                    <br />
                    <span style={{ fontSize: '0.82rem', color: 'var(--color-text-secondary)' }}>
                      {emp.role} • {RANK_LABELS[emp.rank] ? t(RANK_LABELS[emp.rank]) : emp.rank}
                    </span>
                  </div>
                </button>
              ))}
            </div>
            <div className="modal-actions">
              <button className="btn btn-secondary" onClick={() => setShowNewChat(false)}>{t("إلغاء")}</button>
            </div>
          </div>
        </div>
      )}
    </section>
  )
}

const canManage = (role: string) => role === 'owner' || role === 'admin' || role === 'member'