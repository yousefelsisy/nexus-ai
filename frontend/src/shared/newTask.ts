// "New task" intent (Alt+N, dashboard button): the tasks section is
// lazy-loaded, so a bare window event can fire before it mounts and
// be lost. The intent is stashed in sessionStorage and consumed by
// TasksSection on mount; the event covers the already-mounted case.
const KEY = 'nexus-new-task-pending'
export const NEW_TASK_EVENT = 'nexus-new-task'

export function requestNewTask(): void {
  try { sessionStorage.setItem(KEY, '1') } catch { /* ignore */ }
  window.dispatchEvent(new CustomEvent(NEW_TASK_EVENT))
}

export function consumeNewTaskRequest(): boolean {
  try {
    if (sessionStorage.getItem(KEY) !== '1') return false
    sessionStorage.removeItem(KEY)
    return true
  } catch {
    return false
  }
}
