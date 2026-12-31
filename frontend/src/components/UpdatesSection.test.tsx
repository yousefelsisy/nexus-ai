import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { UpdatesSection } from './UpdatesSection'
import { checkForUpdate, importBackup } from '../api/updates'

vi.mock('../api/updates', () => ({
  checkForUpdate: vi.fn(async () => ({
    current_version: '0.6.0', update_available: true, latest_version: '0.7.0',
    release_url: 'https://example.com', notes: null,
    windows: { name: 'setup.exe', url: 'https://example.com/setup.exe', size_bytes: 150000000 },
    linux_deb: null, linux_appimage: null, checked: true,
  })),
  backupBeforeUpdate: vi.fn(async () => ({ path: '/tmp/backup.zip', size_bytes: 10 })),
  exportBackup: vi.fn(async () => {}),
  importBackup: vi.fn(async () => ({ restart_required: true })),
  listLocalBackups: vi.fn(async () => ([
    { name: 'nexus-backup-pre-update-20261226.zip', size_bytes: 2048, created_at: '2026-12-26T00:00:00Z' },
  ])),
  restoreLocalBackup: vi.fn(async () => ({ restart_required: true })),
}))

describe('UpdatesSection', () => {
  it('shows guided steps, locked download, one backup file download/restore buttons', async () => {
    render(<UpdatesSection />)
    await waitFor(() => expect(screen.getByText(/0\.7\.0/)).toBeTruthy())
    const win = screen.getByRole('button', { name: /Download Windows|تنزيل ويندوز/ })
    expect((win as HTMLButtonElement).disabled).toBe(true)
    expect(screen.getByRole('button', { name: /تنزيل ملف النسخة الاحتياطية/ })).toBeTruthy()
    // Restore has two entries with distinct names: from a file, and
    // the snapshot saved on this device.
    await waitFor(() => expect(
      screen.getByText(/nexus-backup-pre-update-20261226\.zip/)).toBeTruthy())
    expect(screen.getAllByRole('button', { name: /استعادة/ }).length)
      .toBeGreaterThanOrEqual(2)
  })

  // Mega hunt cycle 7: busy-disabled export button dropped focus to BODY.
  it('export backup returns focus to the export button', async () => {
    render(<UpdatesSection />)
    const btn = await screen.findByRole('button', { name: /تنزيل ملف النسخة الاحتياطية/ })
    btn.focus()
    fireEvent.click(btn)
    await waitFor(() => expect(document.activeElement).toBe(btn))
  })

  // Regression (sweep 2026-12-28 19:54): when the GitHub check fails
  // (offline / rate-limited) the backend returns checked:false with
  // update_available:false, and the page claimed "You are on the
  // latest version" for a check that never happened.
  it('does not claim latest version when the update check failed', async () => {
    vi.mocked(checkForUpdate).mockResolvedValueOnce({
      current_version: '0.11.3', update_available: false, latest_version: null,
      release_url: null, notes: null, windows: null, linux_deb: null,
      linux_appimage: null, checked: false,
    })
    render(<UpdatesSection />)
    await waitFor(() => expect(
      screen.getByText(/Could not check for updates|تعذر التحقق من التحديثات/)).toBeTruthy())
    expect(screen.queryByText(/latest version|أحدث إصدار\. لا يوجد/)).toBeNull()
  })

  it('non-admin (403) sees could-not-check, not an endless ellipsis', async () => {
    vi.mocked(checkForUpdate).mockRejectedValueOnce(
      Object.assign(new Error('forbidden'), { status: 403 }))
    render(<UpdatesSection />)
    await waitFor(() => expect(
      screen.getByText(/Could not check for updates|تعذر التحقق من التحديثات/)).toBeTruthy())
    expect(screen.queryByRole('alert')).toBeNull()
    // Sweep 2026-12-29 14:54: admin-only actions must be disabled
    // upfront for a non-admin, not fail only after clicking.
    const dl = screen.getByRole('button', { name: /تنزيل ملف النسخة الاحتياطية/ })
    expect((dl as HTMLButtonElement).disabled).toBe(true)
  })

  // Sweep 2026-12-29 14:54: a successful import banner survived a
  // later failed import, showing success and error at once.
  it('clears the import-success banner when a later import fails', async () => {
    vi.spyOn(window, 'confirm').mockReturnValue(true)
    render(<UpdatesSection />)
    const input = document.querySelector('input[type=file]') as HTMLInputElement
    const good = new File(['zip'], 'good.zip', { type: 'application/zip' })
    fireEvent.change(input, { target: { files: [good] } })
    await waitFor(() => expect(
      screen.getByText(/Import succeeded|تم الاستيراد بنجاح/)).toBeTruthy())
    vi.mocked(importBackup).mockRejectedValueOnce(new Error('Not a valid zip backup'))
    const bad = new File(['nope'], 'bad.zip', { type: 'application/zip' })
    fireEvent.change(input, { target: { files: [bad] } })
    await waitFor(() => expect(screen.getByRole('alert')).toBeTruthy())
    expect(screen.queryByText(/Import succeeded|تم الاستيراد بنجاح/)).toBeNull()
  })

  it('claims latest version only after a successful check', async () => {
    vi.mocked(checkForUpdate).mockResolvedValueOnce({
      current_version: '0.11.3', update_available: false, latest_version: '0.11.3',
      release_url: null, notes: null, windows: null, linux_deb: null,
      linux_appimage: null, checked: true,
    })
    render(<UpdatesSection />)
    await waitFor(() => expect(
      screen.getByText(/You are on the latest version|أنت على أحدث إصدار/)).toBeTruthy())
  })
})

// Regression (sweep 2026-12-28 21:54): local 0.11.3 ahead of the
// published 0.11.2 must not read "You are on the latest version".
describe('UpdatesSection local-ahead wording', () => {
  it('says newer than latest published when current > latest', async () => {
    vi.mocked(checkForUpdate).mockResolvedValueOnce({
      current_version: '0.11.3', update_available: false, latest_version: '0.11.2',
      release_url: null, notes: null, windows: null, linux_deb: null,
      linux_appimage: null, checked: true,
    })
    render(<UpdatesSection />)
    await waitFor(() => expect(
      screen.getByText(/newer than the latest published|أحدث من أحدث إصدار منشور/)).toBeTruthy())
    expect(screen.queryByText(/You are on the latest version/)).toBeNull()
  })
})
