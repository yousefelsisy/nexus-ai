import { describe, it, expect, vi, afterEach } from 'vitest'
import { render, screen, cleanup } from '@testing-library/react'
import { SkillsSection } from './SkillsSection'

vi.mock('../api/skills', () => ({
  listSkills: vi.fn(async () => []),
  employeeSkills: vi.fn(async () => []),
  listMcp: vi.fn(async () => []),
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
