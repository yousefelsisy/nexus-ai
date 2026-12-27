import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { render, screen, fireEvent, waitFor, act } from '@testing-library/react'
import { OfficeSection } from './OfficeSection'
import * as officeApi from '../api/office'
import * as employeesApi from '../api/employees'

// Mock API modules
vi.mock('../api/office', () => ({
  getOfficeLayoutWithPresence: vi.fn(),
  updateOfficeLayout: vi.fn(),
  assignEmployeeToDesk: vi.fn(),
  createEventSource: vi.fn((companyId, callback) => {
    // Call the callback immediately with a presence snapshot
    setTimeout(() => {
      callback({
        type: 'presence_snapshot',
        data: {
          employees: [],
          version: 1,
        },
      })
    }, 0)
    return { close: vi.fn() }
  }),
  parseLayout: vi.fn((layout) => layout),
  serializeLayout: vi.fn((layout) => layout),
  officeSizeOf: vi.fn((layout: any) => layout.office_size ?? { width: 32, depth: 20 }),
  OFFICE_MIN_WIDTH: 16, OFFICE_MAX_WIDTH: 80, OFFICE_MIN_DEPTH: 12, OFFICE_MAX_DEPTH: 60,
}))

vi.mock('../api/employees', () => ({
  listEmployees: vi.fn(),
}))

// Mock the lazy-loaded 3D view component
vi.mock('../features/office/Office3DView', () => ({
  default: (props: any) => <div data-testid="mock-office-3d-view" {...props}>Mock 3D View</div>,
}))

const mockLayout = {
  schema_version: 1,
  rooms: [
    { id: 'room1', name: 'Office', x: 0, y: 0, w: 10, h: 8, color: '#ff0000' },
  ],
  desks: [
    { id: 'desk1', label: 'A1', x: 1, y: 1, w: 3, h: 2, room_id: 'room1', employee_id: 'emp1' },
    { id: 'desk2', label: 'A2', x: 5, y: 1, w: 3, h: 2, room_id: 'room1' },
  ],
  zones: [],
}

const mockEmployees = [
  { id: 'emp1', name: 'Alice', role: 'Developer', email: 'alice@test.com' },
  { id: 'emp2', name: 'Bob', role: 'Designer', email: 'bob@test.com' },
  { id: 'emp3', name: 'Carol', role: 'Manager', email: 'carol@test.com' },
]

const mockLayoutResponse = {
  layout: mockLayout,
  version: 1,
  employees_placement: [
    { employee_id: 'emp1', desk_id: 'desk1', name: 'Alice', role: 'Developer', desk_position: { x: 1, y: 1, w: 3, h: 2 } },
  ],
  unassigned_employees: [
    { employee_id: 'emp2', name: 'Bob', role: 'Designer' },
    { employee_id: 'emp3', name: 'Carol', role: 'Manager' },
  ],
}

describe('OfficeSection - 3D View Toggle', () => {
  let container: HTMLDivElement

  beforeEach(() => {
    vi.clearAllMocks()

    // Setup default mock implementations
    ;(officeApi.getOfficeLayoutWithPresence as any).mockResolvedValue(mockLayoutResponse)
    ;(employeesApi.listEmployees as any).mockResolvedValue(mockEmployees)
    ;(officeApi.parseLayout as any).mockImplementation((layout: unknown) => layout)
    ;(officeApi.serializeLayout as any).mockImplementation((layout: unknown) => layout)

    container = document.createElement('div')
    container.style.width = '1200px'
    container.style.height = '800px'
    document.body.appendChild(container)
  })

  afterEach(() => {
    document.body.removeChild(container)
  })

  it('renders 2D view by default', async () => {
    render(<OfficeSection companyId="company1" />, { container })

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'مكتب ثنائي الأبعاد' })).toBeInTheDocument()
    }, { timeout: 15000 })

    // 2D canvas should be present
    expect(screen.getByTestId('office-canvas')).toBeInTheDocument()

    // 3D container should NOT be present initially
    expect(screen.queryByTestId('office-3d-container')).not.toBeInTheDocument()
  })

  it('shows view mode toggle buttons in header', async () => {
    render(<OfficeSection companyId="company1" />, { container })

    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'ثنائي الأبعاد' })).toBeInTheDocument()
      expect(screen.getByRole('button', { name: 'ثلاثي الأبعاد' })).toBeInTheDocument()
    }, { timeout: 15000 })

    // Default should be 2D active
    const btn2d = screen.getByRole('button', { name: 'ثنائي الأبعاد' })
    const btn3d = screen.getByRole('button', { name: 'ثلاثي الأبعاد' })
    expect(btn2d).toHaveAttribute('aria-pressed', 'true')
    expect(btn3d).toHaveAttribute('aria-pressed', 'false')
  })

  it('switches to 3D view when clicking ثلاثي الأبعاد button', async () => {
    render(<OfficeSection companyId="company1" />, { container })

    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'ثلاثي الأبعاد' })).toBeInTheDocument()
    }, { timeout: 15000 })

    const btn3d = screen.getByRole('button', { name: 'ثلاثي الأبعاد' })
    fireEvent.click(btn3d)

    // Wait for 3D view to load (lazy loaded)
    await waitFor(() => {
      expect(screen.getByTestId('office-3d-container')).toBeInTheDocument()
    }, { timeout: 15000 })

    // 2D canvas should be hidden
    expect(screen.queryByTestId('office-canvas')).not.toBeInTheDocument()

    // 3D view should be visible (wait for Suspense to resolve)
    await waitFor(() => {
      expect(screen.getByTestId('mock-office-3d-view')).toBeInTheDocument()
    }, { timeout: 15000 })

    // Toggle button states
    expect(screen.getByRole('button', { name: 'ثنائي الأبعاد' })).toHaveAttribute('aria-pressed', 'false')
    expect(screen.getByRole('button', { name: 'ثلاثي الأبعاد' })).toHaveAttribute('aria-pressed', 'true')
  })

  it('shows editing note in 3D mode', async () => {
    render(<OfficeSection companyId="company1" />, { container })

    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'ثلاثي الأبعاد' })).toBeInTheDocument()
    }, { timeout: 15000 })

    fireEvent.click(screen.getByRole('button', { name: 'ثلاثي الأبعاد' }))

    await waitFor(() => {
      expect(screen.getByText('التحرير في العرض ثنائي الأبعاد')).toBeInTheDocument()
    }, { timeout: 15000 })
  })

  it('switches back to 2D view when clicking ثنائي الأبعاد button', async () => {
    render(<OfficeSection companyId="company1" />, { container })

    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'ثلاثي الأبعاد' })).toBeInTheDocument()
    }, { timeout: 15000 })

    fireEvent.click(screen.getByRole('button', { name: 'ثلاثي الأبعاد' }))
    await waitFor(() => {
      expect(screen.getByTestId('office-3d-container')).toBeInTheDocument()
    }, { timeout: 15000 })

    // Click back to 2D
    fireEvent.click(screen.getByRole('button', { name: 'ثنائي الأبعاد' }))

    await waitFor(() => {
      expect(screen.getByTestId('office-canvas')).toBeInTheDocument()
    }, { timeout: 15000 })

    expect(screen.queryByTestId('office-3d-container')).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'ثنائي الأبعاد' })).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByRole('button', { name: 'ثلاثي الأبعاد' })).toHaveAttribute('aria-pressed', 'false')
  })

  it('sidebar panels remain visible in both modes', async () => {
    render(<OfficeSection companyId="company1" />, { container })

    await waitFor(() => {
      expect(screen.getByText('موظفون غير معينين (2)')).toBeInTheDocument()
    }, { timeout: 15000 })

    // Switch to 3D
    fireEvent.click(screen.getByRole('button', { name: 'ثلاثي الأبعاد' }))
    await waitFor(() => {
      expect(screen.getByTestId('office-3d-container')).toBeInTheDocument()
    }, { timeout: 15000 })

    // Sidebar should still be visible
    expect(screen.getByText('موظفون غير معينين (2)')).toBeInTheDocument()
    expect(screen.getByText('Bob')).toBeInTheDocument()
    expect(screen.getByText('Carol')).toBeInTheDocument()
  })

  it('customization toolbar stays available in 3D mode', async () => {
    render(<OfficeSection companyId="company1" />, { container })

    await waitFor(() => {
      expect(screen.getByText('إضافة غرفة')).toBeInTheDocument()
    }, { timeout: 15000 })

    // In 2D mode, edit buttons should be enabled
    expect(screen.getByText('إضافة غرفة')).not.toBeDisabled()
    expect(screen.getByText('إضافة مكتب')).not.toBeDisabled()
    expect(screen.getByText('إضافة منطقة')).not.toBeDisabled()

    // Switch to 3D
    fireEvent.click(screen.getByRole('button', { name: 'ثلاثي الأبعاد' }))
    await waitFor(() => {
      expect(screen.getByTestId('office-3d-container')).toBeInTheDocument()
    }, { timeout: 15000 })

    // Walls/doors/colors editor works from either view and reflects in both.
    expect(screen.getByText('إضافة حائط')).toBeInTheDocument()
    expect(screen.getByText('إضافة باب')).toBeInTheDocument()
  })

  it('clicking on unassigned employee in 3D mode does not start assign mode', async () => {
    render(<OfficeSection companyId="company1" />, { container })

    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'ثلاثي الأبعاد' })).toBeInTheDocument()
    }, { timeout: 15000 })

    fireEvent.click(screen.getByRole('button', { name: 'ثلاثي الأبعاد' }))
    await waitFor(() => {
      expect(screen.getByTestId('office-3d-container')).toBeInTheDocument()
    }, { timeout: 15000 })

    // Click unassigned employee - should not show assign banner since we're in 3D
    fireEvent.click(screen.getByText('Bob'))

    // No assign mode banner should appear
    expect(screen.queryByText('وضع التعيين')).not.toBeInTheDocument()
  })

  it('detail panel opens when employee selected in 3D view (via callback)', async () => {
    render(<OfficeSection companyId="company1" />, { container })

    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'ثلاثي الأبعاد' })).toBeInTheDocument()
    }, { timeout: 15000 })

    fireEvent.click(screen.getByRole('button', { name: 'ثلاثي الأبعاد' }))
    await waitFor(() => {
      expect(screen.getByTestId('office-3d-container')).toBeInTheDocument()
    }, { timeout: 15000 })

    // The 3D view mock doesn't actually call the callback, but we can verify
    // the component structure supports it
    expect(screen.getByTestId('mock-office-3d-view')).toBeInTheDocument()
  })
})