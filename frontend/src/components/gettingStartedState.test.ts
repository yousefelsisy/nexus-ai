import { describe, it, expect, beforeEach } from 'vitest'
import {
  loadWizardProgress,
  saveWizardProgress,
  defaultWizardProgress,
  shouldAutoOpenWizardForAccount,
} from './gettingStartedState'

const existing = [{ id: 'c1', status: 'active' }]

describe('shouldAutoOpenWizardForAccount', () => {
  beforeEach(() => localStorage.clear())

  it('first-ever account with no companies gets onboarding', () => {
    expect(shouldAutoOpenWizardForAccount('new-user', [])).toBe(true)
  })

  it('returning account with a company never gets onboarding, even with no local progress (new device / restored backup)', () => {
    expect(shouldAutoOpenWizardForAccount('returning', existing)).toBe(false)
    // Marked done for the account so it stays closed.
    expect(loadWizardProgress('returning')?.status).toBe('completed')
    expect(shouldAutoOpenWizardForAccount('returning', existing)).toBe(false)
  })

  it('archived-only account is still a returning account', () => {
    expect(
      shouldAutoOpenWizardForAccount('archived-user', [{ id: 'c1', status: 'archived' }]),
    ).toBe(false)
  })

  it('resumes only its own unfinished setup (wizard-created company)', () => {
    saveWizardProgress(
      { ...defaultWizardProgress(), status: 'in-progress', step: 4, companyId: 'c1' },
      'mid-setup',
    )
    expect(shouldAutoOpenWizardForAccount('mid-setup', existing)).toBe(true)
  })

  it('unfinished local progress does not reopen for a different existing company', () => {
    saveWizardProgress(
      { ...defaultWizardProgress(), status: 'in-progress', step: 1, companyId: null },
      'other',
    )
    expect(shouldAutoOpenWizardForAccount('other', existing)).toBe(false)
  })

  it('completed/skipped stay closed; per-account isolation', () => {
    saveWizardProgress(
      { ...defaultWizardProgress(), status: 'skipped' },
      'skipper',
    )
    expect(shouldAutoOpenWizardForAccount('skipper', [])).toBe(false)
    expect(shouldAutoOpenWizardForAccount('someone-else', [])).toBe(true)
  })
})
