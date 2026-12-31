import { describe, it, expect, vi, afterEach } from 'vitest'
import { render, screen, cleanup, fireEvent, waitFor } from '@testing-library/react'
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

  // Mega hunt cycle 8: choosing a result navigated but focus fell to BODY.
  it('choosing a result lands focus on the section heading', async () => {
    const onClose = vi.fn(); const onNavigate = vi.fn()
    const { rerender } = render(
      <>
        <main><h2>Employees</h2></main>
        <CommandPalette open onClose={onClose} companyId={null}
          onNavigate={onNavigate} onSelectCompany={vi.fn()} />
      </>,
    )
    const input = await screen.findByRole('textbox')
    fireEvent.change(input, { target: { value: 'employees' } })
    await waitFor(() => expect(screen.getAllByRole('option').length).toBeGreaterThan(0))
    fireEvent.keyDown(input, { key: 'Enter' })
    expect(onNavigate).toHaveBeenCalled()
    rerender(
      <>
        <main><h2>Employees</h2></main>
        <CommandPalette open={false} onClose={onClose} companyId={null}
          onNavigate={onNavigate} onSelectCompany={vi.fn()} />
      </>,
    )
    await waitFor(() => expect(document.activeElement?.tagName).toBe('H2'))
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

  // Sweep 2026-12-31 04:54: opened by Ctrl+K while focus was on
  // <body>, Escape dropped focus back to the body. It must land on
  // the search trigger instead.
  it('Escape lands on the search trigger when opened from body focus', async () => {
    const onClose = vi.fn()
    const tree = (open: boolean) => (
      <>
        <button type="button" className="search-trigger">Global search</button>
        <CommandPalette open={open} onClose={onClose} companyId={null}
          onNavigate={vi.fn()} onSelectCompany={vi.fn()} />
      </>
    )
    const { rerender } = render(tree(false))
    ;(document.activeElement as HTMLElement | null)?.blur()
    expect(document.activeElement).toBe(document.body)
    rerender(tree(true))
    const input = await screen.findByRole('textbox')
    fireEvent.keyDown(input, { key: 'Escape' })
    rerender(tree(false))
    expect(document.activeElement).toBe(screen.getByRole('button', { name: 'Global search' }))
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
describe('CommandPalette IME (cycle 2026-12-30 23:33)', () => {
  it('Enter confirming an IME composition does not navigate', async () => {
    const onNavigate = vi.fn()
    render(
      <CommandPalette open onClose={vi.fn()} companyId={null}
        onNavigate={onNavigate} onSelectCompany={vi.fn()} />,
    )
    const input = await screen.findByRole('textbox')
    await screen.findAllByRole('option')
    fireEvent.keyDown(input, { key: 'Enter', isComposing: true })
    expect(onNavigate).not.toHaveBeenCalled()
    fireEvent.keyDown(input, { key: 'Enter' })
    expect(onNavigate).toHaveBeenCalled()
  })
})


describe('CommandPalette bilingual multi-word search (mega 2026-12-31)', () => {
  it('Arabic query finds the page in an English UI', async () => {
    render(<CommandPalette open onClose={vi.fn()} companyId={null} onNavigate={vi.fn()} onSelectCompany={vi.fn()} />)
    const input = await screen.findByRole('textbox')
    await screen.findAllByRole('option')
    fireEvent.change(input, { target: { value: 'المهام' } })
    const opts = screen.getAllByRole('option')
    expect(opts.length).toBeGreaterThan(0)
    expect(opts[0].textContent).toContain('tasks')
  })
  it('multi-word query matches token by token across label and view', async () => {
    const { listCompanies } = await import('../api/companies')
    ;(listCompanies as any).mockResolvedValueOnce([{ id: 'c1', name: 'Alpha', description: '' }])
    render(<CommandPalette open onClose={vi.fn()} companyId={null} onNavigate={vi.fn()} onSelectCompany={vi.fn()} />)
    const input = await screen.findByRole('textbox')
    await screen.findAllByRole('option')
    fireEvent.change(input, { target: { value: 'alpha dashboard' } })
    expect(screen.getAllByRole('option').some(o => o.textContent?.includes('Alpha'))).toBe(true)
    fireEvent.change(input, { target: { value: 'dashboard alpha' } })
    expect(screen.getAllByRole('option').some(o => o.textContent?.includes('Alpha'))).toBe(true)
  })
})
