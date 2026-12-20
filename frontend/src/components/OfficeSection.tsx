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
import {
  GRID_SIZE,
  snapToGrid,
  snapRect,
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

type EditMode = 'none' | 'addRoom' | 'addDesk' | 'addZone'
type SelectedItem = { type: 'room' | 'desk' | 'zone'; id: string } | null
type DraggedItem = { type: 'desk'; id: string; startX: number; startY: number; origX: number; origY: number } | null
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
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [editMode, setEditMode] = useState<EditMode>('none')
  const [selectedItem, setSelectedItem] = useState<SelectedItem>(null)
  const [draggedItem, setDraggedItem] = useState<DraggedItem>(null)
  const [assignState, setAssignState] = useState<AssignState>(null)
  const [pan, setPan] = useState({ x: 0, y: 0 })
  const [zoom, setZoom] = useState(1)
  const [unsavedChanges, setUnsavedChanges] = useState(false)
  const [showDetailPanel, setShowDetailPanel] = useState<{ employee: EmployeePresence; deskId: string } | null>(null)
  const [renameInput, setRenameInput] = useState('')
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

  // Load initial data
  const loadData = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const [layoutRes, employees] = await Promise.all([
        getOfficeLayoutWithPresence(companyId),
        listEmployees(companyId),
      ])
      const parsed = parseLayout(layoutRes.layout)
      setLayoutData(parsed)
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

  // SSE connection
  useEffect(() => {
    const token = localStorage.getItem('access_token')
    if (!token) return

    const es = createEventSource(companyId, (event) => {
      if (event.type === 'presence_snapshot') {
        const newPresence = new Map<string, PresenceItem>()
        for (const emp of event.data.employees || []) {
          newPresence.set(emp.employee_id, emp)
        }
        setPresenceMap(newPresence)
        if (event.data.version !== undefined && event.data.version !== layoutVersion) {
          if (!unsavedChanges) {
            // Reload layout if version changed and no unsaved changes
            loadData()
          } else {
            setLayoutUpdateNotice(true)
          }
        }
      } else if (event.type === 'presence_changed') {
        const newPresence = new Map<string, PresenceItem>(presenceMap)
        for (const emp of event.data.employees || []) {
          newPresence.set(emp.employee_id, emp)
        }
        setPresenceMap(newPresence)
      } else if (event.type === 'layout_updated') {
        if (!unsavedChanges) {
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
  }, [companyId, layoutVersion, unsavedChanges, loadData, presenceMap])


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
    if (editMode !== 'none' || draggedItem || assignState) return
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

  // Selection
  const handleCanvasClick = (e: React.MouseEvent<HTMLElement>) => {
    if (editMode !== 'none' || draggedItem) return
    const rect = svgRef.current?.getBoundingClientRect()
    if (!rect) return
    const x = (e.clientX - rect.left - pan.x) / zoom
    const y = (e.clientY - rect.top - pan.y) / zoom

    if (assignState) {
      // Click-to-assign: assign selected employee to desk at position
      const desk = layoutData && getDeskAt(layoutData, x, y)
      if (desk) {
        handleAssign(assignState.employeeId, desk.id)
      }
      setAssignState(null)
      return
    }

    // Check for desk click (for detail panel)
    const desk = layoutData && getDeskAt(layoutData, x, y)
    if (desk && desk.employee_id) {
      const presence = presenceMap.get(desk.employee_id)
      if (presence) {
        setShowDetailPanel({ employee: { ...presence, deskId: desk.id, deskPosition: { x: desk.x, y: desk.y, w: desk.w, h: desk.h } }, deskId: desk.id })
      }
      setSelectedItem({ type: 'desk', id: desk.id })
      return
    }

    // Check for room click
    const room = layoutData && getRoomAt(layoutData, x, y)
    if (room) {
      setSelectedItem({ type: 'room', id: room.id })
      return
    }

    // Check for zone click
    const zone = layoutData && getZoneAt(layoutData, x, y)
    if (zone) {
      setSelectedItem({ type: 'zone', id: zone.id })
      return
    }

    // Clicked empty space
    setSelectedItem(null)
  }

  // Desk drag
  const handleDeskMouseDown = (e: React.MouseEvent<SVGRectElement>, desk: DeskItem) => {
    if (editMode !== 'none' || assignState) return
    e.stopPropagation()
    const rect = svgRef.current?.getBoundingClientRect()
    if (!rect) return
    const x = (e.clientX - rect.left - pan.x) / zoom
    const y = (e.clientY - rect.top - pan.y) / zoom
    setDraggedItem({ type: 'desk', id: desk.id, startX: x, startY: y, origX: desk.x, origY: desk.y })
    setSelectedItem({ type: 'desk', id: desk.id })
  }

  const handleMouseMove = (e: React.MouseEvent) => {
    if (!draggedItem || !layoutData) return
    const rect = svgRef.current?.getBoundingClientRect()
    if (!rect) return
    const x = (e.clientX - rect.left - pan.x) / zoom
    const y = (e.clientY - rect.top - pan.y) / zoom
    const dx = x - draggedItem.startX
    const dy = y - draggedItem.startY
    const newX = clampToGrid(draggedItem.origX + dx)
    const newY = clampToGrid(draggedItem.origY + dy)
    if (!wouldOverlapDesk(layoutData, draggedItem.id, newX, newY, layoutData.desks.find(d => d.id === draggedItem.id)?.w || 4, layoutData.desks.find(d => d.id === draggedItem.id)?.h || 3)) {
      setLayoutData((prev) =>
        prev
          ? {
              ...prev,
              desks: prev.desks.map((d) =>
                d.id === draggedItem.id ? { ...d, x: newX, y: newY } : d
              ),
            }
          : null
      )
      setUnsavedChanges(true)
    }
  }

  const handleMouseUp = () => {
    if (draggedItem) {
      setDraggedItem(null)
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
    if (!layoutData) return
    try {
      await updateOfficeLayout(companyId, { layout: serializeLayout(layoutData), version: layoutVersion })
      setUnsavedChanges(false)
      setVersionConflict(false)
      loadData()
    } catch (e) {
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

  // Edit mode actions
  const handleAddRoom = () => {
    if (!layoutData) return
    const canvasSize = layoutToCanvasSize(layoutData)
    const newRoom: RoomItem = {
      id: generateId('room'),
      name: t("غرفة جديدة"),
      x: snapToGrid(canvasSize.width / GRID_SIZE / 2),
      y: snapToGrid(canvasSize.height / GRID_SIZE / 2),
      w: 8,
      h: 6,
      color: '#e0e0e0',
    }
    setLayoutData({ ...layoutData, rooms: [...layoutData.rooms, newRoom] })
    setSelectedItem({ type: 'room', id: newRoom.id })
    setUnsavedChanges(true)
  }

  const handleAddDesk = () => {
    if (!layoutData) return
    const canvasSize = layoutToCanvasSize(layoutData)
    const newDesk: DeskItem = {
      id: generateId('desk'),
      label: t("مكتب {0}", { 0: layoutData.desks.length + 1 }),
      x: snapToGrid(canvasSize.width / GRID_SIZE / 2),
      y: snapToGrid(canvasSize.height / GRID_SIZE / 2),
      w: 4,
      h: 3,
    }
    setLayoutData({ ...layoutData, desks: [...layoutData.desks, newDesk] })
    setSelectedItem({ type: 'desk', id: newDesk.id })
    setUnsavedChanges(true)
  }

  const handleAddZone = () => {
    if (!layoutData) return
    const canvasSize = layoutToCanvasSize(layoutData)
    const newZone: ZoneItem = {
      id: generateId('zone'),
      name: t("منطقة جديدة"),
      x: snapToGrid(canvasSize.width / GRID_SIZE / 2),
      y: snapToGrid(canvasSize.height / GRID_SIZE / 2),
      w: 8,
      h: 6,
      color: '#d0e0ff',
    }
    setLayoutData({ ...layoutData, zones: [...layoutData.zones, newZone] })
    setSelectedItem({ type: 'zone', id: newZone.id })
    setUnsavedChanges(true)
  }

  const handleDeleteSelected = () => {
    if (!layoutData || !selectedItem) return
    if (selectedItem.type === 'room') {
      setLayoutData({ ...layoutData, rooms: layoutData.rooms.filter((r) => r.id !== selectedItem.id) })
      // Also remove desks in this room
      setLayoutData((prev) =>
        prev ? { ...prev, desks: prev.desks.filter((d) => d.room_id !== selectedItem.id) } : null
      )
    } else if (selectedItem.type === 'desk') {
      setLayoutData({ ...layoutData, desks: layoutData.desks.filter((d) => d.id !== selectedItem.id) })
    } else if (selectedItem.type === 'zone') {
      setLayoutData({ ...layoutData, zones: layoutData.zones.filter((z) => z.id !== selectedItem.id) })
    }
    setSelectedItem(null)
    setUnsavedChanges(true)
  }

  const handleRenameStart = () => {
    if (!selectedItem || !layoutData) return
    const item = findSelectedItem(layoutData, selectedItem.id)
    if (item) {
      setRenameInput('name' in item.item ? item.item.name : '')
    }
  }

  const handleRenameConfirm = () => {
    if (!selectedItem || !layoutData || !renameInput.trim()) return
    if (selectedItem.type === 'room') {
      setLayoutData({
        ...layoutData,
        rooms: layoutData.rooms.map((r) => (r.id === selectedItem.id ? { ...r, name: renameInput } : r)),
      })
    } else if (selectedItem.type === 'desk') {
      setLayoutData({
        ...layoutData,
        desks: layoutData.desks.map((d) => (d.id === selectedItem.id ? { ...d, label: renameInput } : d)),
      })
    } else if (selectedItem.type === 'zone') {
      setLayoutData({
        ...layoutData,
        zones: layoutData.zones.map((z) => (z.id === selectedItem.id ? { ...z, name: renameInput } : z)),
      })
    }
    setRenameInput('')
    setUnsavedChanges(true)
  }

  const handleResizeChange = (dimension: 'width' | 'height', delta: number) => {
    if (!selectedItem || !layoutData) return
    const item = findSelectedItem(layoutData, selectedItem.id)
    if (!item) return

    const current = dimension === 'width' ? item.item.w : item.item.h
    const newSize = Math.max(dimension === 'width' ? (item.type === 'desk' ? DESK_MIN_W : ROOM_MIN_W) : (item.type === 'desk' ? DESK_MIN_H : ROOM_MIN_H), current + delta)

    if (item.type === 'room') {
      if (dimension === 'width') {
        if (!wouldOverlapRoom(layoutData, item.item.id, item.item.x, item.item.y, newSize, item.item.h)) {
          setLayoutData({
            ...layoutData,
            rooms: layoutData.rooms.map((r) => (r.id === item.item.id ? { ...r, w: newSize } : r)),
          })
          setResizeWidth(newSize)
        }
      } else {
        if (!wouldOverlapRoom(layoutData, item.item.id, item.item.x, item.item.y, item.item.w, newSize)) {
          setLayoutData({
            ...layoutData,
            rooms: layoutData.rooms.map((r) => (r.id === item.item.id ? { ...r, h: newSize } : r)),
          })
          setResizeHeight(newSize)
        }
      }
    } else if (item.type === 'desk') {
      if (dimension === 'width') {
        if (!wouldOverlapDesk(layoutData, item.item.id, item.item.x, item.item.y, newSize, item.item.h)) {
          setLayoutData({
            ...layoutData,
            desks: layoutData.desks.map((d) => (d.id === item.item.id ? { ...d, w: newSize } : d)),
          })
          setResizeWidth(newSize)
        }
      } else {
        if (!wouldOverlapDesk(layoutData, item.item.id, item.item.x, item.item.y, item.item.w, newSize)) {
          setLayoutData({
            ...layoutData,
            desks: layoutData.desks.map((d) => (d.id === item.item.id ? { ...d, h: newSize } : d)),
          })
          setResizeHeight(newSize)
        }
      }
    } else if (item.type === 'zone') {
      if (dimension === 'width') {
        if (!wouldOverlapZone(layoutData, item.item.id, item.item.x, item.item.y, newSize, item.item.h)) {
          setLayoutData({
            ...layoutData,
            zones: layoutData.zones.map((z) => (z.id === item.item.id ? { ...z, w: newSize } : z)),
          })
          setResizeWidth(newSize)
        }
      } else {
        if (!wouldOverlapZone(layoutData, item.item.id, item.item.x, item.item.y, item.item.w, newSize)) {
          setLayoutData({
            ...layoutData,
            zones: layoutData.zones.map((z) => (z.id === item.item.id ? { ...z, h: newSize } : z)),
          })
          setResizeHeight(newSize)
        }
      }
    }
    setUnsavedChanges(true)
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
          <button className="btn btn-primary" onClick={handleSave} disabled={!unsavedChanges}>
            {t("حفظ")}
          </button>
        </div>
      </div>

      {error && <div className="error-message">{error}</div>}

      {viewMode === '2d' && (
        <div className="office-toolbar">
          <div className="toolbar-group">
            <button className="btn btn-secondary" onClick={handleAddRoom} disabled={editMode !== 'none'}>
              {t("إضافة غرفة")}
            </button>
            <button className="btn btn-secondary" onClick={handleAddDesk} disabled={editMode !== 'none'}>
              {t("إضافة مكتب")}
            </button>
            <button className="btn btn-secondary" onClick={handleAddZone} disabled={editMode !== 'none'}>
              {t("إضافة منطقة")}
            </button>
            <button className="btn btn-danger" onClick={handleDeleteSelected} disabled={!selectedItem}>
              {t("حذف المحدد")}
            </button>
          </div>
          <div className="toolbar-group">
            <button className="btn btn-secondary" onClick={zoomOut} aria-label={t("تصغير")}>−</button>
            <span className="zoom-display">{Math.round(zoom * 100)}%</span>
            <button className="btn btn-secondary" onClick={zoomIn} aria-label={t("تكبير")}>+</button>
            <button className="btn btn-secondary" onClick={zoomReset}>{t("إعادة تعيين")}</button>
          </div>
          <div className="toolbar-group">
            {selected && (
              <>
                <button className="btn btn-secondary" onClick={handleRenameStart}>
                  {t("إعادة تسمية")}
                </button>
                {renameInput && (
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
      )}

      <div className="office-main">
        {viewMode === '2d' && (
          <div
            ref={canvasContainerRef}
            className="office-canvas-container"
            data-testid="office-canvas"
            onMouseDown={handlePanStart}
            onMouseMove={handlePanMove}
            onMouseUp={handlePanEnd}
            onMouseLeave={handlePanEnd}
            onTouchStart={handlePanStart}
            onTouchMove={handlePanMove}
            onTouchEnd={handlePanEnd}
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
                  <text
                    x={zone.x * GRID_SIZE + 10}
                    y={zone.y * GRID_SIZE + 22}
                    fontSize={13}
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

            {/* Desks */}
            {layoutData?.desks.map((desk) => {
              const isSelected = selectedItem?.type === 'desk' && selectedItem.id === desk.id
              const isDragging = draggedItem?.id === desk.id
              const presence = desk.employee_id ? presenceMap.get(desk.employee_id) : null
              const { display: labelDisplay, tooltip: labelTooltip } = truncateWithTooltip(desk.label, 12)
              const employeeName = desk.employee_id
                ? allEmployees.find((e) => e.id === desk.employee_id)?.name || ''
                : ''
              const { display: nameDisplay, tooltip: nameTooltip } = truncateWithTooltip(employeeName, 14)

              return (
                <g key={desk.id}>
                  <rect
                    x={desk.x * GRID_SIZE}
                    y={desk.y * GRID_SIZE}
                    width={desk.w * GRID_SIZE}
                    height={desk.h * GRID_SIZE}
                    fill={deskHasEmployee(desk) ? '#fef3c7' : 'var(--color-bg-secondary)'}
                    stroke={isSelected || isDragging ? 'var(--color-accent)' : deskHasEmployee(desk) ? '#d97706' : 'var(--color-border)'}
                    strokeWidth={isSelected || isDragging ? 2 : 1.5}
                    rx={8}
                    style={{ cursor: isDragging ? 'grabbing' : 'grab' }}
                    onMouseDown={(e) => handleDeskMouseDown(e, desk)}
                  />
                  <text
                    x={desk.x * GRID_SIZE + desk.w * GRID_SIZE / 2}
                    y={desk.y * GRID_SIZE + 15}
                    textAnchor="middle"
                    fontSize={11}
                    fill="var(--color-text-primary)"
                    fontWeight={500}
                  >
                    {labelDisplay}
                  </text>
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
                        y={desk.y * GRID_SIZE + desk.h * GRID_SIZE + 20}
                        textAnchor="middle"
                        fontSize={10}
                        fill="var(--color-text-secondary)"
                      >
                        {nameDisplay}
                      </text>
                      {/* Status text below name */}
                      <text
                        x={desk.x * GRID_SIZE + desk.w * GRID_SIZE / 2}
                        y={desk.y * GRID_SIZE + desk.h * GRID_SIZE + 34}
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
                <rect x={room.x * GRID_SIZE + 6} y={room.y * GRID_SIZE + 6}
                  width={Math.max(90, room.name.length * 11 + 20)} height={26} rx={13}
                  fill="var(--color-bg-primary)" fillOpacity={0.92} stroke="var(--color-border)" />
                <text x={room.x * GRID_SIZE + 16} y={room.y * GRID_SIZE + 24}
                  fontSize={13} fill="var(--color-text-primary)" fontWeight={700}>
                  {room.name}
                </text>
              </g>
            ))}

            {/* Drag preview */}
            {draggedItem && layoutData && (
              <rect
                x={(layoutData.desks.find(d => d.id === draggedItem.id)?.x ?? 0) * GRID_SIZE}
                y={(layoutData.desks.find(d => d.id === draggedItem.id)?.y ?? 0) * GRID_SIZE}
                width={(layoutData.desks.find(d => d.id === draggedItem.id)?.w ?? 0) * GRID_SIZE || 80}
                height={(layoutData.desks.find(d => d.id === draggedItem.id)?.h ?? 0) * GRID_SIZE || 60}
                fill="var(--color-accent)"
                fillOpacity={0.2}
                stroke="var(--color-accent)"
                strokeWidth={2}
                strokeDasharray="4,4"
                pointerEvents="none"
              />
            )}
          </svg>
        </div>
      )}

      {viewMode === '3d' && layoutData && (
        <div className="office-3d-wrapper" data-testid="office-3d-container">
          {viewMode === '3d' && (
            <div style={{ marginBottom: '8px', padding: '8px 12px', backgroundColor: 'var(--color-bg-secondary)', borderRadius: 'var(--border-radius)', border: '1px solid var(--color-border)', color: 'var(--color-text-secondary)', fontSize: '0.875rem' }}>
              {t("التحرير في العرض ثنائي الأبعاد")}
            </div>
          )}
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
                  <button className="btn btn-secondary" onClick={() => handleResizeChange('width', -GRID_SIZE)}>−</button>
                  <input type="number" value={resizeWidth} onChange={(e) => setResizeWidth(parseInt(e.target.value) || 0)} />
                  <button className="btn btn-secondary" onClick={() => handleResizeChange('width', GRID_SIZE)}>+</button>
                </div>
              </div>
              <div className="property-row">
                <label>{t("الارتفاع:")}</label>
                <div className="stepper">
                  <button className="btn btn-secondary" onClick={() => handleResizeChange('height', -GRID_SIZE)}>−</button>
                  <input type="number" value={resizeHeight} onChange={(e) => setResizeHeight(parseInt(e.target.value) || 0)} />
                  <button className="btn btn-secondary" onClick={() => handleResizeChange('height', GRID_SIZE)}>+</button>
                </div>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}

// Helper for clamping
function clampToGrid(value: number): number {
  return Math.round(value / GRID_SIZE) * GRID_SIZE
}