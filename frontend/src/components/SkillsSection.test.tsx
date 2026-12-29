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
