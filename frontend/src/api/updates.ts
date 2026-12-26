import { apiFetch } from './auth'

export interface UpdateAsset { name: string; url: string; size_bytes: number }
export interface UpdateCheck {
  current_version: string; update_available: boolean
  latest_version: string | null; release_url: string | null
  notes: string | null; windows: UpdateAsset | null
  linux_deb: UpdateAsset | null; linux_appimage: UpdateAsset | null
  checked: boolean
}

export async function checkForUpdate(): Promise<UpdateCheck> {
  const r = await apiFetch('/updates/check')
  if (!r.ok) throw Object.assign(new Error('update check failed'), { status: r.status })
  return r.json()
}

export async function backupBeforeUpdate(): Promise<{ path: string; size_bytes: number }> {
  const r = await apiFetch('/updates/backup', { method: 'POST' })
  if (!r.ok) throw new Error('backup failed')
  return r.json()
}

export async function exportBackup(): Promise<void> {
  const r = await apiFetch('/updates/export')
  if (!r.ok) throw new Error('export failed')
  const blob = await r.blob()
  const a = document.createElement('a')
  a.href = URL.createObjectURL(blob)
  a.download = 'nexus-ai-backup.zip'
  a.click()
  URL.revokeObjectURL(a.href)
}

export async function importBackup(file: File): Promise<{ restart_required: boolean; version?: string }> {
  const form = new FormData()
  form.append('file', file)
  const r = await apiFetch('/updates/import', { method: 'POST', body: form })
  if (!r.ok) {
    const d = await r.json().catch(() => ({}))
    throw new Error(d?.error?.message || d.detail || 'import failed')
  }
  return r.json()
}

export interface LocalBackup { name: string; size_bytes: number; created_at: string }

export async function listLocalBackups(): Promise<LocalBackup[]> {
  const r = await apiFetch('/updates/backups')
  if (!r.ok) throw new Error('backups list failed')
  return (await r.json()).backups ?? []
}

export async function restoreLocalBackup(name: string): Promise<{ restart_required: boolean }> {
  const r = await apiFetch('/updates/restore-local', {
    method: 'POST', body: JSON.stringify({ name }),
  })
  if (!r.ok) throw new Error('restore failed')
  return r.json()
}
