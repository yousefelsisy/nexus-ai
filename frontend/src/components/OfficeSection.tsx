import { useCallback, useEffect, useRef, useState, Suspense, lazy } from 'react'
import { friendlyError } from '../shared/errors'
import {
  getOfficeLayoutWithPresence,
  updateOfficeLayout,
  assignEmployeeToDesk,
  createEventSource,
  parseLayout,
  serializeLayout,
  type OfficeLayoutData,
  type RoomItem,
  type DeskItem,
  type ZoneItem,
  type PresenceItem,
  type LayoutWithPresenceResponse,
} from '../api/office'
import { listEmployees, type EmployeePublic } from '../api/employees'
import { listDepartments, type DepartmentPublic } from '../api/org'
import {
  GRID_SIZE,
  generateId,
  getInitials,
  getPresenceColor,
  getPresencePulseClass,
  truncateWithTooltip,
  getDeskAt,
  getRoomAt,
  getZoneAt,
  findSelectedItem,
  wouldOverlapDesk,
  wouldOverlapRoom,
  wouldOverlapZone,
  layoutToCanvasSize,
  deskHasEmployee,
  DESK_MIN_W,
  DESK_MIN_H,
  ROOM_MIN_W,
  ROOM_MIN_H,
} from './officeHelpers'
import { DeskCharacter } from './DeskCharacter'
import { notify } from './Toasts'
import { detectRooms } from '../features/office/rooms'
const DEFAULT_THEME = { floor_color: '#dbe4f0', wall_color: '#8fa3bf', desk_color: '#b07d4f' }
import {
  getTaskBoard,
  getMemoryBoard,
  type TaskBoardResponse,
  type BoardCardPublic,
  getColumnTitle,
  getColumnOrder,
} from '../api/boards'
import { formatDate, t, tDynamic } from '../i18n'

// Lazy load 3D view (three.js in separate chunk)
const Office3DView = lazy(() =>
  import('../features/office/Office3DView').then((mod) => ({ default: mod.default }))
)

const ZOOM_STEP = 0.2
const MIN_ZOOM = 0.3
const MAX_ZOOM = 3

type Tool = 'select' | 'addRoom' | 'addDesk' | 'addZone' | 'addWall' | 'addWallH' | 'addDoor'
type SelectedItem = { type: 'room' | 'desk' | 'zone' | 'wall' | 'door'; id: string } | null
type DraggedItem = {
  type: 'desk' | 'wall' | 'door'; id: string
  startX: number; startY: number; origX: number; origY: number
  snapshot: OfficeLayoutData; moved: boolean
} | null
/** Footprint (grid cells) of the ghost preview / placed item per add tool. */
const TOOL_SIZES: Record<Exclude<Tool, 'select'>, { w: number; h: number }> = {
  addRoom: { w: 8, h: 6 }, addDesk: { w: 3, h: 2 }, addZone: { w: 8, h: 6 },
  addWall: { w: 1, h: 6 }, addWallH: { w: 6, h: 1 }, addDoor: { w: 1, h: 2 },
}
const HISTORY_LIMIT = 50
type AssignState = { employeeId: string; employeeName: string } | null

interface EmployeePresence extends PresenceItem {
  deskId?: string
  deskPosition?: { x: number; y: number; w: number; h: number }
}

export function OfficeSection({ companyId }: { companyId: string }) {
  const [layoutData, setLayoutData] = useState<OfficeLayoutData | null>(null)
  const [layoutVersion, setLayoutVersion] = useState(0)
  const [employeesPlacement, setEmployeesPlacement] = useState<Array<{
    employee_id: string
    desk_id: string
    name: string
    role: string
    desk_position: { x: number; y: number; w: number; h: number }
  }>>([])
  const [unassignedEmployees, setUnassignedEmployees] = useState<Array<{ employee_id: string; name: string; role: string }>>([])
  const [presenceMap, setPresenceMap] = useState<Map<string, PresenceItem>>(new Map())
  const [allEmployees, setAllEmployees] = useState<EmployeePublic[]>([])
  const [departments, setDepartments] = useState<DepartmentPublic[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [tool, setTool] = useState<Tool>('select')
  const [ghost, setGhost] = useState<{ x: number; y: number } | null>(null)
  const [history, setHistory] = useState<OfficeLayoutData[]>([])
  const [saveState, setSaveState] = useState<'idle' | 'saving' | 'saved'>('idle')
  const [selectedItem, setSelectedItem] = useState<SelectedItem>(null)
  const [draggedItem, setDraggedItem] = useState<DraggedItem>(null)
  const [assignState, setAssignState] = useState<AssignState>(null)
  const [pan, setPan] = useState({ x: 0, y: 0 })
  const [zoom, setZoom] = useState(1)
  const [unsavedChanges, setUnsavedChanges] = useState(false)
  const [showDetailPanel, setShowDetailPanel] = useState<{ employee: EmployeePresence; deskId: string } | null>(null)
  const [renameInput, setRenameInput] = useState<string | null>(null)
  const [resizeWidth, setResizeWidth] = useState(0)
  const [resizeHeight, setResizeHeight] = useState(0)
  const [versionConflict, setVersionConflict] = useState(false)
  const [layoutUpdateNotice, setLayoutUpdateNotice] = useState(false)
  const [viewMode, setViewMode] = useState<'2d' | '3d'>('2d')
  const [taskBoard, setTaskBoard] = useState<TaskBoardResponse | null>(null)
  const [memoryBoard, setMemoryBoard] = useState<BoardCardPublic[]>([])
  const [boardsLoading, setBoardsLoading] = useState(false)
  const [showTaskBoard, setShowTaskBoard] = useState(true)
  const [showMemoryBoard, setShowMemoryBoard] = useState(true)

  const svgRef = useRef<SVGSVGElement>(null)
  const canvasContainerRef = useRef<HTMLDivElement>(null)
  const fittedRef = useRef(false)
  const panStartRef = useRef<{ x: number; y: number } | null>(null)
  const eventSourceRef = useRef<EventSource | null>(null)
  const lastSavedRef = useRef<string | null>(null)
  const suppressCanvasClickRef = useRef(false)

  // Load initial data
  const loadData = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const [layoutRes, employees, depts] = await Promise.all([
        getOfficeLayoutWithPresence(companyId),
        listEmployees(companyId),
        listDepartments(companyId).catch(() => [] as DepartmentPublic[]),
      ])
      setDepartments(depts)
      const parsed = parseLayout(layoutRes.layout)
      setLayoutData(parsed)
      lastSavedRef.current = serializeLayout(parsed)
      setHistory([])
      setSaveState('idle')
      setLayoutVersion(layoutRes.version)
      setEmployeesPlacement(layoutRes.employees_placement)
      setUnassignedEmployees(layoutRes.unassigned_employees)
      setAllEmployees(employees)

      // Build presence map from employees_placement
      const presence = new Map<string, PresenceItem>()
      for (const emp of layoutRes.employees_placement) {
        presence.set(emp.employee_id, {
          employee_id: emp.employee_id,
          name: emp.name,
          title: emp.role,
          status: 'idle',
          status_text: '',
          current_task: null,
          model_name: null,
        })
      }
      setPresenceMap(presence)
    } catch (e) {
      setError(friendlyError(e, t("فشل تحميل المكتب")))
    } finally {
      setLoading(false)
    }
  }, [companyId])

  useEffect(() => {
    loadData()
  }, [loadData])

  // Load boards data
  const loadBoards = useCallback(async () => {
    setBoardsLoading(true)
    try {
      const [tasks, memory] = await Promise.all([
        getTaskBoard(companyId),
        getMemoryBoard(companyId),
      ])
      setTaskBoard(tasks)
      setMemoryBoard(memory)
    } catch (e) {
      console.error('Failed to load boards:', e)
    } finally {
      setBoardsLoading(false)
    }
  }, [companyId])

  useEffect(() => {
    loadBoards()
  }, [loadBoards])

  // SSE connection. layoutVersion/unsavedChanges are read through a ref:
  // depending on presenceMap/layoutVersion here closed and reopened the
  // EventSource on every snapshot, causing an endless reconnect loop.
  const sseStateRef = useRef({ layoutVersion, unsavedChanges })
  sseStateRef.current = { layoutVersion, unsavedChanges }
  useEffect(() => {
    const token = localStorage.getItem('access_token')
    if (!token) return

    const es = createEventSource(companyId, (event) => {
      const { layoutVersion: currentVersion, unsavedChanges: dirty } = sseStateRef.current
      if (event.type === 'presence_snapshot') {
        const newPresence = new Map<string, PresenceItem>()
        for (const emp of event.data.employees || []) {
          newPresence.set(emp.employee_id, emp)
        }
        setPresenceMap(newPresence)
        if (event.data.version !== undefined && event.data.version !== currentVersion) {
          if (!dirty) {
            // Reload layout if version changed and no unsaved changes
            loadData()
          } else {
            setLayoutUpdateNotice(true)
          }
        }
      } else if (event.type === 'presence_changed') {
        setPresenceMap((prev) => {
          const newPresence = new Map<string, PresenceItem>(prev)
          for (const emp of event.data.employees || []) {
            newPresence.set(emp.employee_id, emp)
          }
          return newPresence
        })
      } else if (event.type === 'layout_updated') {
        if (!dirty) {
          loadData()
        } else {
          setLayoutUpdateNotice(true)
        }
      }
    })

    eventSourceRef.current = es
    return () => {
      es.close()
    }
  }, [companyId, loadData])


  // Fit whole layout into the canvas on first load (never clipped)
  useEffect(() => {
    if (!layoutData || fittedRef.current || viewMode !== '2d') return
    const el = canvasContainerRef.current
    if (!el || el.clientWidth === 0) return
    const size = layoutToCanvasSize(layoutData)
    const z = Math.min(2.4, (el.clientWidth - 32) / size.width, (Math.max(el.clientHeight, 640) - 32) / size.height)
    const zoomFit = Math.max(MIN_ZOOM, Math.min(MAX_ZOOM, z))
    setZoom(zoomFit)
    setPan({
      x: Math.max(16, (el.clientWidth - size.width * zoomFit) / 2),
      y: Math.max(16, (Math.max(el.clientHeight, 640) - size.height * zoomFit) / 2),
    })
    fittedRef.current = true
  }, [layoutData, viewMode])

  // Pan handlers
  const handlePanStart = (e: React.MouseEvent | React.TouchEvent) => {
    if (tool !== 'select' || draggedItem || assignState) return
    const clientX = 'touches' in e ? e.touches[0].clientX : e.clientX
    const clientY = 'touches' in e ? e.touches[0].clientY : e.clientY
    panStartRef.current = { x: clientX - pan.x, y: clientY - pan.y }
    e.preventDefault()
  }

  const handlePanMove = (e: React.MouseEvent | React.TouchEvent) => {
    if (!panStartRef.current) return
    const clientX = 'touches' in e ? e.touches[0].clientX : e.clientX
    const clientY = 'touches' in e ? e.touches[0].clientY : e.clientY
    setPan({ x: clientX - panStartRef.current.x, y: clientY - panStartRef.current.y })
  }

  const handlePanEnd = () => {
    panStartRef.current = null
  }

  // Wheel zoom
  const handleWheel = (e: React.WheelEvent) => {
    e.preventDefault()
    const rect = svgRef.current?.getBoundingClientRect()
    if (!rect) return
    const mouseX = e.clientX - rect.left
    const mouseY = e.clientY - rect.top
    const zoomFactor = e.deltaY > 0 ? 1 - ZOOM_STEP : 1 + ZOOM_STEP
    const newZoom = Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, zoom * zoomFactor))
    setZoom(newZoom)
    // Adjust pan to zoom toward mouse position
    setPan((prev) => ({
      x: mouseX - (mouseX - prev.x) * (newZoom / zoom),
      y: mouseY - (mouseY - prev.y) * (newZoom / zoom),
    }))
  }

  const zoomIn = () => setZoom((z) => Math.min(MAX_ZOOM, z + ZOOM_STEP))
  const zoomOut = () => setZoom((z) => Math.max(MIN_ZOOM, z - ZOOM_STEP))
  const zoomReset = () => {
    setZoom(1)
    setPan({ x: 0, y: 0 })
  }

  // Layout coordinates are grid cells; the SVG is scaled by zoom and
  // translated by pan, and its bounding rect already includes both, so
  // client -> cells is (client - rect origin) / zoom / GRID_SIZE.
  const clientToCellFloat = (clientX: number, clientY: number) => {
    const rect = svgRef.current?.getBoundingClientRect()
    if (!rect) return null
    return {
      x: (clientX - rect.left) / zoom / GRID_SIZE,
      y: (clientY - rect.top) / zoom / GRID_SIZE,
    }
  }
  const clientToCell = (clientX: number, clientY: number) => {
    const f = clientToCellFloat(clientX, clientY)
    return f ? { x: Math.max(0, Math.floor(f.x)), y: Math.max(0, Math.floor(f.y)) } : null
  }

  const pushHistory = (snapshot: OfficeLayoutData) =>
    setHistory((prev) => [...prev.slice(-(HISTORY_LIMIT - 1)), snapshot])

  /** Single funnel for layout edits: records undo history + dirty state. */
  const mutateLayout = (
    fn: (l: OfficeLayoutData) => OfficeLayoutData,
    opts: { history?: boolean } = {},
  ) => {
    if (!layoutData) return
    if (opts.history !== false) pushHistory(layoutData)
    const normalized = {
      ...layoutData,
      theme: { ...DEFAULT_THEME, ...(layoutData.theme ?? {}) },
      walls: layoutData.walls ?? [],
      doors: layoutData.doors ?? [],
      detected_rooms: layoutData.detected_rooms ?? [],
    }
    setLayoutData(fn(normalized))
    setUnsavedChanges(true)
    setSaveState('idle')
  }

  const handleUndo = () => {
    const previous = history[history.length - 1]
    if (!previous) return
    setHistory(history.slice(0, -1))
    setLayoutData(previous)
    setSelectedItem(null)
    const dirty = serializeLayout(previous) !== lastSavedRef.current
    setUnsavedChanges(dirty)
    setSaveState(dirty ? 'idle' : 'saved')
  }

  const cancelTool = useCallback(() => {
    setTool('select')
    setGhost(null)
    setAssignState(null)
  }, [])

  const placeAt = (activeTool: Exclude<Tool, 'select'>, cell: { x: number; y: number }) => {
    if (!layoutData) return
    const { w, h } = TOOL_SIZES[activeTool]
    if (activeTool === 'addRoom') {
      const item: RoomItem = { id: generateId('room'), name: t("غرفة جديدة"), ...cell, w, h, color: '#e0e0e0' }
      mutateLayout((l) => ({ ...l, rooms: [...l.rooms, item] }))
      setSelectedItem({ type: 'room', id: item.id })
    } else if (activeTool === 'addDesk') {
      const item: DeskItem = {
        id: generateId('desk'),
        label: t("مكتب {0}", { 0: layoutData.desks.length + 1 }),
        ...cell, w, h,
      }
      mutateLayout((l) => ({ ...l, desks: [...l.desks, item] }))
      setSelectedItem({ type: 'desk', id: item.id })
    } else if (activeTool === 'addZone') {
      const item: ZoneItem = { id: generateId('zone'), name: t("منطقة جديدة"), ...cell, w, h, color: '#d0e0ff' }
      mutateLayout((l) => ({ ...l, zones: [...l.zones, item] }))
      setSelectedItem({ type: 'zone', id: item.id })
    } else if (activeTool === 'addDoor') {
      const item = { id: generateId('door'), ...cell, w, h }
      mutateLayout((l) => ({ ...l, doors: [...(l.doors ?? []), item] }))
      setSelectedItem({ type: 'door', id: item.id })
    } else {
      const item = { id: generateId('wall'), ...cell, w, h }
      mutateLayout((l) => ({ ...l, walls: [...(l.walls ?? []), item] }))
      setSelectedItem({ type: 'wall', id: item.id })
    }
    // Tool stays active for placing several items; Esc / re-click stops.
  }

  // Selection / placement
  const handleCanvasClick = (e: React.MouseEvent<HTMLElement>) => {
    if (suppressCanvasClickRef.current) {
      suppressCanvasClickRef.current = false
      return
    }
    if (draggedItem) return
    const cell = clientToCell(e.clientX, e.clientY)
    if (!cell) return
    const { x, y } = cell

    if (tool !== 'select') {
      placeAt(tool, cell)
      return
    }

    if (assignState) {
      const desk = layoutData && getDeskAt(layoutData, x, y)
      if (desk) {
        handleAssign(assignState.employeeId, desk.id)
      }
      setAssignState(null)
      return
    }

    const desk = layoutData && getDeskAt(layoutData, x, y)
    if (desk && desk.employee_id) {
      const presence = presenceMap.get(desk.employee_id)
      if (presence) {
        setShowDetailPanel({ employee: { ...presence, deskId: desk.id, deskPosition: { x: desk.x, y: desk.y, w: desk.w, h: desk.h } }, deskId: desk.id })
      }
      setSelectedItem({ type: 'desk', id: desk.id })
      return
    }

    const room = layoutData && getRoomAt(layoutData, x, y)
    if (room) {
      setSelectedItem({ type: 'room', id: room.id })
      return
    }

    const zone = layoutData && getZoneAt(layoutData, x, y)
    if (zone) {
      setSelectedItem({ type: 'zone', id: zone.id })
      return
    }

    setSelectedItem(null)
  }

  // Drag desks / walls / doors with 1-cell grid snap
  const startDrag = (
    e: { clientX: number; clientY: number; stopPropagation: () => void },
    type: 'desk' | 'wall' | 'door',
    item: { id: string; x: number; y: number },
  ) => {
    if (tool !== 'select' || assignState || !layoutData) return
    e.stopPropagation()
    const f = clientToCellFloat(e.clientX, e.clientY)
    if (!f) return
    // Walls/doors have no canvas-click action of their own; desks keep
    // theirs (detail panel) unless the drag actually moved.
    if (type !== 'desk') suppressCanvasClickRef.current = true
    setDraggedItem({
      type, id: item.id, startX: f.x, startY: f.y,
      origX: item.x, origY: item.y, snapshot: layoutData, moved: false,
    })
    setSelectedItem({ type, id: item.id })
  }

  const dragMove = (clientX: number, clientY: number) => {
    if (!draggedItem || !layoutData) return
    const f = clientToCellFloat(clientX, clientY)
    if (!f) return
    const newX = Math.max(0, Math.round(draggedItem.origX + (f.x - draggedItem.startX)))
    const newY = Math.max(0, Math.round(draggedItem.origY + (f.y - draggedItem.startY)))
    const key = draggedItem.type === 'desk' ? 'desks' : draggedItem.type === 'wall' ? 'walls' : 'doors'
    const current = (layoutData[key] ?? []).find((i) => i.id === draggedItem.id)
    if (!current || (current.x === newX && current.y === newY)) return
    if (draggedItem.type === 'desk' &&
        wouldOverlapDesk(layoutData, draggedItem.id, newX, newY, current.w, current.h)) return
    if (!draggedItem.moved) {
      pushHistory(draggedItem.snapshot)
      setDraggedItem({ ...draggedItem, moved: true })
    }
    setLayoutData({
      ...layoutData,
      [key]: (layoutData[key] ?? []).map((i) =>
        i.id === draggedItem.id ? { ...i, x: newX, y: newY } : i),
    })
    setUnsavedChanges(true)
    setSaveState('idle')
  }

  const endDrag = () => {
    if (draggedItem?.moved) suppressCanvasClickRef.current = true
    setDraggedItem(null)
    handlePanEnd()
  }

  const handleCanvasMouseMove = (e: React.MouseEvent) => {
    if (tool !== 'select') setGhost(clientToCell(e.clientX, e.clientY))
    if (draggedItem) dragMove(e.clientX, e.clientY)
    else handlePanMove(e)
  }

  const handleCanvasTouchMove = (e: React.TouchEvent) => {
    if (draggedItem) {
      e.preventDefault()
      dragMove(e.touches[0].clientX, e.touches[0].clientY)
    } else {
      handlePanMove(e)
    }
  }

  // Assign employee to desk
  const handleAssign = async (employeeId: string, deskId: string | null) => {
    try {
      await assignEmployeeToDesk(companyId, { employee_id: employeeId, desk_id: deskId })
      loadData()
    } catch (e) {
      setError(friendlyError(e, t("فشل التعيين")))
    }
  }

  // Save layout
  const handleSave = async () => {
    if (!layoutData || saveState === 'saving') return
    setSaveState('saving')
    try {
      const saved = await updateOfficeLayout(companyId, { layout: serializeLayout(layoutData), version: layoutVersion })
      if (saved && typeof saved.version === 'number') setLayoutVersion(saved.version)
      lastSavedRef.current = serializeLayout(layoutData)
      setUnsavedChanges(false)
      setVersionConflict(false)
      setLayoutUpdateNotice(false)
      setSaveState('saved')
      notify('success', t("تم حفظ التخطيط"))
    } catch (e) {
      setSaveState('idle')
      if (e instanceof Error && (e.message.includes('409') || e.message.includes('conflict'))) {
        setVersionConflict(true)
        setError(t("تعارض في الإصدار: تم تعديل التخطيط من مكان آخر. اضغط إعادة تحميل."))
      } else {
        setError(friendlyError(e, t("فشل الحفظ")))
      }
    }
  }

  const handleReload = () => {
    setVersionConflict(false)
    loadData()
    setUnsavedChanges(false)
  }

  const setThemeColor = (key: 'floor_color' | 'wall_color' | 'desk_color', value: string) =>
    // Colour inputs fire continuously; don't flood the undo stack.
    mutateLayout((l) => ({ ...l, theme: { ...DEFAULT_THEME, ...l.theme, [key]: value } }), { history: false })

  const itemKey = (type: NonNullable<SelectedItem>['type']) =>
    type === 'room' ? 'rooms' : type === 'desk' ? 'desks' : type === 'zone' ? 'zones'
    : type === 'wall' ? 'walls' : 'doors'

  const moveSelected = (dx: number, dy: number) => {
    if (!selectedItem) return
    const key = itemKey(selectedItem.type)
    mutateLayout((l) => ({
      ...l,
      [key]: ((l[key] ?? []) as Array<{ id: string; x: number; y: number }>).map((w) =>
        w.id === selectedItem.id ? { ...w, x: Math.max(0, w.x + dx), y: Math.max(0, w.y + dy) } : w),
    }))
  }

  const rotateSelected = () => {
    if (!selectedItem) return
    const key = itemKey(selectedItem.type)
    mutateLayout((l) => ({
      ...l,
      [key]: ((l[key] ?? []) as Array<{ id: string; w: number; h: number }>).map((w) =>
        w.id === selectedItem.id ? { ...w, w: w.h, h: w.w } : w),
    }))
  }

  const nameDetectedRoom = (room: { id: string; x: number; y: number; w: number; h: number }, name: string, head?: string | null) =>
    mutateLayout((l) => {
      const rest = (l.detected_rooms ?? []).filter((m) => m.id !== room.id)
      return { ...l, detected_rooms: [...rest, { id: room.id, name, x: room.x, y: room.y, w: room.w, h: room.h, head_employee_id: head ?? null }] }
    })

  const handleDeleteSelected = () => {
    if (!layoutData || !selectedItem) return
    const { type, id } = selectedItem
    mutateLayout((l) => {
      if (type === 'room') {
        return {
          ...l,
          rooms: l.rooms.filter((r) => r.id !== id),
          desks: l.desks.filter((d) => d.room_id !== id),
        }
      }
      const key = itemKey(type)
      return { ...l, [key]: ((l[key] ?? []) as Array<{ id: string }>).filter((w) => w.id !== id) }
    })
    setSelectedItem(null)
  }

  const handleRenameStart = () => {
    if (!selectedItem || !layoutData) return
    const item = findSelectedItem(layoutData, selectedItem.id)
    if (item) {
      setRenameInput('label' in item.item ? item.item.label : item.item.name)
    }
  }

  const handleRenameConfirm = () => {
    if (!selectedItem || !layoutData || !renameInput?.trim()) return
    const { type, id } = selectedItem
    const name = renameInput
    mutateLayout((l) => {
      if (type === 'room') return { ...l, rooms: l.rooms.map((r) => (r.id === id ? { ...r, name } : r)) }
      if (type === 'desk') return { ...l, desks: l.desks.map((d) => (d.id === id ? { ...d, label: name } : d)) }
      if (type === 'zone') return { ...l, zones: l.zones.map((z) => (z.id === id ? { ...z, name } : z)) }
      return l
    })
    setRenameInput(null)
  }

  const handleResizeChange = (dimension: 'width' | 'height', delta: number) => {
    if (!selectedItem || !layoutData) return
    const item = findSelectedItem(layoutData, selectedItem.id)
    if (!item) return
    const min = dimension === 'width'
      ? (item.type === 'desk' ? DESK_MIN_W : ROOM_MIN_W)
      : (item.type === 'desk' ? DESK_MIN_H : ROOM_MIN_H)
    const current = dimension === 'width' ? item.item.w : item.item.h
    const newSize = Math.max(min, current + delta)
    const w = dimension === 'width' ? newSize : item.item.w
    const h = dimension === 'height' ? newSize : item.item.h
    const overlaps =
      item.type === 'room' ? wouldOverlapRoom(layoutData, item.item.id, item.item.x, item.item.y, w, h)
      : item.type === 'desk' ? wouldOverlapDesk(layoutData, item.item.id, item.item.x, item.item.y, w, h)
      : wouldOverlapZone(layoutData, item.item.id, item.item.x, item.item.y, w, h)
    if (overlaps) return
    const key = itemKey(item.type)
    mutateLayout((l) => ({
      ...l,
      [key]: ((l[key] ?? []) as Array<{ id: string }>).map((it) =>
        it.id === item.item.id ? { ...it, w, h } : it),
    }))
    if (dimension === 'width') setResizeWidth(newSize)
    else setResizeHeight(newSize)
  }

  // Start assign mode from unassigned list
  const startAssign = (emp: { employee_id: string; name: string; role: string }) => {
    setAssignState({ employeeId: emp.employee_id, employeeName: emp.name })
  }

  // Close detail panel
  const closeDetailPanel = () => setShowDetailPanel(null)

  // Unassign from detail panel
  const handleUnassign = async () => {
    if (!showDetailPanel) return
    await handleAssign(showDetailPanel.employee.employee_id, null)
    closeDetailPanel()
  }

  // Handle employee selection from 3D view
  const handle3DSelectEmployee = useCallback((employeeId: string) => {
    if (!layoutData) return
    const desk = layoutData.desks.find((d) => d.employee_id === employeeId)
    if (desk) {
      const presence = presenceMap.get(employeeId)
      if (presence) {
        setShowDetailPanel({
          employee: { ...presence, deskId: desk.id, deskPosition: { x: desk.x, y: desk.y, w: desk.w, h: desk.h } },
          deskId: desk.id,
        })
      }
      setSelectedItem({ type: 'desk', id: desk.id })
    }
  }, [layoutData, presenceMap])

  // Build-mode keyboard: Esc cancels tool/assign, Ctrl+Z undo,
  // R rotates, Delete deletes, arrows nudge the selection by 1 cell.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null
      const typing = !!target && (target.tagName === 'INPUT' || target.tagName === 'TEXTAREA' ||
        target.tagName === 'SELECT' || target.isContentEditable)
      if (e.key === 'Escape') {
        if (typing) { target?.blur(); return }
        cancelTool()
        return
      }
      if (typing) return
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'z' && !e.shiftKey) {
        e.preventDefault()
        handleUndo()
      } else if (e.key === 'Delete' && selectedItem) {
        e.preventDefault()
        handleDeleteSelected()
      } else if ((e.key === 'r' || e.key === 'R') && !e.ctrlKey && !e.metaKey && !e.altKey && selectedItem) {
        rotateSelected()
      } else if (selectedItem && e.key.startsWith('Arrow')) {
        e.preventDefault()
        const d = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key]
        if (d) moveSelected(d[0], d[1])
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  })

  const canvasSize = layoutData ? layoutToCanvasSize(layoutData) : { width: 480, height: 320 }
  const selected = selectedItem && layoutData ? findSelectedItem(layoutData, selectedItem.id) : null

  // Update resize inputs when selection changes
  useEffect(() => {
    if (selected) {
      setResizeWidth(selected.item.w)
      setResizeHeight(selected.item.h)
    } else {
      setResizeWidth(0)
      setResizeHeight(0)
    }
  }, [selected])

  const building = tool !== 'select' || draggedItem?.type === 'wall' || draggedItem?.type === 'door'
  const detectedRooms = layoutData ? detectRooms(layoutData) : []
  // While a wall/door ghost hovers, preview the room it would enclose.
  const previewLayout = layoutData && ghost && (tool === 'addWall' || tool === 'addWallH' || tool === 'addDoor')
    ? {
        ...layoutData,
        [tool === 'addDoor' ? 'doors' : 'walls']: [
          ...((tool === 'addDoor' ? layoutData.doors : layoutData.walls) ?? []),
          { id: '__ghost__', ...ghost, ...TOOL_SIZES[tool] },
        ],
      }
    : layoutData
  const previewRooms = previewLayout ? detectRooms(previewLayout) : []

  if (loading) {
    return <div className="section-loading">{t("جاري تحميل المكتب...")}</div>
  }

  if (error && !layoutData) {
    return <div className="error-message">{error}</div>
  }

  return (
    <div className="office-section">
      <div className="office-header">
        <h2>{t("المكتب")}</h2>
        <div className="office-header-actions">
          {unsavedChanges && <span className="unsaved-indicator">{t("⬤ تغييرات غير محفوظة")}</span>}
          {!unsavedChanges && saveState === 'saved' && (
            <span className="saved-indicator" role="status">✓ {t("تم حفظ التخطيط")}</span>
          )}
          {versionConflict && (
            <div className="version-conflict">
              <span>{t("تم تحديث التخطيط من جلسة أخرى")}</span>
              <button className="btn btn-secondary" onClick={handleReload}>
                {t("إعادة تحميل")}
              </button>
            </div>
          )}
          {layoutUpdateNotice && (
            <div className="layout-notice">
              <span>{t("تحديث متاح (لديك تغييرات غير محفوظة)")}</span>
              <button className="btn btn-secondary" onClick={() => { loadData(); setLayoutUpdateNotice(false); }}>
                {t("تطبيق التحديث")}
              </button>
            </div>
          )}
          <div className="toolbar-group" style={{ marginLeft: 'auto' }}>
            <button
              className={`btn ${viewMode === '2d' ? 'btn-primary' : 'btn-secondary'}`}
              onClick={() => setViewMode('2d')}
              aria-pressed={viewMode === '2d'}
              disabled={viewMode === '3d' && loading}
            >
              {t("ثنائي الأبعاد")}
            </button>
            <button
              className={`btn ${viewMode === '3d' ? 'btn-primary' : 'btn-secondary'}`}
              onClick={() => setViewMode('3d')}
              aria-pressed={viewMode === '3d'}
              disabled={viewMode === '2d' && loading}
            >
              {t("ثلاثي الأبعاد")}
            </button>
          </div>
          <button className="btn btn-primary" onClick={handleSave} disabled={!unsavedChanges || saveState === 'saving'}>
            {saveState === 'saving' ? t("جاري الحفظ...") : t("حفظ")}
          </button>
        </div>
      </div>

      {error && <div className="error-message">{error}</div>}

      <div className="office-toolbar">
          <div className="toolbar-group office-tools" role="toolbar" aria-label={t("أدوات البناء")}>
            <span className="office-tools-label">{t("أدوات البناء")}</span>
            {([
              ['select', '↖', t("تحديد")],
              ['addRoom', '▭', t("إضافة غرفة")],
              ['addDesk', '▬', t("إضافة مكتب")],
              ['addZone', '▨', t("إضافة منطقة")],
              ['addWall', '┃', t("إضافة حائط")],
              ['addWallH', '━', t("حائط أفقي")],
              ['addDoor', '◧', t("إضافة باب")],
            ] as Array<[Tool, string, string]>).map(([id, icon, label]) => (
              <button
                key={id}
                type="button"
                data-tool={id}
                className={`btn office-tool ${tool === id ? 'btn-primary office-tool-active' : 'btn-secondary'}`}
                aria-pressed={tool === id}
                disabled={viewMode !== '2d'}
                onClick={() => {
                  if (id === 'select' || tool === id) cancelTool()
                  else { setTool(id); setAssignState(null) }
                }}
              >
                <span aria-hidden="true">{icon}</span> {label}
              </button>
            ))}
            <button type="button" className="btn btn-secondary" onClick={handleUndo}
              disabled={history.length === 0 || viewMode !== '2d'} title="Ctrl+Z">
              <span aria-hidden="true">↩</span> {t("تراجع")}
            </button>
            <button type="button" className="btn btn-secondary" onClick={rotateSelected}
              disabled={!selectedItem || viewMode !== '2d'} title="R">
              <span aria-hidden="true">⟳</span> {t("تدوير")}
            </button>
            <button type="button" className="btn btn-danger" onClick={handleDeleteSelected}
              disabled={!selectedItem || viewMode !== '2d'} title="Delete">
              {t("حذف المحدد")}
            </button>
          </div>
          <div className="office-build-hint" role="status" aria-live="polite" data-testid="build-hint">
            {viewMode !== '2d'
              ? t("التحرير في العرض ثنائي الأبعاد")
              : tool === 'select'
                ? t("اسحب المكاتب والحوائط والأبواب لتحريكها. R للتدوير، Delete للحذف، Ctrl+Z للتراجع.")
                : t("حرّك المؤشر فوق المخطط واضغط للإضافة في المكان المظلّل. اضغط Esc للإلغاء أو اضغط الأداة مجددًا للإيقاف.")}
            {building && previewRooms.length > 0 && (
              <span className="office-build-rooms"> · {t("غرف مكتشفة: {0}", { 0: previewRooms.length })}</span>
            )}
          </div>
          <div className="toolbar-group">
            <button className="btn btn-secondary" onClick={zoomOut} aria-label={t("تصغير")}>−</button>
            <span className="zoom-display">{Math.round(zoom * 100)}%</span>
            <button className="btn btn-secondary" onClick={zoomIn} aria-label={t("تكبير")}>+</button>
            <button className="btn btn-secondary" onClick={zoomReset}>{t("إعادة تعيين")}</button>
          </div>
          <div className="toolbar-group office-theme-controls">
            <label>{t("لون الأرضية")}<input type="color" aria-label={t("لون الأرضية")} value={layoutData?.theme?.floor_color ?? DEFAULT_THEME.floor_color} onChange={e => setThemeColor('floor_color', e.target.value)} /></label>
            <label>{t("لون الحوائط")}<input type="color" aria-label={t("لون الحوائط")} value={layoutData?.theme?.wall_color ?? DEFAULT_THEME.wall_color} onChange={e => setThemeColor('wall_color', e.target.value)} /></label>
            <label>{t("لون المكاتب")}<input type="color" aria-label={t("لون المكاتب")} value={layoutData?.theme?.desk_color ?? DEFAULT_THEME.desk_color} onChange={e => setThemeColor('desk_color', e.target.value)} /></label>
            {selectedItem && (<>
              <button className="btn btn-secondary" aria-label={t("تحريك لليسار")} onClick={() => moveSelected(-1, 0)}>←</button>
              <button className="btn btn-secondary" aria-label={t("تحريك لليمين")} onClick={() => moveSelected(1, 0)}>→</button>
              <button className="btn btn-secondary" aria-label={t("تحريك لأعلى")} onClick={() => moveSelected(0, -1)}>↑</button>
              <button className="btn btn-secondary" aria-label={t("تحريك لأسفل")} onClick={() => moveSelected(0, 1)}>↓</button>
            </>)}
          </div>
          <div className="toolbar-group">
            {selected && (
              <>
                <button className="btn btn-secondary" onClick={handleRenameStart}>
                  {t("إعادة تسمية")}
                </button>
                {renameInput !== null && (
                  <>
                    <input
                      type="text"
                      value={renameInput}
                      onChange={(e) => setRenameInput(e.target.value)}
                      onKeyDown={(e) => e.key === 'Enter' && handleRenameConfirm()}
                      placeholder={t("الاسم الجديد")}
                      style={{ width: 120 }}
                    />
                    <button className="btn btn-primary" onClick={handleRenameConfirm}>
                      {t("موافق")}
                    </button>
                  </>
                )}
              </>
            )}
          </div>
        </div>

      <div className="office-main">
        {viewMode === '2d' && (
          <div
            ref={canvasContainerRef}
            className={`office-canvas-container${tool !== 'select' ? ' is-building' : ''}`}
            data-testid="office-canvas"
            onMouseDown={handlePanStart}
            onMouseMove={handleCanvasMouseMove}
            onMouseUp={endDrag}
            onMouseLeave={() => { setGhost(null); endDrag() }}
            onTouchStart={handlePanStart}
            onTouchMove={handleCanvasTouchMove}
            onTouchEnd={endDrag}
            onWheel={handleWheel}
            onClick={handleCanvasClick}
          >
            <svg
              ref={svgRef}
              width={canvasSize.width}
              height={canvasSize.height}
              style={{
                transform: `translate(${pan.x}px, ${pan.y}px) scale(${zoom})`,
                transformOrigin: '0 0',
              }}
            >
              {/* Grid */}
              <defs>
                <pattern id="grid" width={GRID_SIZE} height={GRID_SIZE} patternUnits="userSpaceOnUse">
                  <path d={`M ${GRID_SIZE} 0 L 0 0 0 ${GRID_SIZE}`} fill="none" stroke="var(--color-border)" strokeWidth="0.5" />
                </pattern>
              </defs>
              <rect width={canvasSize.width} height={canvasSize.height} fill={layoutData?.theme?.floor_color ?? DEFAULT_THEME.floor_color} fillOpacity={0.55} />
              <rect width={canvasSize.width} height={canvasSize.height} fill="url(#grid)" />

              {/* Zones (bottom layer) */}
              {layoutData?.zones.map((zone) => (
                <g key={zone.id}>
                  <rect
                    x={zone.x * GRID_SIZE}
                    y={zone.y * GRID_SIZE}
                    width={zone.w * GRID_SIZE}
                    height={zone.h * GRID_SIZE}
                    fill={zone.color || '#d0e0ff'}
                    fillOpacity={0.45}
                    stroke={zone.color || '#3b82f6'}
                    strokeWidth={1.5}
                    strokeDasharray="4,4"
                    rx={6}
                  />
                  <rect x={zone.x * GRID_SIZE + 6} y={zone.y * GRID_SIZE + 6}
                    width={Math.max(84, zone.name.length * 10 + 20)} height={20} rx={10}
                    fill="var(--color-bg-primary)" fillOpacity={0.9} stroke={zone.color || '#3b82f6'} strokeOpacity={0.55} />
                  <text
                    x={zone.x * GRID_SIZE + 15}
                    y={zone.y * GRID_SIZE + 20}
                    fontSize={12}
                    fill="var(--color-text-primary)"
                    fontWeight={700}
                  >
                    {zone.name}
                  </text>
                </g>
              ))}

              {/* Rooms */}
              {layoutData?.rooms.map((room) => (
                <g key={room.id}>
                  <rect
                    x={room.x * GRID_SIZE}
                    y={room.y * GRID_SIZE}
                    width={room.w * GRID_SIZE}
                    height={room.h * GRID_SIZE}
                    fill={room.color || '#e0e0e0'}
                    fillOpacity={0.5}
                    stroke={selectedItem?.type === 'room' && selectedItem.id === room.id ? 'var(--color-accent)' : 'var(--color-border)'}
                    strokeWidth={selectedItem?.type === 'room' && selectedItem.id === room.id ? 2 : 1}
                  />
                </g>
              ))}


              {/* Department zones: colored rug + name pill around each
                  department's seated desks (real department data/color) */}
              {departments.map((dept) => {
                const memberIds = new Set(allEmployees.filter(e => e.department_id === dept.id).map(e => e.id))
                const desks = (layoutData?.desks ?? []).filter(d => d.employee_id && memberIds.has(d.employee_id))
                if (!desks.length) return null
                const pad = 14
                const x0 = Math.min(...desks.map(d => d.x)) * GRID_SIZE - pad
                const y0 = Math.min(...desks.map(d => d.y)) * GRID_SIZE - pad
                const x1 = Math.max(...desks.map(d => d.x + d.w)) * GRID_SIZE + pad
                const y1 = Math.max(...desks.map(d => d.y + d.h)) * GRID_SIZE + 82
                const color = dept.color || '#64748b'
                const labelW = Math.max(76, dept.name.length * 10 + 28)
                return (
                  <g key={`dept-zone-${dept.id}`} pointerEvents="none">
                    <rect x={x0} y={y0} width={x1 - x0} height={y1 - y0} rx={16}
                      fill={color} fillOpacity={0.1} stroke={color} strokeOpacity={0.55}
                      strokeWidth={1.5} strokeDasharray="6,5" />
                    <rect x={x0 + 8} y={y1 - 24} width={labelW} height={20} rx={10}
                      fill="var(--color-bg-primary)" fillOpacity={0.94} stroke={color} strokeOpacity={0.6} />
                    <circle cx={x0 + 20} cy={y1 - 14} r={4.5} fill={color} />
                    <text x={x0 + 30} y={y1 - 10} fontSize={11.5} fontWeight={700} fill="var(--color-text-primary)">{dept.name}</text>
                  </g>
                )
              })}

            {/* Desks */}
            {layoutData?.desks.map((desk) => {
              const isSelected = selectedItem?.type === 'desk' && selectedItem.id === desk.id
              const isDragging = draggedItem?.id === desk.id
              const presence = desk.employee_id ? presenceMap.get(desk.employee_id) : null
              const { display: labelDisplay } = truncateWithTooltip(desk.label, 12)
              const employeeName = desk.employee_id
                ? allEmployees.find((e) => e.id === desk.employee_id)?.name || ''
                : ''
              const { display: nameDisplay } = truncateWithTooltip(employeeName, 14)

              return (
                <g key={desk.id}>
                  <rect
                    data-testid={`desk-${desk.id}`}
                    x={desk.x * GRID_SIZE}
                    y={desk.y * GRID_SIZE}
                    width={desk.w * GRID_SIZE}
                    height={desk.h * GRID_SIZE}
                    fill={layoutData?.theme?.desk_color ?? DEFAULT_THEME.desk_color} fillOpacity={deskHasEmployee(desk) ? 0.55 : 0.3}
                    stroke={isSelected || isDragging ? 'var(--color-accent)' : deskHasEmployee(desk) ? '#d97706' : 'var(--color-border)'}
                    strokeWidth={isSelected || isDragging ? 2 : 1.5}
                    rx={8}
                    style={{ cursor: isDragging ? 'grabbing' : 'grab' }}
                    onMouseDown={(e) => startDrag(e, 'desk', desk)}
                    onTouchStart={(e) => startDrag({ clientX: e.touches[0].clientX, clientY: e.touches[0].clientY, stopPropagation: () => e.stopPropagation() }, 'desk', desk)}
                  />
                  {!desk.employee_id && (
                  <text
                    x={desk.x * GRID_SIZE + desk.w * GRID_SIZE / 2}
                    y={desk.y * GRID_SIZE + 18}
                    textAnchor="middle"
                    fontSize={11}
                    fill="var(--color-text-secondary)"
                    fontWeight={500}
                  >
                    {labelDisplay}
                  </text>
                  )}
                  {desk.employee_id && (
                    <>
                      <DeskCharacter
                        employeeId={desk.employee_id}
                        name={presence?.name || employeeName}
                        status={presence?.status || 'idle'}
                        statusText={presence ? tDynamic(presence.status_text) : ''}
                        deskWidth={desk.w * GRID_SIZE}
                        deskHeight={desk.h * GRID_SIZE}
                        x={desk.x * GRID_SIZE}
                        y={desk.y * GRID_SIZE}
                      />
                      {/* Employee name below desk */}
                      <text
                        x={desk.x * GRID_SIZE + desk.w * GRID_SIZE / 2}
                        y={desk.y * GRID_SIZE + desk.h * GRID_SIZE + 34}
                        textAnchor="middle"
                        fontSize={10}
                        fill="var(--color-text-secondary)"
                      >
                        {nameDisplay}
                      </text>
                      {/* Status text below name */}
                      <text
                        x={desk.x * GRID_SIZE + desk.w * GRID_SIZE / 2}
                        y={desk.y * GRID_SIZE + desk.h * GRID_SIZE + 48}
                        textAnchor="middle"
                        fontSize={9}
                        fill={getPresenceColor(presence?.status || 'idle')}
                        fontWeight={500}
                      >
                        {presence ? tDynamic(presence.status_text) : ''}
                      </text>
                    </>
                  )}
                </g>
              )
            })}

            {/* Room labels on top, with pill background so characters never hide them */}
            {layoutData?.rooms.map((room) => (
              <g key={`label-${room.id}`} pointerEvents="none">
                <rect x={room.x * GRID_SIZE + 6} y={room.y * GRID_SIZE + 4}
                  width={Math.max(84, room.name.length * 10 + 20)} height={20} rx={10}
                  fill="var(--color-bg-primary)" fillOpacity={0.92} stroke="var(--color-border)" />
                <text x={room.x * GRID_SIZE + 15} y={room.y * GRID_SIZE + 18}
                  fontSize={12} fill="var(--color-text-primary)" fontWeight={700}>
                  {room.name}
                </text>
              </g>
            ))}

            {/* Detected enclosed rooms: highlighted live while building,
                including the room a hovered wall/door ghost would enclose */}
            {previewRooms.map(room => (
              <g key={`detected-${room.id}`} pointerEvents="none"
                data-testid={building ? 'detected-room-preview' : 'detected-room'}>
                <rect x={room.x * GRID_SIZE} y={room.y * GRID_SIZE} width={room.w * GRID_SIZE} height={room.h * GRID_SIZE}
                  fill="#22c55e" fillOpacity={building ? 0.18 : 0.08}
                  stroke="#22c55e" strokeWidth={building ? 2.5 : 1} strokeDasharray="3,3" rx={4} />
                {building && (
                  <rect x={room.x * GRID_SIZE + 6} y={room.y * GRID_SIZE + 4}
                    width={Math.max(96, (room.name || t("غرفة مكتشفة")).length * 10 + 20)} height={20} rx={10}
                    fill="var(--color-bg-primary)" fillOpacity={0.92} stroke="#22c55e" strokeOpacity={0.6} />
                )}
                <text x={room.x * GRID_SIZE + (building ? 15 : 8)} y={room.y * GRID_SIZE + (building ? 18 : 16)}
                  fontSize={11} fontWeight={700} fill="var(--color-text-primary)">
                  {room.name || t("غرفة مكتشفة")}
                </text>
              </g>
            ))}
            {/* Walls */}
            {(layoutData?.walls ?? []).map(wall => (
              <rect key={wall.id} data-testid={`wall-${wall.id}`} x={wall.x * GRID_SIZE} y={wall.y * GRID_SIZE}
                width={wall.w * GRID_SIZE} height={wall.h * GRID_SIZE}
                fill={layoutData?.theme?.wall_color ?? DEFAULT_THEME.wall_color}
                stroke={selectedItem?.type === 'wall' && selectedItem.id === wall.id ? 'var(--color-accent)' : '#475569'}
                strokeWidth={selectedItem?.type === 'wall' && selectedItem.id === wall.id ? 3 : 1.5} rx={3}
                style={{ cursor: draggedItem?.id === wall.id ? 'grabbing' : 'grab' }}
                onMouseDown={(e) => startDrag(e, 'wall', wall)}
                onTouchStart={(e) => startDrag({ clientX: e.touches[0].clientX, clientY: e.touches[0].clientY, stopPropagation: () => e.stopPropagation() }, 'wall', wall)} />
            ))}
            {/* Doors: opening with swing arc */}
            {(layoutData?.doors ?? []).map(door => (
              <g key={door.id} data-testid={`door-${door.id}`}
                style={{ cursor: draggedItem?.id === door.id ? 'grabbing' : 'grab' }}
                onMouseDown={(e) => startDrag(e, 'door', door)}
                onTouchStart={(e) => startDrag({ clientX: e.touches[0].clientX, clientY: e.touches[0].clientY, stopPropagation: () => e.stopPropagation() }, 'door', door)}>
                <rect x={door.x * GRID_SIZE} y={door.y * GRID_SIZE} width={door.w * GRID_SIZE} height={door.h * GRID_SIZE}
                  fill="var(--color-bg-primary)" stroke={selectedItem?.type === 'door' && selectedItem.id === door.id ? 'var(--color-accent)' : '#b45309'}
                  strokeWidth={2} strokeDasharray="4,2" />
                <path d={`M ${door.x * GRID_SIZE} ${door.y * GRID_SIZE + door.h * GRID_SIZE} A ${door.h * GRID_SIZE} ${door.h * GRID_SIZE} 0 0 1 ${door.x * GRID_SIZE + door.h * GRID_SIZE} ${door.y * GRID_SIZE}`}
                  fill="none" stroke="#b45309" strokeWidth={1.2} />
              </g>
            ))}

            {/* Drag preview */}
            {draggedItem && layoutData && (() => {
              const key = draggedItem.type === 'desk' ? 'desks' : draggedItem.type === 'wall' ? 'walls' : 'doors'
              const item = (layoutData[key] ?? []).find((i) => i.id === draggedItem.id)
              if (!item) return null
              return (
                <rect
                  x={item.x * GRID_SIZE} y={item.y * GRID_SIZE}
                  width={item.w * GRID_SIZE} height={item.h * GRID_SIZE}
                  fill="var(--color-accent)" fillOpacity={0.2}
                  stroke="var(--color-accent)" strokeWidth={2} strokeDasharray="4,4"
                  pointerEvents="none"
                />
              )
            })()}

            {/* Ghost preview following the cursor while an add tool is active */}
            {tool !== 'select' && ghost && (
              <g pointerEvents="none">
                <rect
                  data-testid="build-ghost"
                  x={ghost.x * GRID_SIZE} y={ghost.y * GRID_SIZE}
                  width={TOOL_SIZES[tool].w * GRID_SIZE} height={TOOL_SIZES[tool].h * GRID_SIZE}
                  fill="var(--color-accent)" fillOpacity={0.25}
                  stroke="var(--color-accent)" strokeWidth={2} strokeDasharray="5,3" rx={4}
                />
                <text
                  x={ghost.x * GRID_SIZE + (TOOL_SIZES[tool].w * GRID_SIZE) / 2}
                  y={ghost.y * GRID_SIZE + (TOOL_SIZES[tool].h * GRID_SIZE) / 2 + 5}
                  textAnchor="middle" fontSize={16} fontWeight={700} fill="var(--color-accent)"
                >+</text>
              </g>
            )}
          </svg>
        </div>
      )}

      {viewMode === '3d' && layoutData && (
        <div className="office-3d-wrapper" data-testid="office-3d-container">
          {/* "Editing happens in 2D" note lives in the build hint above. */}
          <Suspense fallback={<div style={{ height: '100%', display: 'flex', alignItems: 'center', justifyContent: 'center', color: 'var(--color-text-secondary)' }}>{t("جاري تحميل العرض ثلاثي الأبعاد...")}</div>}>
            <Office3DView
              layout={layoutData}
              presenceMap={presenceMap}
              onSelectEmployee={handle3DSelectEmployee}
              selectedEmployeeId={showDetailPanel?.employee.employee_id ?? null}
              onFallbackTo2D={() => setViewMode('2d')}
            />
          </Suspense>
        </div>
      )}

        {/* Right sidebar: Unassigned employees + Detail panel */}
        <div className="office-sidebar">
          <div className="sidebar-section detected-rooms-panel">
            <h3>{t("الغرف المكتشفة")}</h3>
            {layoutData && detectedRooms.length === 0 && (
              <p className="empty-state">{t("ابنِ حوائط حول مكاتب وسيكتشف المشروع الغرفة تلقائيًا.")}</p>
            )}
            {detectedRooms.map((room, idx) => {
              const occupants = room.desks.filter(d => d.employee_id)
                .map(d => allEmployees.find(e => e.id === d.employee_id)).filter(Boolean) as EmployeePublic[]
              const rankOrder = ['ceo', 'department_head', 'team_lead', 'senior', 'member', 'intern']
              const head = occupants.find(e => e.id === room.headEmployeeId)
                ?? [...occupants].sort((a, b) => rankOrder.indexOf(a.rank) - rankOrder.indexOf(b.rank))[0]
              const working = occupants.filter(e => presenceMap.get(e.id)?.status === 'working')
              return (
                <div key={room.id} className="detected-room-card">
                  <input type="text" aria-label={t("اسم الغرفة")} placeholder={`${t("غرفة مكتشفة")} ${idx + 1}`}
                    defaultValue={room.name} key={`${room.id}-${room.name}`}
                    onBlur={e => nameDetectedRoom(room, e.target.value, room.headEmployeeId)} />
                  <p>{t("من فيها")}: {occupants.length ? occupants.map(e => e.name).join('، ') : t("لا أحد بعد")}</p>
                  <p>{t("يعمل الآن")}: {working.length ? working.map(e => e.name).join('، ') : '0'}</p>
                  <p>{t("المسؤول")}: {head ? head.name : t("لا أحد بعد")}</p>
                  {occupants.length > 0 && (
                    <select aria-label={t("المسؤول")} value={room.headEmployeeId ?? head?.id ?? ''}
                      onChange={e => nameDetectedRoom(room, room.name, e.target.value)}>
                      {occupants.map(e => <option key={e.id} value={e.id}>{e.name}</option>)}
                    </select>
                  )}
                </div>
              )
            })}
          </div>

          <div className="sidebar-section">
            <h3>{t("موظفون غير معينين (")}{unassignedEmployees.length})</h3>
            {assignState && (
              <div className="assign-mode-banner">
                {t("وضع التعيين: {0} — اضغط على مكتب لتعيين، أو اضغط ESC للإلغاء", { 0: assignState.employeeName })}
              </div>
            )}
            <ul className="unassigned-list">
              {unassignedEmployees.map((emp) => (
                <li key={emp.employee_id} className="unassigned-item" onClick={() => startAssign(emp)}>
                  <span className="unassigned-name">{emp.name}</span>
                  <span className="unassigned-role">{emp.role}</span>
                </li>
              ))}
              {unassignedEmployees.length === 0 && (
                <li className="empty-state">{t("جميع الموظفين معينون")}</li>
              )}
            </ul>
          </div>

          {/* Boards Panels */}
          <div className="sidebar-section boards-panel" style={{ animation: 'fadeSlideIn 0.4s ease-out' }}>
            <button
              className="board-toggle"
              onClick={() => setShowTaskBoard(!showTaskBoard)}
              aria-expanded={showTaskBoard}
              style={{
                width: '100%',
                display: 'flex',
                justifyContent: 'space-between',
                alignItems: 'center',
                padding: '10px 12px',
                background: 'var(--color-bg-secondary)',
                border: '1px solid var(--color-border)',
                borderRadius: 'var(--border-radius)',
                fontSize: '0.95rem',
                fontWeight: 600,
                color: 'var(--color-text-primary)',
                cursor: 'pointer',
                textAlign: 'right',
              }}
            >
              <span>{t("لوحة المهام")}</span>
              <span style={{ transform: showTaskBoard ? 'rotate(0deg)' : 'rotate(-90deg)', transition: 'transform 0.2s' }}>
                ▸
              </span>
            </button>
            {showTaskBoard && (
              <div className="board-content" style={{ overflow: 'hidden', animation: 'slideInRight 0.3s ease-out' }}>
                {boardsLoading ? (
                  <div className="board-loading" style={{ padding: '16px', textAlign: 'center', color: 'var(--color-text-secondary)' }}>
                    {t("جاري تحميل اللوحة...")}
                  </div>
                ) : taskBoard && taskBoard.columns ? (
                  <>
                    <div className="kanban-mini" style={{ display: 'flex', flexDirection: 'column', gap: '12px', paddingBottom: '8px' }}>
                      {getColumnOrder().map((colKey) => {
                        const column = taskBoard.columns.find((c) => c.column === colKey)
                        if (!column) return null
                        return (
                          <div key={colKey} className="kanban-column" style={{
                            minWidth: '0', width: '100%',
                            background: 'var(--color-bg-secondary)',
                            border: '1px solid var(--color-border)',
                            borderRadius: '10px',
                            padding: '12px',
                            display: 'flex',
                            flexDirection: 'column',
                            gap: '8px',
                          }}>
                            <div className="column-header" style={{
                              display: 'flex',
                              justifyContent: 'space-between',
                              alignItems: 'center',
                              paddingBottom: '8px',
                              borderBottom: '1px solid var(--color-border)',
                            }}>
                              <span style={{ fontWeight: 700, fontSize: '0.85rem', color: 'var(--color-text-primary)' }}>
                                {getColumnTitle(colKey)}
                              </span>
                              <span style={{
                                background: 'var(--amber)',
                                color: 'var(--ink)',
                                fontSize: '0.7rem',
                                fontWeight: 700,
                                padding: '2px 8px',
                                borderRadius: '999px',
                                minWidth: '24px',
                                textAlign: 'center',
                              }}>
                                {column.cards.length}
                              </span>
                            </div>
                            <div className="column-cards" style={{ display: 'flex', flexDirection: 'column', gap: '6px', maxHeight: '280px', overflowY: 'auto' }}>
                              {column.cards.slice(0, 5).map((card) => (
                                <div key={card.id} className="mini-card" style={{
                                  background: 'var(--color-bg-primary)',
                                  border: '1px solid var(--color-border)',
                                  borderRadius: '8px',
                                  padding: '10px 12px',
                                  cursor: 'pointer',
                                  transition: 'transform 0.15s, box-shadow 0.15s, border-color 0.15s',
                                  fontSize: '0.85rem',
                                  lineHeight: '1.5',
                                }}
                                onMouseEnter={(e) => { e.currentTarget.style.transform = 'translateX(-4px)'; e.currentTarget.style.boxShadow = '0 4px 12px -4px rgba(11,20,32,.25)'; e.currentTarget.style.borderColor = 'var(--amber)'; }}
                                onMouseLeave={(e) => { e.currentTarget.style.transform = 'none'; e.currentTarget.style.boxShadow = 'none'; e.currentTarget.style.borderColor = 'var(--color-border)'; }}
                                >
                                  <div style={{ fontWeight: 600, marginBottom: '4px', color: 'var(--color-text-primary)' }}>
                                    {card.title}
                                  </div>
                                  {card.body && (
                                    <div style={{ fontSize: '0.75rem', color: 'var(--color-text-secondary)', display: '-webkit-box', WebkitLineClamp: 2, WebkitBoxOrient: 'vertical', overflow: 'hidden' }}>
                                      {card.body}
                                    </div>
                                  )}
                                </div>
                              ))}
                              {column.cards.length > 5 && (
                                <div style={{
                                  textAlign: 'center',
                                  padding: '8px',
                                  fontSize: '0.75rem',
                                  color: 'var(--color-text-secondary)',
                                  borderTop: '1px dashed var(--color-border)',
                                  marginTop: '4px',
                                }}>
                                  +{column.cards.length - 5}{t("بطاقة أخرى")}
                                </div>
                              )}
                              {column.cards.length === 0 && (
                                <div style={{
                                  textAlign: 'center',
                                  padding: '16px',
                                  fontSize: '0.85rem',
                                  color: 'var(--color-text-secondary)',
                                }}>
                                  {t("لا توجد بطاقات")}
                                </div>
                              )}
                            </div>
                          </div>
                        )
                      })}
                    </div>
                  </>
                ) : (
                  <div className="board-empty" style={{ padding: '16px', textAlign: 'center', color: 'var(--color-text-secondary)' }}>
                    {t("لا توجد بيانات")}
                  </div>
                )}
              </div>
            )}
          </div>

          <div className="sidebar-section boards-panel" style={{ animation: 'fadeSlideIn 0.4s ease-out', animationDelay: '40ms' }}>
            <button
              className="board-toggle"
              onClick={() => setShowMemoryBoard(!showMemoryBoard)}
              aria-expanded={showMemoryBoard}
              style={{
                width: '100%',
                display: 'flex',
                justifyContent: 'space-between',
                alignItems: 'center',
                padding: '10px 12px',
                background: 'var(--color-bg-secondary)',
                border: '1px solid var(--color-border)',
                borderRadius: 'var(--border-radius)',
                fontSize: '0.95rem',
                fontWeight: 600,
                color: 'var(--color-text-primary)',
                cursor: 'pointer',
                textAlign: 'right',
              }}
            >
              <span>{t("لوحة الذاكرة")}</span>
              <span style={{ transform: showMemoryBoard ? 'rotate(0deg)' : 'rotate(-90deg)', transition: 'transform 0.2s' }}>
                ▸
              </span>
            </button>
            {showMemoryBoard && (
              <div className="board-content" style={{ overflow: 'hidden', animation: 'slideInRight 0.3s ease-out' }}>
                {boardsLoading ? (
                  <div className="board-loading" style={{ padding: '16px', textAlign: 'center', color: 'var(--color-text-secondary)' }}>
                    {t("جاري تحميل اللوحة...")}
                  </div>
                ) : memoryBoard.length > 0 ? (
                  <div className="memory-list" style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
                    {memoryBoard.slice(0, 8).map((card) => (
                      <div key={card.id} className="memory-card" style={{
                        background: 'var(--color-bg-primary)',
                        border: '1px solid var(--color-border)',
                        borderRadius: '10px',
                        padding: '12px 14px',
                        transition: 'transform 0.15s, box-shadow 0.15s, border-color 0.15s',
                      }}
                      onMouseEnter={(e) => { e.currentTarget.style.transform = 'translateX(-4px)'; e.currentTarget.style.boxShadow = '0 4px 12px -4px rgba(11,20,32,.25)'; e.currentTarget.style.borderColor = 'var(--amber)'; }}
                      onMouseLeave={(e) => { e.currentTarget.style.transform = 'none'; e.currentTarget.style.boxShadow = 'none'; e.currentTarget.style.borderColor = 'var(--color-border)'; }}
                      >
                        <div style={{ fontWeight: 600, fontSize: '0.9rem', color: 'var(--color-text-primary)', marginBottom: '6px' }}>
                          {card.title}
                        </div>
                        {card.body && (
                          <div style={{ fontSize: '0.8rem', color: 'var(--color-text-secondary)', lineHeight: '1.6', display: '-webkit-box', WebkitLineClamp: 3, WebkitBoxOrient: 'vertical', overflow: 'hidden' }}>
                            {card.body}
                          </div>
                        )}
                        <div style={{ marginTop: '8px', fontSize: '0.7rem', color: 'var(--color-text-secondary)', display: 'flex', gap: '12px', flexWrap: 'wrap' }}>
                          <span>📋 {card.column}</span>
                          {card.employee_id && <span>👤 {card.employee_id}</span>}
                          <span>🕐 {formatDate(card.updated_at)}</span>
                        </div>
                      </div>
                    ))}
                    {memoryBoard.length > 8 && (
                      <div style={{
                        textAlign: 'center',
                        padding: '10px',
                        fontSize: '0.8rem',
                        color: 'var(--color-text-secondary)',
                        borderTop: '1px dashed var(--color-border)',
                        marginTop: '4px',
                      }}>
                        +{memoryBoard.length - 8}{t("ذاكرة أخرى")}
                      </div>
                    )}
                  </div>
                ) : (
                  <div className="board-empty" style={{ padding: '16px', textAlign: 'center', color: 'var(--color-text-secondary)' }}>
                    {t("لا توجد ذكريات بعد")}
                  </div>
                )}
              </div>
            )}
          </div>

          {showDetailPanel && (
            <div className="sidebar-section detail-panel">
              <div className="detail-header">
                <h3>{t("تفاصيل الموظف")}</h3>
                <button className="btn-close" onClick={closeDetailPanel}>×</button>
              </div>
              <div className="detail-content">
                <div className="detail-avatar">
                  <div className="avatar-circle">{getInitials(showDetailPanel.employee.name)}</div>
                </div>
                <div className="detail-info">
                  <div className="detail-name">{showDetailPanel.employee.name}</div>
                  <div className="detail-title">{showDetailPanel.employee.title}</div>
                  <div className="detail-status" style={{ color: getPresenceColor(showDetailPanel.employee.status) }}>
                    <span className={`presence-dot ${getPresencePulseClass(showDetailPanel.employee.status)}`}></span>
                    {showDetailPanel.employee.status_text}
                  </div>
                  {showDetailPanel.employee.current_task && (
                    <div className="detail-task">
                      <strong>{t("المهمة الحالية:")}</strong> {showDetailPanel.employee.current_task.title}
                      <br />
                      <small>{t("الحالة:")}{showDetailPanel.employee.current_task.status}</small>
                    </div>
                  )}
                  {showDetailPanel.employee.model_name && (
                    <div className="detail-model">
                      <strong>{t("النموذج:")}</strong> {showDetailPanel.employee.model_name}
                    </div>
                  )}
                </div>
                <button className="btn btn-danger" onClick={handleUnassign} style={{ marginTop: 16 }}>
                  {t("إلغاء التعيين")}
                </button>
              </div>
            </div>
          )}

          {selected && (
            <div className="sidebar-section selected-properties">
              <h3>{t("خصائص المحدد")}</h3>
              <div className="property-row">
                <label>{t("النوع:")}</label>
                <span>{selected.type === 'room' ? t("غرفة") : selected.type === 'desk' ? t("مكتب") : t("منطقة")}</span>
              </div>
              <div className="property-row">
                <label>{t("العرض:")}</label>
                <div className="stepper">
                  <button className="btn btn-secondary" onClick={() => handleResizeChange('width', -1)}>−</button>
                  <input type="number" value={resizeWidth} onChange={(e) => setResizeWidth(parseInt(e.target.value) || 0)} />
                  <button className="btn btn-secondary" onClick={() => handleResizeChange('width', 1)}>+</button>
                </div>
              </div>
              <div className="property-row">
                <label>{t("الارتفاع:")}</label>
                <div className="stepper">
                  <button className="btn btn-secondary" onClick={() => handleResizeChange('height', -1)}>−</button>
                  <input type="number" value={resizeHeight} onChange={(e) => setResizeHeight(parseInt(e.target.value) || 0)} />
                  <button className="btn btn-secondary" onClick={() => handleResizeChange('height', 1)}>+</button>
                </div>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}

