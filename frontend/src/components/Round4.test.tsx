import { render, screen, fireEvent } from '@testing-library/react'
import { describe, it, expect, vi } from 'vitest'
import { ErrorState, OnboardingWizard, ActivityFeed, TaskDrawer, Drawer } from './Round4'
import { friendlyError } from '../shared/errors'

describe('round4', () => {
  it('friendlyError hides Failed to fetch', () => {
    expect(friendlyError(new Error('Failed to fetch'), 'x')).not.toContain('Failed')
  })
  it('friendlyError keeps a specific backend detail instead of the vague fallback', () => {
    expect(friendlyError(new Error('Invalid invite code'), 'Join failure')).toBe('Invalid invite code')
    expect(friendlyError(new Error('Failed to join company'), 'Join failure')).toBe('Join failure')
  })
  it('error state retries', () => {
    const fn = vi.fn()
    render(<ErrorState message="oops" onRetry={fn} />)
    fireEvent.click(screen.getByRole('button'))
    expect(fn).toHaveBeenCalled()
  })
  it('onboarding shows next step and hides when done', () => {
    const nav = vi.fn()
    const { rerender } = render(<OnboardingWizard hasCompany hasProvider={false} hasCeo={false} hasTask={false} onNavigate={nav} />)
    expect(screen.getByText('ابدأ من هنا')).toBeTruthy()
    rerender(<OnboardingWizard hasCompany hasProvider hasCeo hasTask onNavigate={nav} />)
    expect(screen.queryByText('ابدأ من هنا')).toBeNull()
  })
  it('activity + task drawer render', () => {
    const task = { id: '1', title: 'مهمة تجريبية', status: 'completed', prompt: 'p', result_text: 'r', created_at: new Date().toISOString(), updated_at: new Date().toISOString() }
    render(<><ActivityFeed tasks={[task]} approvals={0} /><TaskDrawer task={task} onClose={() => {}} /></>)
    expect(screen.getAllByText('مهمة تجريبية').length).toBeGreaterThan(0)
  })

  // Cycle hunt 2026-12-30 23:54: the aria-modal drawer left focus on
  // the covered card behind it, and Escape dropped focus to body.
  it('drawer takes focus on open and returns it on close', () => {
    const { rerender } = render(<button type="button">opener</button>)
    const opener = screen.getByRole('button', { name: 'opener' })
    opener.focus()
    rerender(<><button type="button">opener</button><Drawer title="d" onClose={() => {}}>body</Drawer></>)
    expect(document.activeElement?.getAttribute('aria-label')).toBeTruthy()
    expect(document.activeElement).not.toBe(opener)
    rerender(<button type="button">opener</button>)
    expect(document.activeElement).toBe(screen.getByRole('button', { name: 'opener' }))
  })
})
