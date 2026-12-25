import { apiFetch } from './auth'
import { t } from '../i18n'

export type BoardType = 'tasks' | 'memory' | 'hr'

export interface BoardCardCreate {
  board: BoardType
  column: string
  title: string
  body?: string
  task_id?: string
  memory_id?: string
  employee_id?: string
  position?: number
}

export interface BoardCardUpdate {
  column?: string
  title?: string
  body?: string
  position?: number
}

export interface BoardCardPublic {
  id: string
  company_id: string
  board: string
  column: string
  title: string
  body: string | null
  task_id: string | null
  memory_id: string | null
  employee_id: string | null
  position: number
  created_by_user_id: string
  created_at: string
  updated_at: string
}

export interface TaskBoardColumn {
  column: string
  title: string
  cards: BoardCardPublic[]
}

export interface TaskBoardResponse {
  columns: TaskBoardColumn[]
}

const COLUMN_TITLES: Record<string, string> = {
  planned: "مخطط",
  in_progress: "جارٍ",
  done: "تم",
}

export function getColumnTitle(column: string): string {
  return COLUMN_TITLES[column] ? t(COLUMN_TITLES[column]) : column
}

const COLUMN_ORDER = ['planned', 'in_progress', 'done']

export function getColumnOrder(): string[] {
  return COLUMN_ORDER
}

// Task Board
export async function getTaskBoard(companyId: string): Promise<TaskBoardResponse> {
  const response = await apiFetch(`/boards/${companyId}/tasks`)
  if (!response.ok) {
    const error = await response.json()
    throw new Error(error.detail || t("فشل تحميل لوحة المهام"))
  }
  return response.json()
}

// Manual Board Cards
export async function createBoardCard(companyId: string, data: BoardCardCreate): Promise<BoardCardPublic> {
  const response = await apiFetch(`/boards/${companyId}/cards`, {
    method: 'POST',
    body: JSON.stringify(data),
  })
  if (!response.ok) {
    const error = await response.json()
    throw new Error(error.detail || t("فشل إنشاء البطاقة"))
  }
  return response.json()
}

export async function updateBoardCard(companyId: string, cardId: string, data: BoardCardUpdate): Promise<BoardCardPublic> {
  const response = await apiFetch(`/boards/${companyId}/cards/${cardId}`, {
    method: 'PATCH',
    body: JSON.stringify(data),
  })
  if (!response.ok) {
    const error = await response.json()
    throw new Error(error.detail || t("فشل تحديث البطاقة"))
  }
  return response.json()
}

export async function deleteBoardCard(companyId: string, cardId: string): Promise<void> {
  const response = await apiFetch(`/boards/${companyId}/cards/${cardId}`, {
    method: 'DELETE',
  })
  if (!response.ok) {
    const error = await response.json()
    throw new Error(error.detail || t("فشل حذف البطاقة"))
  }
}

// Memory Board
export async function getMemoryBoard(companyId: string, employeeId?: string): Promise<BoardCardPublic[]> {
  const url = employeeId
    ? `/boards/${companyId}/memory?employee_id=${employeeId}`
    : `/boards/${companyId}/memory`
  const response = await apiFetch(url)
  if (!response.ok) {
    const error = await response.json()
    throw new Error(error.detail || t("فشل تحميل لوحة الذاكرة"))
  }
  return response.json()
}