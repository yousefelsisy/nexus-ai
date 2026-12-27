import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react'
import { EmployeesSection } from './EmployeesSection'
import { DepartmentsSection } from './DepartmentsSection'
import * as employeesApi from '../api/employees'
import * as orgApi from '../api/org'

vi.mock('../api/employees', () => ({
  listEmployees: vi.fn(),
  createEmployee: vi.fn(),
  updateEmployee: vi.fn(),
  deleteEmployee: vi.fn(),
  listDepartments: vi.fn(),
  EMPLOYEE_RANKS: [{ value: 'member', label: 'عضو' }],
  TASK_SCOPES: [{ value: 'own', label: 'مهامي فقط' }],
  MEMORY_SCOPES: [{ value: 'company', label: 'شركة' }],
  ACTION_PERMISSIONS: [{ key: 'can_hire', label: 'توظيف' }],
}))
vi.mock('../api/providers', () => ({ listProviders: vi.fn(async () => []) }))
vi.mock('../api/tasks', () => ({ listTasks: vi.fn(async () => []) }))
vi.mock('../api/companies', () => ({ listCompanies: vi.fn(async () => []) }))
vi.mock('../api/org', () => ({
  listDepartments: vi.fn(),
  createDepartment: vi.fn(),
  getDepartment: vi.fn(),
  updateDepartment: vi.fn(),
  deleteDepartment: vi.fn(),
  getOrgChart: vi.fn(),
  getRankLabel: (rank: string) => rank,
  getRankColor: () => '#64748b',
}))
vi.mock('./Round4', () => ({
  EmployeeDrawer: () => null,
  ErrorState: ({ message }: { message: string }) => <div>{message}</div>,
}))

describe('employee create modal', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    ;(employeesApi.listEmployees as ReturnType<typeof vi.fn>).mockResolvedValue([])
    ;(employeesApi.listDepartments as ReturnType<typeof vi.fn>).mockResolvedValue([])
    ;(employeesApi.createEmployee as ReturnType<typeof vi.fn>).mockResolvedValue({ id: 'e1' })
  })

  it('opens a large centered dialog portalled to body, Esc closes it', async () => {
    render(<EmployeesSection companyId="company-1" />)
    const openButtons = await screen.findAllByRole('button', { name: 'إنشاء موظف' })
    fireEvent.click(openButtons[0])

    const dialog = await screen.findByRole('dialog')
    expect(dialog).toHaveClass('nx-modal-card')
    // Portalled: direct overlay under <body>, not nested in the section.
    expect(dialog.closest('.nx-modal-overlay')?.parentElement).toBe(document.body)
    expect(within(dialog).getByLabelText('الاسم')).toBeInTheDocument()
    expect(within(dialog).getByLabelText('الدور')).toBeInTheDocument()
    expect(document.body.style.overflow).toBe('hidden')

    fireEvent.keyDown(window, { key: 'Escape' })
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
    expect(document.body.style.overflow).toBe('')
  })

  it('creates from the modal and closes on save', async () => {
    render(<EmployeesSection companyId="company-1" />)
    fireEvent.click((await screen.findAllByRole('button', { name: 'إنشاء موظف' }))[0])
    const dialog = await screen.findByRole('dialog')
    fireEvent.change(within(dialog).getByLabelText('الاسم'), { target: { value: 'سارة' } })
    fireEvent.change(within(dialog).getByLabelText('الدور'), { target: { value: 'مصممة' } })
    fireEvent.click(within(dialog).getByRole('button', { name: 'حفظ' }))
    await waitFor(() => expect(employeesApi.createEmployee).toHaveBeenCalled())
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
  })
})

describe('department create modal', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    ;(orgApi.listDepartments as ReturnType<typeof vi.fn>).mockResolvedValue([])
    ;(orgApi.getOrgChart as ReturnType<typeof vi.fn>).mockResolvedValue({ tree: [], departments: [] })
    ;(orgApi.createDepartment as ReturnType<typeof vi.fn>).mockResolvedValue({
      id: 'd1', name: 'الهندسة', description: null, color: '#16a34a', head_employee_id: null,
    })
  })

  it('opens a large centered dialog with colour swatches and creates', async () => {
    render(<DepartmentsSection companyId="company-1" myRole="owner" />)
    fireEvent.click(await screen.findByRole('button', { name: 'إضافة قسم' }))

    const dialog = await screen.findByRole('dialog')
    expect(dialog).toHaveClass('nx-modal-card')
    expect(dialog.closest('.nx-modal-overlay')?.parentElement).toBe(document.body)
    expect(within(dialog).getAllByRole('button', { name: /اللون #/ })).toHaveLength(8)

    fireEvent.change(within(dialog).getByLabelText('اسم القسم *'), { target: { value: 'الهندسة' } })
    fireEvent.click(within(dialog).getByRole('button', { name: 'اللون #16a34a' }))
    fireEvent.click(within(dialog).getByRole('button', { name: 'إنشاء' }))
    await waitFor(() => expect(orgApi.createDepartment).toHaveBeenCalledWith(
      'company-1', expect.objectContaining({ name: 'الهندسة', color: '#16a34a' })))
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
  })
})
