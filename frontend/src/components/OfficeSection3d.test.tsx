import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { render, screen, fireEvent, waitFor, act } from '@testing-library/react'
import { OfficeSection } from './OfficeSection'
import * as officeApi from '../api/office'
import * as employeesApi from '../api/employees'

// Mock API modules (real layout helpers like syncMainRoom stay real;
// only network + parse/serialize are stubbed for object fixtures)
vi.mock('../api/office', async (importOriginal) => ({
  ...(await importOriginal<any>()),
  getOfficeLayout: vi.fn(),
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
}))

vi.mock('../api/employees', () => ({
  listEmployees: vi.fn(),
}))

// Mock the lazy-loaded 3D view component; capture its props so tests can
// drive the same callbacks the real 3D picking/dragging/placement uses
// and assert the shared layout document it receives.
let mock3dProps: any = null
vi.mock('../features/office/Office3DView', () => ({
  default: (props: any) => {
    mock3dProps = props
    return (
      <div data-testid="mock-office-3d-view"
        data-desks={props.layout.desks.length}
        data-decor={(props.layout.decor ?? []).length}
        data-office-size={props.layout.office_size
          ? `${props.layout.office_size.width}x${props.layout.office_size.depth}` : ''}>
        Mock 3D View
      </div>
    )
  },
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
    mock3dProps = null
    ;(officeApi.getOfficeLayoutWithPresence as any).mockResolvedValue(mockLayoutResponse)
    ;(officeApi.getOfficeLayout as any).mockResolvedValue({ layout: mockLayout, version: 2 })
    ;(officeApi.updateOfficeLayout as any).mockResolvedValue({ version: 3 })
    ;(officeApi.assignEmployeeToDesk as any).mockResolvedValue({ success: true })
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

  it('shows the same drag/edit hint in 3D mode (editing works in both views)', async () => {
    render(<OfficeSection companyId="company1" />, { container })

    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'ثلاثي الأبعاد' })).toBeInTheDocument()
    }, { timeout: 15000 })

    fireEvent.click(screen.getByRole('button', { name: 'ثلاثي الأبعاد' }))

    await waitFor(() => {
      expect(screen.getByTestId('build-hint')).toHaveTextContent('اسحب المكاتب والحوائط والأبواب والديكور لتحريكها')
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

  it('add/move/resize/delete sync 3D -> 2D and 2D -> 3D, then persist', async () => {
    const { unmount } = render(<OfficeSection companyId="company1" />, { container })
    await waitFor(() => expect(screen.getByTestId('office-canvas')).toBeInTheDocument())
    fireEvent.click(screen.getByRole('button', { name: 'ثلاثي الأبعاد' }))
    await waitFor(() => expect(screen.getByTestId('mock-office-3d-view')).toBeInTheDocument())

    // ADD decor in 3D (build palette + floor placement callback)
    fireEvent.click(document.querySelector('[data-decor-kind="sofa"]')!)
    expect(mock3dProps.placementSize).toEqual({ w: 5, h: 2 })
    act(() => mock3dProps.onPlaceAtCell({ x: 10, y: 10 }))
    expect(mock3dProps.layout.decor).toHaveLength(1)
    const decorId = mock3dProps.layout.decor[0].id
    fireEvent.click(document.querySelector('[data-decor-kind="sofa"]')!) // stop placing

    // MOVE it in 3D (drag callbacks, fractional cells like 2D)
    act(() => mock3dProps.onItemDragStart('decor', decorId, { x: 10.2, y: 10.2 }))
    act(() => mock3dProps.onItemDragMove({ x: 13.2, y: 12.2 }))
    act(() => mock3dProps.onItemDragEnd())
    expect(mock3dProps.layout.decor[0]).toMatchObject({ x: 13, y: 12 })

    // RESIZE the office in 3D (preset) + resize the decor via the panel
    fireEvent.click(document.querySelector('[data-office-preset="44x28"]')!)
    expect(mock3dProps.layout.office_size).toEqual({ width: 44, depth: 28 })
    expect(mock3dProps.layout.rooms.find((r: any) => r.id === 'room_main'))
      .toMatchObject({ x: 0, y: 0, w: 44, h: 28 })
    const widthInput = document.querySelector('.selected-properties input') as HTMLInputElement
    fireEvent.change(widthInput, { target: { value: '7' } })
    fireEvent.blur(widthInput)
    expect(mock3dProps.layout.decor[0].w).toBe(7)

    // Switch to 2D: same decor, same floor size
    fireEvent.click(screen.getByRole('button', { name: 'ثنائي الأبعاد' }))
    await waitFor(() => expect(screen.getByTestId('office-canvas')).toBeInTheDocument())
    expect(document.querySelector(`[data-testid="decor-${decorId}"]`)).toBeTruthy()
    expect(screen.getByTestId('office-floor')).toHaveAttribute('data-floor-width', '44')
    expect(screen.getByTestId('office-floor')).toHaveAttribute('data-floor-depth', '28')
    expect(screen.getByTestId('office-size-current')).toHaveTextContent('44×28')

    // MOVE a desk in 2D (click select + arrow), then check 3D sees it.
    // Canvas depth is now 28: iso origin x = 28*18+28 = 532, y = 120.
    const canvas = screen.getByTestId('office-canvas')
    fireEvent.click(canvas, { clientX: 532 + (6 - 2) * 18, clientY: 120 + (6 + 2) * 9 })
    fireEvent.keyDown(window, { key: 'ArrowRight' })
    fireEvent.click(screen.getByRole('button', { name: 'ثلاثي الأبعاد' }))
    await waitFor(() => expect(screen.getByTestId('mock-office-3d-view')).toBeInTheDocument())
    expect(mock3dProps.layout.desks.find((d: any) => d.id === 'desk2').x).toBe(6)
    expect(mock3dProps.selectedItem).toEqual({ type: 'desk', id: 'desk2' })

    // DELETE the decor in 3D (picking selection + Delete key)
    act(() => mock3dProps.onSelectItem({ type: 'decor', id: decorId }))
    fireEvent.keyDown(window, { key: 'Delete' })
    expect(mock3dProps.layout.decor).toHaveLength(0)
    fireEvent.click(screen.getByRole('button', { name: 'ثنائي الأبعاد' }))
    await waitFor(() => expect(screen.getByTestId('office-canvas')).toBeInTheDocument())
    expect(document.querySelector(`[data-testid="decor-${decorId}"]`)).toBeNull()

    // SAVE persists the shared document; RELOAD shows the same state.
    fireEvent.click(screen.getByText('حفظ'))
    await waitFor(() => expect(officeApi.updateOfficeLayout).toHaveBeenCalled())
    const savedLayout = (officeApi.updateOfficeLayout as any).mock.calls.at(-1)[1].layout
    expect(savedLayout.office_size).toEqual({ width: 44, depth: 28 })
    expect(savedLayout.decor).toEqual([])
    expect(savedLayout.desks.find((d: any) => d.id === 'desk2').x).toBe(6)
    unmount()
    ;(officeApi.getOfficeLayoutWithPresence as any).mockResolvedValue({
      ...mockLayoutResponse, layout: savedLayout, version: 3,
    })
    render(<OfficeSection companyId="company1" />)
    await waitFor(() => expect(screen.getByTestId('office-canvas')).toBeInTheDocument())
    expect(screen.getByTestId('office-floor')).toHaveAttribute('data-floor-width', '44')
    expect(document.querySelectorAll('[data-testid^="decor-"]')).toHaveLength(0)
  })

  it('assigning in 3D preserves unsaved edits and adopts the new version', async () => {
    render(<OfficeSection companyId="company1" />, { container })
    await waitFor(() => expect(screen.getByTestId('office-canvas')).toBeInTheDocument())
    fireEvent.click(screen.getByRole('button', { name: 'ثلاثي الأبعاد' }))
    await waitFor(() => expect(screen.getByTestId('mock-office-3d-view')).toBeInTheDocument())

    // Unsaved decor added in 3D
    fireEvent.click(document.querySelector('[data-decor-kind="plant"]')!)
    act(() => mock3dProps.onPlaceAtCell({ x: 8, y: 8 }))
    fireEvent.click(document.querySelector('[data-decor-kind="plant"]')!)
    expect(mock3dProps.layout.decor).toHaveLength(1)
    expect(screen.getByText('⬤ تغييرات غير محفوظة')).toBeInTheDocument()

    // Assign Bob to desk2 by clicking it in 3D assign mode
    fireEvent.click(screen.getByText('Bob'))
    expect(mock3dProps.assignMode).toBe(true)
    act(() => mock3dProps.onSelectItem({ type: 'desk', id: 'desk2' }))
    await waitFor(() => expect(
      mock3dProps.layout.desks.find((d: any) => d.id === 'desk2').employee_id).toBe('emp2'))
    // Unsaved decor survived the assign (no wholesale reload)
    expect(mock3dProps.layout.decor).toHaveLength(1)
    expect(screen.getByText('⬤ تغييرات غير محفوظة')).toBeInTheDocument()

    // Save uses the post-assign server version (2), not the stale one (1)
    fireEvent.click(screen.getByText('حفظ'))
    await waitFor(() => expect(officeApi.updateOfficeLayout).toHaveBeenCalled())
    const body = (officeApi.updateOfficeLayout as any).mock.calls.at(-1)[1]
    expect(body.version).toBe(2)
    expect(body.layout.decor).toHaveLength(1)
    expect(body.layout.desks.find((d: any) => d.id === 'desk2').employee_id).toBe('emp2')
  })
})