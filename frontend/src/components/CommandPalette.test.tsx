import { describe, it, expect, vi, afterEach } from 'vitest'
import { render, screen, cleanup, fireEvent } from '@testing-library/react'
import { CommandPalette } from './CommandPalette'

vi.mock('../api/companies', () => ({ listCompanies: vi.fn().mockResolvedValue([]) }))
vi.mock('../api/employees', () => ({ listEmployees: vi.fn().mockResolvedValue([]) }))
vi.mock('../api/tasks', () => ({ listTasks: vi.fn().mockResolvedValue([]) }))
vi.mock('../api/org', () => ({ listDepartments: vi.fn().mockResolvedValue([]) }))

afterEach(() => cleanup())

describe('CommandPalette focus', () => {
  it('returns focus to the previously focused element on Escape close', async () => {
    const onClose = vi.fn()
    const { rerender } = render(
      <>
        <button type="button">Search</button>
        <CommandPalette open={false} onClose={onClose} companyId={null}
          onNavigate={vi.fn()} onSelectCompany={vi.fn()} />
      </>,
    )
    const opener = screen.getByRole('button', { name: 'Search' })
    opener.focus()
    expect(document.activeElement).toBe(opener)

    rerender(
      <>
        <button type="button">Search</button>
        <CommandPalette open onClose={onClose} companyId={null}
          onNavigate={vi.fn()} onSelectCompany={vi.fn()} />
      </>,
    )
    const input = await screen.findByRole('textbox')
    fireEvent.keyDown(input, { key: 'Escape' })
    expect(onClose).toHaveBeenCalled()

    rerender(
      <>
        <button type="button">Search</button>
        <CommandPalette open={false} onClose={onClose} companyId={null}
          onNavigate={vi.fn()} onSelectCompany={vi.fn()} />
      </>,
    )
    expect(document.activeElement).toBe(screen.getByRole('button', { name: 'Search' }))
  })
})
