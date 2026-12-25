import { render, screen, waitFor } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { UpdatesSection } from './UpdatesSection'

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
}))

describe('UpdatesSection', () => {
  it('shows guided steps, locked download, export/import buttons', async () => {
    render(<UpdatesSection />)
    await waitFor(() => expect(screen.getByText(/0\.7\.0/)).toBeTruthy())
    const win = screen.getByRole('button', { name: /Download Windows|تنزيل ويندوز/ })
    expect((win as HTMLButtonElement).disabled).toBe(true)
    expect(screen.getByRole('button', { name: /Export|تصدير/ })).toBeTruthy()
    expect(screen.getByRole('button', { name: /Import|استيراد/ })).toBeTruthy()
  })
})
