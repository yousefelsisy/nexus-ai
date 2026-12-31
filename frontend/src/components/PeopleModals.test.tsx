import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react'
import { EmployeesSection } from './EmployeesSection'
import { DepartmentsSection } from './DepartmentsSection'
import * as employeesApi from '../api/employees'
import * as providersApi from '../api/providers'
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
vi.mock('../api/providers', () => ({
  listProviders: vi.fn(async () => [{
    id: 'p1', name: 'Mock', base_url: 'http://127.0.0.1:9/v1', status: 'active',
    created_at: '', updated_at: '', has_secret: false,
  }]),
}))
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

  // Regression (sweep 2026-12-28 18:54): select provider, type a model,
  // clear the provider, save — the hidden model was submitted as an
  // orphan, so the drawer showed a model while plan preview said
  // "Model: Unknown". Clearing the provider must clear the model.
  it('does not submit an orphan model when the provider is cleared', async () => {
    render(<EmployeesSection companyId="company-1" />)
    fireEvent.click((await screen.findAllByRole('button', { name: 'إنشاء موظف' }))[0])
    const dialog = await screen.findByRole('dialog')
    fireEvent.change(within(dialog).getByLabelText('الاسم'), { target: { value: 'عمر' } })
    fireEvent.change(within(dialog).getByLabelText('الدور'), { target: { value: 'كاتب' } })
    // The dropdown must ask for providers usable in this company,
    // not the caller's own (those 403 on save in another's company).
    expect(providersApi.listProviders).toHaveBeenCalledWith('company-1')
    const providerSelect = within(dialog).getByLabelText('المزود')
    await waitFor(() => expect(within(dialog).getByRole('option', { name: 'Mock' })).toBeInTheDocument())
    fireEvent.change(providerSelect, { target: { value: 'p1' } })
    fireEvent.change(within(dialog).getByLabelText('معرف النموذج'), { target: { value: 'gpt-4' } })
    fireEvent.change(providerSelect, { target: { value: '' } })
    fireEvent.click(within(dialog).getByRole('button', { name: 'حفظ' }))
    await waitFor(() => expect(employeesApi.createEmployee).toHaveBeenCalledWith(
      'company-1',
      expect.objectContaining({ provider_connection_id: null, provider_model_id: null }),
    ))
  })

  // Regression (sweep 2026-12-29 17:54 minor, fixed 18:54): when the
  // employees request failed (offline), the page showed the error AND
  // "No employees yet" beside it, implying the team was empty.
  it('does not show the empty state beside a load error', async () => {
    ;(employeesApi.listEmployees as ReturnType<typeof vi.fn>)
      .mockRejectedValue(new Error('offline'))
    render(<EmployeesSection companyId="company-1" />)
    await screen.findByText(/فشل تحميل الموظفين|offline/)
    expect(screen.queryByText('لا يوجد موظفون. أنشئ موظفاً جديداً أولاً.')).not.toBeInTheDocument()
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

describe('department empty create focus (sweep 2026-12-31 08:36)', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    ;(orgApi.listDepartments as ReturnType<typeof vi.fn>).mockResolvedValue([])
    ;(orgApi.getOrgChart as ReturnType<typeof vi.fn>).mockResolvedValue({ tree: [], departments: [] })
  })
  it('focuses the name field on empty submit', async () => {
    render(<DepartmentsSection companyId="company-1" myRole="owner" />)
    fireEvent.click(await screen.findByRole('button', { name: 'إضافة قسم' }))
    const dialog = await screen.findByRole('dialog')
    fireEvent.click(within(dialog).getByRole('button', { name: 'إنشاء' }))
    expect(await within(dialog).findByText('املأ جميع الحقول المطلوبة')).toBeTruthy()
    expect(document.activeElement?.id).toBe('dept-name')
  })
})

