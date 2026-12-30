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

  it('scrolls the arrow-key selection into view inside the list', async () => {
    const scrollIntoView = vi.fn()
    Element.prototype.scrollIntoView = scrollIntoView
    render(
      <CommandPalette open onClose={vi.fn()} companyId={null}
        onNavigate={vi.fn()} onSelectCompany={vi.fn()} />,
    )
    const input = await screen.findByRole('textbox')
    await screen.findAllByRole('option')
    scrollIntoView.mockClear()
    fireEvent.keyDown(input, { key: 'ArrowDown' })
    fireEvent.keyDown(input, { key: 'ArrowDown' })
    expect(scrollIntoView).toHaveBeenCalledWith({ block: 'nearest' })
  })

  it('Escape closes only the palette, not a modal underneath', async () => {
    const onClose = vi.fn()
    const modalEscape = vi.fn()
    window.addEventListener('keydown', modalEscape)
    try {
      render(
        <CommandPalette open onClose={onClose} companyId={null}
          onNavigate={vi.fn()} onSelectCompany={vi.fn()} />,
      )
      const input = await screen.findByRole('textbox')
      fireEvent.keyDown(input, { key: 'Escape' })
      expect(onClose).toHaveBeenCalled()
      expect(modalEscape).not.toHaveBeenCalled()
    } finally {
      window.removeEventListener('keydown', modalEscape)
    }
  })

  it('closes on Escape even after Tab moved focus to a result', async () => {
    const onClose = vi.fn()
    render(
      <CommandPalette open onClose={onClose} companyId={null}
        onNavigate={vi.fn()} onSelectCompany={vi.fn()} />,
    )
    const result = (await screen.findAllByRole('option'))[0]
    result.focus()
    expect(document.activeElement).toBe(result)
    fireEvent.keyDown(result, { key: 'Escape' })
    expect(onClose).toHaveBeenCalled()
  })
})
