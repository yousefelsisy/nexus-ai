import { render, screen, waitFor } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { ProjectsSection } from './ProjectsSection'

vi.mock('../api/projects', () => ({
  listProjects: vi.fn(async () => [
    { id: '1', name: 'Old finished thing', description: 'Done long ago', status: 'completed',
      folder_path: '/home/user/.nexus-ai/projects/old', company_id: null,
      created_at: '2026-01-01T00:00:00Z', updated_at: '2026-01-02T00:00:00Z' },
    { id: '2', name: 'Still cooking', description: null, status: 'active',
      folder_path: '/home/user/.nexus-ai/projects/cooking', company_id: null,
      created_at: '2026-01-01T00:00:00Z', updated_at: '2026-01-03T00:00:00Z' },
  ]),
  createProject: vi.fn(), updateProject: vi.fn(), deleteProject: vi.fn(),
}))

describe('ProjectsSection', () => {
  it('lists completed and in-progress projects with their folders', async () => {
    render(<ProjectsSection companyId={null} />)
    await waitFor(() => expect(screen.getByText('Old finished thing')).toBeTruthy())
    expect(screen.getByText('Still cooking')).toBeTruthy()
    expect(screen.getByText('/home/user/.nexus-ai/projects/old')).toBeTruthy()
    expect(screen.getByText('/home/user/.nexus-ai/projects/cooking')).toBeTruthy()
  })

  // Sweep 2026-12-31 08:36: a whitespace-only name silently
  // disabled Add project with nothing saying why.
  it('explains a whitespace-only project name', async () => {
    const { fireEvent } = await import('@testing-library/react')
    render(<ProjectsSection companyId={null} />)
    const name = document.getElementById('project-name') as HTMLInputElement
    fireEvent.change(name, { target: { value: '   ' } })
    expect(document.getElementById('project-name-hint')?.textContent)
      .toContain('لا يمكن ترك هذا الحقل فارغًا.')
    expect(name.getAttribute('aria-describedby')).toBe('project-name-hint')
  })

})
