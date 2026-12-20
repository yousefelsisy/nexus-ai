import { apiFetch } from './auth'
import { t } from '../i18n'

export interface ChatMessageCreate {
  content: string
  role?: 'user' | 'employee' | 'system'
}

export interface ChatMessagePublic {
  id: string
  thread_id: string
  role: string
  content: string
  is_visible: boolean
  created_at: string
}

export interface ChatThreadPublic {
  id: string
  company_id: string
  employee_id: string
  user_id: string | null
  title: string | null
  is_active: boolean
  last_message_at: string | null
  messages: ChatMessagePublic[]
  created_at: string
  updated_at: string
}

export async function listChatThreads(companyId: string, employeeId?: string): Promise<ChatThreadPublic[]> {
  const url = employeeId
    ? `/chat/threads?company_id=${companyId}&employee_id=${employeeId}`
    : `/chat/threads?company_id=${companyId}`
  const response = await apiFetch(url)
  if (!response.ok) {
    const error = await response.json()
    throw new Error(error.detail || t("فشل تحميل المحادثات"))
  }
  return response.json()
}

export async function getChatThread(companyId: string, employeeId: string): Promise<ChatThreadPublic> {
  const response = await apiFetch(`/chat/threads/${employeeId}?company_id=${companyId}`)
  if (!response.ok) {
    const error = await response.json()
    throw new Error(error.detail || t("فشل تحميل المحادثة"))
  }
  return response.json()
}

export async function getThreadMessages(companyId: string, threadId: string): Promise<ChatMessagePublic[]> {
  const response = await apiFetch(`/chat/threads/${threadId}/messages?company_id=${companyId}`)
  if (!response.ok) {
    const error = await response.json()
    throw new Error(error.detail || t("فشل تحميل الرسائل"))
  }
  return response.json()
}

export async function postMessage(companyId: string, threadId: string, content: string): Promise<ChatMessagePublic> {
  const response = await apiFetch(`/chat/threads/${threadId}/messages?company_id=${companyId}`, {
    method: 'POST',
    body: JSON.stringify({ content, role: 'user' }),
  })
  if (!response.ok) {
    const error = await response.json()
    throw new Error(error.detail || t("فشل إرسال الرسالة"))
  }
  return response.json()
}

export function isArabicText(text: string): boolean {
  const arabicRange = range(0x0600, 0x06FF)
  for (const char of text) {
    if (arabicRange.includes(char.charCodeAt(0))) {
      return true
    }
  }
  return false
}

function range(start: number, end: number): number[] {
  const result: number[] = []
  for (let i = start; i <= end; i++) {
    result.push(i)
  }
  return result
}