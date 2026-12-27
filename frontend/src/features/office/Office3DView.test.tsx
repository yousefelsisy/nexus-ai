import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { render, screen, fireEvent, act, waitFor } from '@testing-library/react'
import Office3DView, { floorPointToCell } from './Office3DView'
import type { OfficeLayoutData, PresenceItem } from '../../api/office'

// Mock Three.js to always fail (simulate jsdom without WebGL)
vi.mock('three', () => {
  return {
    WebGLRenderer: class {
      constructor() {
        throw new Error('WebGL not supported in test environment')
      }
    },
    OrthographicCamera: vi.fn(),
    Scene: vi.fn(),
    Group: vi.fn(),
    Mesh: vi.fn(),
    Sprite: vi.fn(),
    BoxGeometry: vi.fn(),
    CylinderGeometry: vi.fn(),
    RingGeometry: vi.fn(),
    PlaneGeometry: vi.fn(),
    MeshLambertMaterial: vi.fn(),
    MeshBasicMaterial: vi.fn(),
    SpriteMaterial: vi.fn(),
    AmbientLight: vi.fn(),
    DirectionalLight: vi.fn(),
    Raycaster: vi.fn(),
    Vector2: vi.fn(),
    Vector3: vi.fn(),
    Color: class { offsetHSL() { return { getHexString: () => '#e5e7eb' } } getHexString() { return '#ffffff' } },
    PCFSoftShadowMap: 'PCFSoftShadowMap',
    ACESFilmicToneMapping: 'ACESFilmicToneMapping',
    Clock: class { getDelta() { return 1 / 60 } },
  }
})

// Mock OrbitControls
vi.mock('three/examples/jsm/controls/OrbitControls.js', () => ({
  OrbitControls: vi.fn(),
}))

const makeLayout = (overrides: Partial<OfficeLayoutData> = {}): OfficeLayoutData => ({
  schema_version: 1,
  rooms: [
    { id: 'room1', name: 'Office', x: 0, y: 0, w: 10, h: 8, color: '#ff0000' },
  ],
  desks: [
    { id: 'desk1', label: 'A1', x: 1, y: 1, w: 3, h: 2, room_id: 'room1', employee_id: 'emp1' },
    { id: 'desk2', label: 'A2', x: 5, y: 1, w: 3, h: 2, room_id: 'room1', employee_id: 'emp2' },
  ],
  zones: [],
  ...overrides,
})

const makePresenceMap = (): Map<string, PresenceItem> => {
  const map = new Map<string, PresenceItem>()
  map.set('emp1', {
    employee_id: 'emp1',
    name: 'Alice',
    title: 'Developer',
    status: 'working',
    status_text: 'coding',
    current_task: { id: 'task1', title: 'Task 1', status: 'in_progress' },
    model_name: 'model-1',
  })
  map.set('emp2', {
    employee_id: 'emp2',
    name: 'Bob',
    title: 'Designer',
    status: 'idle',
    status_text: '',
    current_task: null,
    model_name: null,
  })
  return map
}

describe('Office3DView', () => {
  const onSelectEmployee = vi.fn()
  let container: HTMLDivElement

  beforeEach(() => {
    vi.clearAllMocks()
    onSelectEmployee.mockClear()
    container = document.createElement('div')
    container.style.width = '800px'
    container.style.height = '600px'
    document.body.appendChild(container)
  })

  afterEach(() => {
    document.body.removeChild(container)
  })

  it('renders fallback when WebGL is not available (jsdom)', async () => {
    render(
      <Office3DView
        layout={makeLayout()}
        presenceMap={makePresenceMap()}
        onSelectEmployee={onSelectEmployee} onFallbackTo2D={vi.fn()}
      />,
      { container }
    )

    // Wait for fallback to render
    await waitFor(() => {
      expect(screen.getByTestId('office3d-fallback')).toBeInTheDocument()
    }, { timeout: 10000 })

    expect(screen.getByText('تعذر تحميل العرض ثلاثي الأبعاد')).toBeInTheDocument()
    expect(screen.getByText('WebGL not supported in test environment')).toBeInTheDocument()
    expect(screen.getByText('إعادة المحاولة')).toBeInTheDocument()
    expect(screen.getByText('التبديل للعرض ثنائي الأبعاد')).toBeInTheDocument()
  })

  it('shows fallback 2D toggle button', async () => {
    render(
      <Office3DView
        layout={makeLayout()}
        presenceMap={makePresenceMap()}
        onSelectEmployee={onSelectEmployee} onFallbackTo2D={vi.fn()}
      />,
      { container }
    )

    await waitFor(() => {
      expect(screen.getByTestId('office3d-fallback')).toBeInTheDocument()
    }, { timeout: 10000 })

    const toggleBtn = screen.getByText('التبديل للعرض ثنائي الأبعاد')
    expect(toggleBtn).toBeInTheDocument()
  })

  it('disposes resources on unmount without errors', () => {
    const { unmount } = render(
      <Office3DView
        layout={makeLayout()}
        presenceMap={makePresenceMap()}
        onSelectEmployee={onSelectEmployee} onFallbackTo2D={vi.fn()}
      />,
      { container }
    )

    unmount()
    // If we get here without errors, cleanup worked
    expect(true).toBe(true)
  })
})

describe('3D floor placement mapping', () => {
  it('maps a floor point to its layout cell, clamped to the origin', () => {
    // WORLD_SCALE = 0.42 m per cell.
    expect(floorPointToCell({ x: 0, z: 0 })).toEqual({ x: 0, y: 0 })
    expect(floorPointToCell({ x: 0.42 * 5 + 0.1, z: 0.42 * 3 + 0.2 })).toEqual({ x: 5, y: 3 })
    expect(floorPointToCell({ x: -2, z: -1 })).toEqual({ x: 0, y: 0 })
  })
})
