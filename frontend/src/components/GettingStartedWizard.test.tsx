import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { GettingStartedWizard } from './GettingStartedWizard'
import {
  defaultWizardProgress,
  loadWizardProgress,
  saveWizardProgress,
  shouldAutoOpenWizard,
} from './gettingStartedState'
import { initI18n } from '../i18n'
import { createCompany } from '../api/companies'
import { createProvider } from '../api/providers'
import { createEmployee } from '../api/employees'
import { getLanStatus, startLan, stopLan } from '../api/lan'
import { backupBeforeUpdate, exportBackup } from '../api/updates'

vi.mock('../api/companies', () => ({ createCompany: vi.fn() }))
vi.mock('../api/providers', () => ({ createProvider: vi.fn() }))
vi.mock('../api/employees', () => ({ createEmployee: vi.fn() }))
vi.mock('../api/lan', () => ({
  getLanStatus: vi.fn(),
  startLan: vi.fn(),
  stopLan: vi.fn(),
}))
vi.mock('../api/updates', () => ({
  backupBeforeUpdate: vi.fn(),
  exportBackup: vi.fn(),
}))

beforeAll(async () => {
  await initI18n('en')
})

beforeEach(() => {
  vi.clearAllMocks()
  localStorage.clear()
  sessionStorage.clear()
  document.documentElement.dataset.theme = 'light'
  vi.mocked(createCompany).mockResolvedValue({
    id: 'company-1',
    name: 'Acme',
    description: null,
    status: 'active',
    created_at: '',
    updated_at: '',
  })
  vi.mocked(createProvider).mockResolvedValue({
    id: 'provider-1',
    name: 'Local',
    base_url: 'http://127.0.0.1:11434/v1',
    status: 'active',
    created_at: '',
    updated_at: '',
    has_secret: false,
  })
  vi.mocked(createEmployee).mockResolvedValue({ id: 'employee-1' } as never)
  vi.mocked(getLanStatus).mockResolvedValue({ running: false, port: 8000, addresses: [] })
  vi.mocked(startLan).mockResolvedValue({ running: true, port: 8123, addresses: [] })
  vi.mocked(stopLan).mockResolvedValue({ running: false, port: 8000, addresses: [] })
  vi.mocked(backupBeforeUpdate).mockResolvedValue({ path: '/tmp/b.zip', size_bytes: 1 })
  vi.mocked(exportBackup).mockResolvedValue(undefined)
})

describe('wizard progress state', () => {
  it('auto-opens when new or unfinished, not after skip/complete', () => {
    expect(shouldAutoOpenWizard('u1')).toBe(true)
    saveWizardProgress({ ...defaultWizardProgress(), status: 'in-progress', step: 3 }, 'u1')
    expect(shouldAutoOpenWizard('u1')).toBe(true)
    expect(loadWizardProgress('u1')?.step).toBe(3)
    saveWizardProgress({ ...defaultWizardProgress(), status: 'skipped', step: 3 }, 'u1')
    expect(shouldAutoOpenWizard('u1')).toBe(false)
    saveWizardProgress({ ...defaultWizardProgress(), status: 'completed' }, 'u1')
    expect(shouldAutoOpenWizard('u1')).toBe(false)
    // Another account on the same device still gets its own wizard.
    expect(shouldAutoOpenWizard('u2')).toBe(true)
  })
})

describe('GettingStartedWizard', () => {
  it('starts in English on the language step and can skip setup', () => {
    const onClose = vi.fn()
    render(<GettingStartedWizard userId="u1" onClose={onClose} />)
    expect(screen.getByRole('heading', { name: 'Welcome to NEXUS AI' })).toBeInTheDocument()
    expect(screen.getByLabelText('Language')).toHaveValue('en')
    expect(screen.getByText(/Step 1 of 7/)).toBeInTheDocument()
    fireEvent.click(screen.getAllByRole('button', { name: 'Skip setup' })[0])
    expect(onClose).toHaveBeenCalledWith('skipped', null)
    expect(loadWizardProgress('u1')?.status).toBe('skipped')
  })

  it('resumes from saved progress', () => {
    saveWizardProgress(
      { ...defaultWizardProgress('en', 'dark'), step: 5, lanPort: 8123 },
      'u1',
    )
    render(<GettingStartedWizard userId="u1" onClose={vi.fn()} />)
    expect(screen.getByText(/Step 6 of 7/)).toBeInTheDocument()
    expect(screen.getByLabelText('Port')).toBeInTheDocument()
  })

  it('walks language, theme, company, optional provider, CEO, LAN and backup', async () => {
    const onClose = vi.fn()
    render(<GettingStartedWizard userId="u1" onClose={onClose} />)

    // Language (English stays, no reload) -> theme
    fireEvent.click(screen.getByRole('button', { name: 'Next' }))
    expect(screen.getByRole('heading', { name: 'Choose a theme' })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('radio', { name: 'Dark' }))
    expect(document.documentElement.dataset.theme).toBe('dark')
    expect(localStorage.getItem('nexus-theme')).toBe('dark')
    fireEvent.click(screen.getByRole('button', { name: 'Next' }))

    // Company
    fireEvent.change(screen.getByLabelText('Company name'), { target: { value: 'Acme' } })
    fireEvent.click(screen.getByRole('button', { name: 'Next' }))
    await waitFor(() => expect(createCompany).toHaveBeenCalledWith('Acme', ''))
    await waitFor(() =>
      expect(screen.getByRole('heading', { name: 'AI provider (optional)' })).toBeInTheDocument(),
    )
    expect(JSON.parse(localStorage.getItem('selectedCompany') || 'null')).toBe('company-1')

    // Provider: empty optional step just moves on, no key needed.
    fireEvent.click(screen.getByRole('button', { name: 'Next' }))
    await waitFor(() =>
      expect(screen.getByRole('heading', { name: 'CEO or first employee' })).toBeInTheDocument(),
    )
    expect(createProvider).not.toHaveBeenCalled()

    // CEO
    fireEvent.change(screen.getByLabelText('Employee name'), { target: { value: 'Ada' } })
    fireEvent.click(screen.getByRole('button', { name: 'Next' }))
    await waitFor(() => expect(createEmployee).toHaveBeenCalled())
    const employeeData = vi.mocked(createEmployee).mock.calls[0][1]
    expect(employeeData.rank).toBe('ceo')
    await waitFor(() =>
      expect(screen.getByRole('heading', { name: 'Local Network' })).toBeInTheDocument(),
    )

    // LAN on with a custom port
    fireEvent.click(screen.getByLabelText('Turn on the local network'))
    fireEvent.change(screen.getByLabelText('Port'), { target: { value: '8123' } })
    fireEvent.click(screen.getByRole('button', { name: 'Next' }))
    await waitFor(() => expect(startLan).toHaveBeenCalledWith(8123))
    await waitFor(() =>
      expect(screen.getByRole('heading', { name: 'Backup and export' })).toBeInTheDocument(),
    )

    // Backup reminder + finish
    fireEvent.click(screen.getByRole('button', { name: 'Create backup' }))
    await waitFor(() => expect(backupBeforeUpdate).toHaveBeenCalled())
    expect(await screen.findByText('Backup created')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Finish setup' }))
    expect(onClose).toHaveBeenCalledWith('completed', 'company-1')
    expect(loadWizardProgress('u1')?.status).toBe('completed')
  })

  it('never persists the provider secret in wizard progress', async () => {
    render(<GettingStartedWizard userId="u1" initialStep={3} onClose={vi.fn()} />)
    fireEvent.change(screen.getByLabelText('Provider name'), { target: { value: 'Local' } })
    fireEvent.change(screen.getByLabelText('Base URL'), {
      target: { value: 'http://127.0.0.1:11434/v1' },
    })
    fireEvent.change(screen.getByLabelText(/Secret\/Key/), {
      target: { value: 'super-secret-value' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Next' }))
    await waitFor(() => expect(createProvider).toHaveBeenCalled())
    const saved = JSON.stringify(loadWizardProgress('u1'))
    expect(saved).not.toContain('super-secret-value')
    expect(localStorage.getItem('nexus-getting-started-v1:u1')).not.toContain(
      'super-secret-value',
    )
  })

  it('skipping a step advances without creating anything', async () => {
    render(<GettingStartedWizard userId="u1" initialStep={2} onClose={vi.fn()} />)
    fireEvent.click(screen.getByRole('button', { name: 'Skip this step' }))
    expect(createCompany).not.toHaveBeenCalled()
    expect(screen.getByText(/Step 4 of 7/)).toBeInTheDocument()
    expect(loadWizardProgress('u1')?.step).toBe(3)
  })
})
