// Sidebar badge counts (companies/projects/tasks/employees) live in
// App, but mutations happen inside sections. Sections dispatch this
// after a successful create/delete so badges update immediately
// instead of waiting for the sync poll (sweep 2026-12-29 10:54).
export const COUNTS_REFRESH_EVENT = 'nexus-counts-refresh'

export function requestCountsRefresh(): void {
  if (typeof window !== 'undefined') {
    window.dispatchEvent(new CustomEvent(COUNTS_REFRESH_EVENT))
  }
}
