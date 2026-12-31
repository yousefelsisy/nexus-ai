import { describe, it, expect, vi, afterEach } from 'vitest'
import { render, screen, cleanup, fireEvent, waitFor } from '@testing-library/react'
import { SkillsSection } from './SkillsSection'
import * as skillsApi from '../api/skills'

vi.mock('../api/skills', () => ({
  listSkills: vi.fn(async () => []),
  employeeSkills: vi.fn(async () => []),
  listMcp: vi.fn(async () => []),
  deleteSkill: vi.fn(async () => ({})),
  deleteMcp: vi.fn(async () => ({})),
  importSkillZip: vi.fn(async () => ({})),
}))
vi.mock('../api/employees', () => ({
  listEmployees: vi.fn(async () => [{ id: 'emp-1', name: 'Worker', role: 'Writer' }]),
}))

describe('SkillsSection form labels', () => {
  afterEach(() => cleanup())

  // Sweep 2026-12-29 00:54: the skill/MCP form labels were plain
  // siblings of their inputs (no htmlFor/id, no wrapping), so screen
  // readers and label clicks could not reach the fields.
  it('associates every visible label with its field', async () => {
    render(<SkillsSection companyId="company-1" />)
    for (const id of [
      'skills-employee', 'skill-name', 'skill-description',
      'skill-instructions', 'skill-import', 'skill-mcp-name',
      'skill-mcp-transport', 'skill-mcp-command', 'skill-mcp-args',
      'skill-mcp-secret',
    ]) {
      const field = await screen.findByLabelText(
        (_content, element) => element?.id === id,
      )
      expect(field.id).toBe(id)
    }
  })
})

describe('SkillsSection destructive confirmations (sweep 2026-12-29 17:54)', () => {
  afterEach(() => { cleanup(); vi.clearAllMocks() })

  // Deleting a library skill / per-employee MCP server used to fire
  // immediately on click — no confirmation, no undo. Cancelling the
  // confirmation must not call the API.
  it('asks before deleting a skill or MCP server, naming it', async () => {
    vi.mocked(skillsApi.listSkills).mockResolvedValue([
      { id: 'sk1', name: 'probe-skill', display_name: 'Probe Skill', description: 'd', source: 'manual', vetting_status: 'ok', version: '1', is_builtin: false },
    ] as never)
    vi.mocked(skillsApi.listMcp).mockResolvedValue([
      { id: 'm1', name: 'Probe MCP', transport: 'stdio', command: 'echo', url: null, employee_id: 'emp-1', has_secret: false, health_status: 'unknown', discovered_tools: null, enabled: true },
    ] as never)
    const confirmSpy = vi.spyOn(window, 'confirm').mockReturnValue(false)
    try {
      render(<SkillsSection companyId="company-1" />)
      fireEvent.click(await screen.findByRole('button', { name: 'حذف من المكتبة' }))
      expect(confirmSpy.mock.calls[0][0]).toContain('Probe Skill')
      expect(skillsApi.deleteSkill).not.toHaveBeenCalled()
      fireEvent.click(await screen.findByRole('button', { name: 'حذف' }))
      expect(confirmSpy.mock.calls[1][0]).toContain('Probe MCP')
      expect(skillsApi.deleteMcp).not.toHaveBeenCalled()
      // Accepting does delete.
      confirmSpy.mockReturnValue(true)
      fireEvent.click(screen.getByRole('button', { name: 'حذف من المكتبة' }))
      await waitFor(() => expect(skillsApi.deleteSkill).toHaveBeenCalledWith('company-1', 'sk1'))
    } finally {
      confirmSpy.mockRestore()
    }
  })
})

describe('SkillsSection ZIP re-select (cycle 2026-12-30 23:33)', () => {
  afterEach(() => { cleanup(); vi.clearAllMocks() })

  // The file input kept its value after import, so choosing the
  // same ZIP a second time fired no change event and silently did
  // nothing. The handler must reset the input value.
  it('resets the file input so the same ZIP can be chosen again', async () => {
    const { container } = render(<SkillsSection companyId="company-1" />)
    await screen.findByLabelText((_c, el) => el?.id === 'skill-import')
    const input = container.querySelector('input[type="file"]') as HTMLInputElement
    expect(input).toBeTruthy()
    const file = new File(['zip-bytes'], 'skill.zip', { type: 'application/zip' })
    Object.defineProperty(input, 'files', { value: [file], configurable: true })
    fireEvent.change(input)
    await waitFor(() => expect(skillsApi.importSkillZip).toHaveBeenCalledTimes(1))
    expect(input.value).toBe('')
  })
})

describe('SkillsSection delete focus + long names (cycle hunt 2026-12-31 00:21)', () => {
  afterEach(() => { cleanup(); vi.clearAllMocks() })
  it('wraps long unbroken skill text and focus lands on next delete', async () => {
    const long = 'Y'.repeat(140)
    vi.mocked(skillsApi.listSkills)
      .mockResolvedValueOnce([
        { id: 'sk1', name: 'a' + long, display_name: 'A' + long, description: 'D' + long, source: 'manual', vetting_status: 'ok', version: '1', is_builtin: false },
        { id: 'sk2', name: 'b', display_name: 'Bee', description: 'd', source: 'manual', vetting_status: 'ok', version: '1', is_builtin: false },
      ] as never)
      .mockResolvedValue([
        { id: 'sk2', name: 'b', display_name: 'Bee', description: 'd', source: 'manual', vetting_status: 'ok', version: '1', is_builtin: false },
      ] as never)
    const confirmSpy = vi.spyOn(window, 'confirm').mockReturnValue(true)
    try {
      const { container } = render(<SkillsSection companyId="company-1" />)
      const card = (await screen.findByText('A' + long)).closest('.card') as HTMLElement
      expect(card.style.overflowWrap).toBe('anywhere')
      const deletes = container.querySelectorAll('[data-skill-delete]')
      expect(deletes.length).toBe(2)
      ;(deletes[0] as HTMLElement).focus()
      fireEvent.click(deletes[0])
      await waitFor(() => expect(skillsApi.deleteSkill).toHaveBeenCalledWith('company-1', 'sk1'))
      await waitFor(() => expect(document.activeElement).toBe(container.querySelector('[data-skill-delete]')))
      expect(document.activeElement).not.toBe(document.body)
    } finally { confirmSpy.mockRestore() }
  })
})

// Sweep 2026-12-31 05:54: creating a skill with an empty name showed
// the banner at the top but left focus on the Create button far
// below; focus the first empty field like the import form does.
describe('SkillsSection empty create focus (sweep 2026-12-31 05:54)', () => {
  afterEach(() => cleanup())
  it('focuses the skill name field when name/instructions are empty', async () => {
    render(<SkillsSection companyId="company-1" />)
    const create = await screen.findByRole('button', { name: 'إنشاء' })
    fireEvent.click(create)
    expect(await screen.findByText('أدخل اسم المهارة وتعليماتها')).toBeInTheDocument()
    expect(document.activeElement?.id).toBe('skill-name')
  })
})

describe('SkillsSection no employees (sweep 2026-12-31 08:36)', () => {
  afterEach(() => cleanup())
  it('explains why assign/link are disabled', async () => {
    const employeesApi = await import('../api/employees')
    vi.mocked(employeesApi.listEmployees).mockResolvedValueOnce([] as never)
    render(<SkillsSection companyId="company-1" />)
    const hint = await screen.findByText(/لا موظفين بعد/)
    expect(hint.id).toBe('skills-no-employees')
    expect(document.getElementById('skills-employee')?.getAttribute('aria-describedby'))
      .toBe('skills-no-employees')
  })
})

