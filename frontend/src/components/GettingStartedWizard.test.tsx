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
import { createCompany, listCompanies } from '../api/companies'
import { createProvider } from '../api/providers'
import { createEmployee } from '../api/employees'
import { getLanStatus, startLan, stopLan } from '../api/lan'
import { exportBackup, importBackup, listLocalBackups, restoreLocalBackup } from '../api/updates'
import { updateOnboarding } from '../api/auth'

vi.mock('../api/companies', () => ({ createCompany: vi.fn(), listCompanies: vi.fn() }))
vi.mock('../api/auth', () => ({ updateOnboarding: vi.fn() }))
vi.mock('../api/providers', () => ({ createProvider: vi.fn() }))
vi.mock('../api/employees', () => ({ createEmployee: vi.fn() }))
vi.mock('../api/lan', () => ({
  getLanStatus: vi.fn(),
  startLan: vi.fn(),
  stopLan: vi.fn(),
}))
vi.mock('../api/updates', () => ({
  exportBackup: vi.fn(),
  importBackup: vi.fn(),
  listLocalBackups: vi.fn(),
  restoreLocalBackup: vi.fn(),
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
    my_role: 'owner',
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
  vi.mocked(getLanStatus).mockResolvedValue({ running: false, port: 8000, addresses: [] } as never)
  vi.mocked(startLan).mockResolvedValue({ running: true, port: 8123, addresses: [] } as never)
  vi.mocked(stopLan).mockResolvedValue({ running: false, port: 8000, addresses: [] } as never)
  vi.mocked(exportBackup).mockResolvedValue(undefined)
  vi.mocked(importBackup).mockResolvedValue({ restart_required: true })
  vi.mocked(listLocalBackups).mockResolvedValue([])
  vi.mocked(restoreLocalBackup).mockResolvedValue({ restart_required: true })
  vi.mocked(updateOnboarding).mockResolvedValue({ status: 'in_progress', should_show: true, path: 'new' })
  vi.mocked(listCompanies).mockResolvedValue([])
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
  it('path=new goes straight to guided setup, no used-before/restore branch', () => {
    const onClose = vi.fn()
    const { container } = render(
      <GettingStartedWizard userId="u1" onClose={onClose}
        onboarding={{ status: 'pending', should_show: true, path: 'new', step: 0, used_before: false }} />,
    )
    expect(container.querySelector('.wizard-page')).not.toBeNull()
    expect(container.querySelector('.wizard-overlay')).toBeNull()
    expect(screen.getByRole('heading', { name: 'Welcome to NEXUS AI' })).toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: 'Have you used the program before?' })).toBeNull()
    expect(screen.queryByText(/Restore a backup/)).toBeNull()
    expect(screen.getByLabelText('Language')).toBeInTheDocument()
    expect(screen.getByText(/Step 1 of 7/)).toBeInTheDocument()
    fireEvent.click(screen.getAllByRole('button', { name: 'Skip setup' })[0])
    expect(onClose).toHaveBeenCalledWith('skipped', null)
    expect(loadWizardProgress('u1')?.status).toBe('skipped')
    // Terminal state persisted on the server for this account.
    expect(updateOnboarding).toHaveBeenCalledWith(
      expect.objectContaining({ status: 'skipped' }),
    )
  })

  it('local usedBefore=true cannot resurrect restore branch on path=new', () => {
    saveWizardProgress(
      { ...defaultWizardProgress('en'), usedBefore: true, step: 1 },
      'u1',
    )
    render(
      <GettingStartedWizard userId="u1" onClose={vi.fn()}
        onboarding={{ status: 'in_progress', should_show: true, path: 'new', step: 1, used_before: false }} />,
    )
    expect(screen.queryByText(/Continue with my current data/)).toBeNull()
    expect(screen.getByLabelText('Language')).toBeInTheDocument()
  })

  it('resumes from saved progress', () => {
    saveWizardProgress(
      { ...defaultWizardProgress('en', 'dark'), usedBefore: false, step: 6, lanPort: 8123 },
      'u1',
    )
    render(<GettingStartedWizard userId="u1" onClose={vi.fn()} />)
    expect(screen.getByText(/Step 6 of 7/)).toBeInTheDocument()
    expect(screen.getByLabelText('Port')).toBeInTheDocument()
  })

  it('walks language, theme, company, optional provider, CEO, LAN and backup', async () => {
    const onClose = vi.fn()
    render(<GettingStartedWizard userId="u1" onClose={onClose} />)

    // Guided steps start at language (English stays) -> theme
    expect(screen.getByLabelText('Language')).toHaveValue('en')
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
    // The provider step is recorded server-side BEFORE the company
    // is created, or the backend auto-completes onboarding and a
    // mid-wizard reload skips the remaining steps.
    expect(updateOnboarding).toHaveBeenCalledWith({ step: 4 })
    expect(vi.mocked(updateOnboarding).mock.invocationCallOrder[0]).toBeLessThan(
      vi.mocked(createCompany).mock.invocationCallOrder[0],
    )
    await waitFor(() =>
      expect(screen.getByRole('heading', { name: 'AI provider (optional)' })).toBeInTheDocument(),
    )
    expect(JSON.parse(localStorage.getItem('selectedCompany:u1') || 'null')).toBe('company-1')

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
      expect(screen.getByRole('heading', { name: 'One backup' })).toBeInTheDocument(),
    )

    // One backup file only, no duplicate local/export pair.
    expect(screen.queryByRole('button', { name: 'Create backup' })).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Download backup file' }))
    await waitFor(() => expect(exportBackup).toHaveBeenCalled())
    expect(await screen.findByText(/Backup file downloaded/)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Finish setup' }))
    expect(onClose).toHaveBeenCalledWith('completed', 'company-1')
    expect(loadWizardProgress('u1')?.status).toBe('completed')
  })

  it('never persists the provider secret in wizard progress', async () => {
    saveWizardProgress({ ...defaultWizardProgress('en'), usedBefore: false, step: 4 }, 'u1')
    render(<GettingStartedWizard userId="u1" initialStep={4} onClose={vi.fn()} />)
    fireEvent.change(screen.getByLabelText('Provider name'), { target: { value: 'Local' } })
    fireEvent.change(screen.getByLabelText('Base URL'), {
      target: { value: 'http://127.0.0.1:11434/v1' },
    })
    fireEvent.change(screen.getByLabelText('Model ID'), { target: { value: 'llama3' } })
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

  it('requires a model with a provider and passes it to the CEO', async () => {
    saveWizardProgress(
      { ...defaultWizardProgress('en'), usedBefore: false, step: 4, companyId: 'company-1' },
      'u1',
    )
    render(<GettingStartedWizard userId="u1" initialStep={4} onClose={vi.fn()} />)
    fireEvent.change(screen.getByLabelText('Provider name'), { target: { value: 'Local' } })
    fireEvent.change(screen.getByLabelText('Base URL'), {
      target: { value: 'http://127.0.0.1:11434/v1' },
    })
    // No model yet: a CEO created from this provider could not chat
    // or run tasks, so the step must not advance.
    fireEvent.click(screen.getByRole('button', { name: 'Next' }))
    await waitFor(() =>
      expect(screen.getByRole('heading', { name: 'AI provider (optional)' })).toBeInTheDocument(),
    )
    expect(createProvider).not.toHaveBeenCalled()
    fireEvent.change(screen.getByLabelText('Model ID'), { target: { value: 'llama3' } })
    fireEvent.click(screen.getByRole('button', { name: 'Next' }))
    await waitFor(() =>
      expect(screen.getByRole('heading', { name: 'CEO or first employee' })).toBeInTheDocument(),
    )
    fireEvent.change(screen.getByLabelText('Employee name'), { target: { value: 'Ada' } })
    fireEvent.click(screen.getByRole('button', { name: 'Next' }))
    await waitFor(() => expect(createEmployee).toHaveBeenCalled())
    const employeeData = vi.mocked(createEmployee).mock.calls[0][1]
    expect(employeeData.provider_connection_id).toBe('provider-1')
    expect(employeeData.provider_model_id).toBe('llama3')
  })

  it('cross-device resume past the company step adopts the existing company', async () => {
    // Server step resumes at the CEO step but local progress (and its
    // companyId) is gone: the company created earlier still exists.
    vi.mocked(listCompanies).mockResolvedValue([
      {
        id: 'company-1', name: 'Acme', description: null, status: 'active',
        created_at: '', updated_at: '', my_role: 'owner',
      },
    ])
    saveWizardProgress({ ...defaultWizardProgress('en'), usedBefore: false, step: 5 }, 'u1')
    render(<GettingStartedWizard userId="u1" initialStep={5} onClose={vi.fn()} />)
    const nameInput = await screen.findByLabelText('Employee name')
    fireEvent.change(nameInput, { target: { value: 'Ada' } })
    fireEvent.click(screen.getByRole('button', { name: 'Next' }))
    await waitFor(() => expect(createEmployee).toHaveBeenCalled())
    expect(vi.mocked(createEmployee).mock.calls[0][0]).toBe('company-1')
  })

  it('skipping a step advances without creating anything', async () => {
    saveWizardProgress({ ...defaultWizardProgress('en'), usedBefore: false, step: 3 }, 'u1')
    render(<GettingStartedWizard userId="u1" initialStep={3} onClose={vi.fn()} />)
    fireEvent.click(screen.getByRole('button', { name: 'Skip this step' }))
    expect(createCompany).not.toHaveBeenCalled()
    expect(screen.getByText(/Step 4 of 7/)).toBeInTheDocument()
    expect(loadWizardProgress('u1')?.step).toBe(4)
  })

  it('returning users can continue fresh or restore a backup', async () => {
    const onClose = vi.fn()
    vi.mocked(listLocalBackups).mockResolvedValue([
      { name: 'backup-1.zip', size_bytes: 2048, created_at: '' },
    ])
    vi.spyOn(window, 'confirm').mockReturnValue(true)
    render(
      <GettingStartedWizard userId="u1" onClose={onClose}
        onboarding={{ status: 'pending', should_show: true, path: 'returning_choice', step: 0, used_before: null }} />,
    )
    expect(screen.getByRole('heading', { name: 'Have you used the program before?' })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('radio', { name: /Yes, I have used it before/ }))
    fireEvent.click(screen.getByRole('button', { name: 'Next' }))
    expect(screen.getByText(/Step 2 of 2/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Continue with my current data/ })).toBeInTheDocument()
    expect(await screen.findByText('backup-1.zip')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Restore this copy' }))
    await waitFor(() => expect(restoreLocalBackup).toHaveBeenCalledWith('backup-1.zip'))
    expect(await screen.findByText(/Close and reopen the app/i)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /Continue with my current data/ }))
    expect(onClose).toHaveBeenCalledWith('completed', null)
  })
})

describe('wizard validation focus (sweep 2026-12-31 08:36)', () => {
  it('empty company name focuses the field', async () => {
    saveWizardProgress({ ...defaultWizardProgress('en'), usedBefore: false, step: 3 }, 'u1')
    render(<GettingStartedWizard userId="u1" onClose={vi.fn()} />)
    fireEvent.click(screen.getByRole('button', { name: 'Next' }))
    expect(document.activeElement?.id).toBe('wizard-company-name')
  })
})
