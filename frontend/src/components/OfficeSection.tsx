import { getAccessToken } from '../api/auth'
import { useCallback, useEffect, useMemo, useRef, useState, Suspense, lazy } from 'react'
import { friendlyError } from '../shared/errors'
import {
  getOfficeLayout,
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
  type DecorItem,
  type DecorKind,
  officeSizeOf,
  OFFICE_MIN_WIDTH, OFFICE_MAX_WIDTH, OFFICE_MIN_DEPTH, OFFICE_MAX_DEPTH,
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
  getDecorAt,
  growOfficeToFit,
  snapSegmentPlacement,
  mergeCollinearWalls,
  snapWallEnd,
  wallRenderRect,
  doorRenderRect,
  DECOR_CATALOG,
  decorCatalogEntry,
  OFFICE_SIZE_PRESETS,
  findSelectedItem,
  layoutToCanvasSize,
  deskHasEmployee,
  zoneKind,
  ZONE_KIND_COLORS,
  hashEmployeeId,
  walkCycle,
  pointAlongPath,
  MAX_WALKERS,
  syncMainRoom,
  isMainRoom,
  seatedCell,
  strollTargetCell,
  strollAisleY,
  strollWanderCell,
  ISO_WALL_H,
  isoOriginFor,
  isoProject,
  isoUnproject,
  isoCanvasSize,
  isoRectPoints,
  type IsoOrigin,
} from './officeHelpers'
import { DeskCharacter } from './DeskCharacter'
import './officePeople.css'
import { notify } from './Toasts'
import { detectRooms } from '../features/office/rooms'
const DEFAULT_THEME = { floor_color: '#f4eee1', wall_color: '#f0e8d8', desk_color: '#ffffff' }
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
const MIN_ZOOM = 0.05
const MAX_ZOOM = 8

type Tool = 'select' | 'addRoom' | 'addDesk' | 'addZone' | 'addWall' | 'addWallH' | 'addDoor' | 'addDecor'
type SelectedItem = { type: 'room' | 'desk' | 'zone' | 'wall' | 'door' | 'decor'; id: string } | null
type DraggedItem = {
  type: 'desk' | 'wall' | 'door' | 'decor'; id: string
  startX: number; startY: number; origX: number; origY: number
  snapshot: OfficeLayoutData; moved: boolean
} | null
/** Footprint (grid cells) of the ghost preview / placed item per add tool. */
const TOOL_SIZES: Record<Exclude<Tool, 'select'>, { w: number; h: number }> = {
  addRoom: { w: 8, h: 6 }, addDesk: { w: 3, h: 2 }, addZone: { w: 8, h: 6 },
  addWall: { w: 1, h: 6 }, addWallH: { w: 6, h: 1 }, addDoor: { w: 1, h: 2 },
  addDecor: { w: 2, h: 2 },
}
const HISTORY_LIMIT = 50
type AssignState = { employeeId: string; employeeName: string } | null

interface EmployeePresence extends PresenceItem {
  deskId?: string
  deskPosition?: { x: number; y: number; w: number; h: number }
}

// ---- Bright-office 2D decor (procedural SVG, no assets) ----

function Plant2D({ x, y, s = 1 }: { x: number; y: number; s?: number }) {
  return (
    <g transform={`translate(${x} ${y}) scale(${s})`} pointerEvents="none" aria-hidden="true">
      <ellipse cx={0} cy={2} rx={11} ry={3} fill="#7c5a36" opacity={0.2} />
      <path d="M -8 -10 L 8 -10 L 6 2 L -6 2 Z" fill="#c2703d" />
      <rect x={-9} y={-13} width={18} height={5} rx={2} fill="#a85a2e" />
      {[-26, -14, 0, 14, 26].map((a, i) => (
        <path key={a} d={`M 0 -12 Q ${a * 0.7} ${-26 - (i % 2) * 6} ${a} ${-34 - (i % 3) * 5}`}
          fill="none" stroke={i % 2 ? '#16a34a' : '#22c55e'} strokeWidth={5} strokeLinecap="round" />
      ))}
      <circle cx={-9} cy={-30} r={7} fill="#22c55e" opacity={0.85} />
      <circle cx={9} cy={-32} r={8} fill="#16a34a" opacity={0.85} />
      <circle cx={0} cy={-38} r={8} fill="#4ade80" opacity={0.9} />
    </g>
  )
}

/** Isometric box: top diamond + two front faces (desk / wall / door). */
function IsoBox({ x, y, w, h, height, origin, top, left, right, stroke, strokeWidth = 1.2, dash, lift = 0 }: {
  x: number; y: number; w: number; h: number; height: number; origin: IsoOrigin
  top: string; left: string; right: string; stroke?: string; strokeWidth?: number; dash?: string
  /** Raise the whole box off the floor (desk top slab, chair seat). */
  lift?: number
}) {
  const P = (cx: number, cy: number) => isoProject(cx, cy, origin)
  const a = P(x, y + h), b = P(x + w, y + h), c = P(x + w, y)
  return (
    <g pointerEvents="none">
      <polygon points={`${a.x},${a.y - lift} ${b.x},${b.y - lift} ${b.x},${b.y - lift - height} ${a.x},${a.y - lift - height}`}
        fill={left} stroke={stroke} strokeWidth={strokeWidth} strokeDasharray={dash} strokeLinejoin="round" />
      <polygon points={`${b.x},${b.y - lift} ${c.x},${c.y - lift} ${c.x},${c.y - lift - height} ${b.x},${b.y - lift - height}`}
        fill={right} stroke={stroke} strokeWidth={strokeWidth} strokeDasharray={dash} strokeLinejoin="round" />
      <polygon points={isoRectPoints(x, y, w, h, origin, lift + height)}
        fill={top} stroke={stroke} strokeWidth={strokeWidth} strokeDasharray={dash} strokeLinejoin="round" />
    </g>
  )
}

/** Top-down look of one user-placed decor piece. Calm flat shapes with
 *  generous padding inside its footprint so pieces never look stuck. */
function Decor2D({ item }: { item: DecorItem }) {
  const x = item.x * GRID_SIZE, y = item.y * GRID_SIZE
  const w = item.w * GRID_SIZE, h = item.h * GRID_SIZE
  const cx = x + w / 2, cy = y + h / 2
  const color = item.color || decorCatalogEntry(item.kind).color
  switch (item.kind) {
    case 'plant':
      return <Plant2D x={cx} y={y + h - 4} s={Math.min(w, h) / 44} />
    case 'sofa':
      return (
        <g pointerEvents="none" aria-hidden="true">
          <rect x={x + 4} y={y + 6} width={w - 8} height={h - 12} rx={10} fill={color} />
          <rect x={x + 4} y={y + 6} width={w - 8} height={Math.max(8, h * 0.34)} rx={8} fill="#475569" />
          {[0.28, 0.5, 0.72].map((f) => (
            <rect key={f} x={x + w * f - w * 0.09} y={y + h * 0.42} width={w * 0.18} height={h * 0.4} rx={5} fill="#e2e8f0" opacity={0.9} />
          ))}
        </g>
      )
    case 'table':
      return (
        <g pointerEvents="none" aria-hidden="true">
          <ellipse cx={cx} cy={cy} rx={w / 2 - 6} ry={h / 2 - 6} fill="var(--office-surface)" stroke={color} strokeWidth={3} />
          <ellipse cx={cx} cy={cy} rx={w / 4} ry={h / 4} fill="var(--office-floor)" />
        </g>
      )
    case 'rug':
      return (
        <g pointerEvents="none" aria-hidden="true">
          <rect x={x + 3} y={y + 3} width={w - 6} height={h - 6} rx={14} fill={color} fillOpacity={0.4} />
          <rect x={x + 10} y={y + 10} width={w - 20} height={h - 20} rx={10} fill="none" stroke="var(--office-zone-inner)" strokeOpacity={0.7} strokeWidth={2} />
        </g>
      )
    case 'lamp':
      return (
        <g pointerEvents="none" aria-hidden="true">
          <circle cx={cx} cy={cy} r={Math.min(w, h) * 0.42} fill="#fde68a" opacity={0.45} />
          <circle cx={cx} cy={cy} r={9} fill={color} />
          <circle cx={cx} cy={cy} r={4} fill="#fffbeb" />
        </g>
      )
    case 'shelf':
      return (
        <g pointerEvents="none" aria-hidden="true">
          <rect x={x + 3} y={y + 3} width={w - 6} height={h - 6} rx={3} fill={color} />
          {Array.from({ length: Math.max(2, Math.floor(w / 16)) }).map((_, i) => (
            <rect key={i} x={x + 8 + i * 16} y={y + 5} width={9} height={h - 10} rx={1.5}
              fill={['#2563eb', '#dc2626', '#16a34a', '#eab308', '#9333ea'][i % 5]} opacity={0.85} />
          ))}
        </g>
      )
    case 'board':
      return (
        <g pointerEvents="none" aria-hidden="true">
          <rect x={x + 3} y={y + 3} width={w - 6} height={h - 6} rx={3} fill="var(--office-surface)" stroke="#94a3b8" strokeWidth={2} />
          <rect x={x + 10} y={y + h / 2 - 2} width={w * 0.45} height={4} rx={2} fill="#38bdf8" />
          <rect x={x + 10 + w * 0.5} y={y + h / 2 - 2} width={w * 0.28} height={4} rx={2} fill="#f97316" />
        </g>
      )
    case 'chair':
      return (
        <g pointerEvents="none" aria-hidden="true">
          <rect x={cx - 13} y={cy - 13} width={26} height={26} rx={8} fill={color} />
          <rect x={cx - 13} y={cy - 17} width={26} height={8} rx={4} fill="#334155" />
        </g>
      )
  }
}


/** Office chair at a desk (2D isometric): seat, back, arms, lift, base.
 *  Sits on the open side of the desk so an employee has a seat whether
 *  or not anyone is assigned yet; the seated character draws over it. */
function DeskChair2D({ desk, origin }: { desk: DeskItem; origin: IsoOrigin }) {
  const cx = desk.x + desk.w / 2
  const seatY = desk.y + desk.h + 0.32
  const seatW = Math.min(1.25, Math.max(0.8, desk.w * 0.42))
  const backC = isoProject(cx, seatY + 0.62, origin)
  const baseC = isoProject(cx, seatY + 0.3, origin)
  return (
    <g pointerEvents="none" aria-hidden="true" data-testid={`desk-chair-${desk.id}`}>
      <ellipse cx={baseC.x} cy={baseC.y + 3} rx={17} ry={5.5} fill="#7c5a36" opacity={0.16} />
      {/* five-star base + gas lift */}
      <ellipse cx={baseC.x} cy={baseC.y} rx={14} ry={4.4} fill="#334155" />
      <rect x={baseC.x - 2.2} y={baseC.y - 13} width={4.4} height={13} rx={2} fill="#64748b" />
      {/* seat cushion */}
      <IsoBox x={cx - seatW / 2} y={seatY} w={seatW} h={0.62} height={4.5} lift={11}
        origin={origin} top="#475569" left="#334155" right="#1f2937"
        stroke="#1f2937" strokeWidth={0.9} />
      {/* backrest behind the sitter */}
      <g>
        <polygon points={`${backC.x - 13},${backC.y - 17} ${backC.x + 13},${backC.y - 17} ${backC.x + 11},${backC.y - 45} ${backC.x - 11},${backC.y - 45}`}
          fill="#3f4f66" stroke="#2b3648" strokeWidth={1} strokeLinejoin="round" />
        <polygon points={`${backC.x - 9.5},${backC.y - 20} ${backC.x + 9.5},${backC.y - 20} ${backC.x + 8},${backC.y - 41} ${backC.x - 8},${backC.y - 41}`}
          fill="#5b6f8a" />
        <rect x={backC.x - 7} y={backC.y - 51} width={14} height={6.5} rx={3.25} fill="#2b3648" />
      </g>
      {/* armrests */}
      {[-1, 1].map((side) => {
        const arm = isoProject(cx + side * (seatW / 2 + 0.08), seatY + 0.3, origin)
        return (
          <g key={side}>
            <rect x={arm.x - 2} y={arm.y - 22} width={4} height={10} rx={2} fill="#2b3648" />
            <rect x={arm.x - 8} y={arm.y - 26} width={16} height={4.5} rx={2.25} fill="#2b3648" />
          </g>
        )
      })}
    </g>
  )
}

/** 3D-style isometric preview thumbnail for one build-palette item.
 *  Procedural SVG in the same 2:1 projection as the office floor. */
function BuildThumb({ kind }: { kind: string }) {
  const P = (a: number, b: number, z = 0) =>
    `${42 + (a - b) * 11},${30 + (a + b) * 5.5 - z}`
  const box = (a: number, b: number, w: number, d: number, h: number,
    top: string, left: string, right: string, lift = 0) => (
    <g stroke="rgba(90,60,20,.35)" strokeWidth={0.7} strokeLinejoin="round">
      <polygon points={`${P(a, b + d, lift)} ${P(a + w, b + d, lift)} ${P(a + w, b + d, lift + h)} ${P(a, b + d, lift + h)}`} fill={left} />
      <polygon points={`${P(a + w, b + d, lift)} ${P(a + w, b, lift)} ${P(a + w, b, lift + h)} ${P(a + w, b + d, lift + h)}`} fill={right} />
      <polygon points={`${P(a, b, lift + h)} ${P(a + w, b, lift + h)} ${P(a + w, b + d, lift + h)} ${P(a, b + d, lift + h)}`} fill={top} />
    </g>
  )
  const floor = (
    <polygon points={`${P(-1.7, -1.7)} ${P(1.7, -1.7)} ${P(1.7, 1.7)} ${P(-1.7, 1.7)}`}
      fill="#f3e7cf" stroke="#d9c49a" strokeWidth={0.8} />
  )
  let body: React.ReactNode = null
  switch (kind) {
    case 'addRoom':
      body = (<>{floor}
        <polygon points={`${P(-1.7, -1.7)} ${P(-1.7, 1.7)} ${P(-1.7, 1.7, 20)} ${P(-1.7, -1.7, 20)}`} fill="#e8dcc2" stroke="#c9b384" strokeWidth={0.8} />
        <polygon points={`${P(-1.7, -1.7)} ${P(1.7, -1.7)} ${P(1.7, -1.7, 20)} ${P(-1.7, -1.7, 20)}`} fill="#f7efdb" stroke="#c9b384" strokeWidth={0.8} />
        {box(-0.7, -0.5, 1.5, 0.9, 6, '#ffffff', '#d8c9a8', '#c3ae85')}
      </>)
      break
    case 'addDesk':
      body = (<>{floor}
        {box(-1.15, -0.85, 0.18, 1.1, 11, '#b8a888', '#a08c66', '#8a7550')}
        {box(0.95, -0.85, 0.18, 1.1, 11, '#b8a888', '#a08c66', '#8a7550')}
        {box(-1.3, -1, 2.6, 1.4, 3.5, '#ffffff', '#e2d5b8', '#cbb489', 11)}
        <polygon points="30,6 54,6 54,20 30,20" fill="#1f2937" />
        <polygon points="33,9 51,9 51,17 33,17" fill="#7dd3fc" />
        {box(-0.45, 0.75, 0.95, 0.55, 3, '#475569', '#334155', '#1f2937', 7)}
        <polygon points="36,24 48,24 47,10 37,10" fill="#334155" opacity={0.92} />
      </>)
      break
    case 'addZone':
      body = (<>{floor}
        <polygon points={`${P(-1.35, -1.35, 1)} ${P(1.35, -1.35, 1)} ${P(1.35, 1.35, 1)} ${P(-1.35, 1.35, 1)}`}
          fill="#93c5fd" fillOpacity={0.45} stroke="#2563eb" strokeWidth={1.2} strokeDasharray="4,3" />
        {box(-0.35, -0.3, 0.8, 0.6, 5, '#ffffff', '#d8c9a8', '#c3ae85')}
      </>)
      break
    case 'addWall':
      body = (<>{floor}{box(-0.22, -1.45, 0.44, 2.9, 24, '#f7efdb', '#e0d0ac', '#c9b384')}</>)
      break
    case 'addWallH':
      body = (<>{floor}{box(-1.45, -0.22, 2.9, 0.44, 24, '#f7efdb', '#e0d0ac', '#c9b384')}</>)
      break
    case 'addDoor':
      body = (<>{floor}
        {box(-1.15, -0.2, 0.4, 0.4, 24, '#fde68a', '#fcd34d', '#f59e0b')}
        {box(0.75, -0.2, 0.4, 0.4, 24, '#fde68a', '#fcd34d', '#f59e0b')}
        {box(-1.15, -0.2, 2.3, 0.4, 4, '#fef3c7', '#fcd34d', '#f59e0b', 24)}
      </>)
      break
    case 'plant':
      body = (<>{floor}
        <polygon points="33,44 51,44 48,54 36,54" fill="#c2703d" />
        <rect x={32} y={40} width={20} height={6} rx={2.5} fill="#a85a2e" />
        <circle cx={33} cy={28} r={9} fill="#22c55e" />
        <circle cx={51} cy={26} r={10} fill="#16a34a" />
        <circle cx={42} cy={17} r={10} fill="#4ade80" />
      </>)
      break
    case 'sofa':
      body = (<>{floor}
        {box(-1.5, -0.55, 3, 1.25, 7, '#64748b', '#475569', '#334155', 3)}
        {box(-1.5, 0.45, 3, 0.4, 15, '#475569', '#334155', '#1f2937', 3)}
        {box(-1.35, -0.4, 1.25, 0.8, 3, '#e2e8f0', '#cbd5e1', '#94a3b8', 10)}
        {box(0.1, -0.4, 1.25, 0.8, 3, '#e2e8f0', '#cbd5e1', '#94a3b8', 10)}
      </>)
      break
    case 'table':
      body = (<>{floor}
        <ellipse cx={42} cy={50} rx={13} ry={4} fill="#cbd5e1" />
        <rect x={40} y={30} width={4} height={20} fill="#94a3b8" />
        <ellipse cx={42} cy={28} rx={27} ry={13} fill="#ffffff" stroke="#d6c3a3" strokeWidth={2.5} />
        <ellipse cx={42} cy={28} rx={13} ry={6} fill="#f3e7cf" />
      </>)
      break
    case 'rug':
      body = (<>{floor}
        <polygon points={`${P(-1.5, -1.1, 1)} ${P(1.5, -1.1, 1)} ${P(1.5, 1.1, 1)} ${P(-1.5, 1.1, 1)}`}
          fill="#93c5fd" fillOpacity={0.65} stroke="#2563eb" strokeWidth={1} />
        <polygon points={`${P(-1.15, -0.8, 1.5)} ${P(1.15, -0.8, 1.5)} ${P(1.15, 0.8, 1.5)} ${P(-1.15, 0.8, 1.5)}`}
          fill="none" stroke="#ffffff" strokeWidth={1.4} />
      </>)
      break
    case 'lamp':
      body = (<>{floor}
        <circle cx={42} cy={15} r={15} fill="#fde68a" opacity={0.5} />
        <ellipse cx={42} cy={52} rx={10} ry={3.4} fill="#475569" />
        <rect x={40.6} y={20} width={2.8} height={32} fill="#475569" />
        <polygon points="34,8 50,8 54,22 30,22" fill="#f59e0b" stroke="#b45309" strokeWidth={0.8} />
      </>)
      break
    case 'shelf':
      body = (<>{floor}
        {box(-1.25, -0.35, 2.5, 0.7, 30, '#c99a68', '#b07d4f', '#8a5f38')}
        {[0, 1, 2, 3, 4].map((i) => (
          <rect key={i} x={26 + i * 7} y={16 + (i % 2) * 12} width={5} height={10} rx={1}
            fill={['#2563eb', '#dc2626', '#16a34a', '#eab308', '#9333ea'][i]} />
        ))}
      </>)
      break
    case 'board':
      body = (<>{floor}
        <polygon points="18,8 66,8 66,36 18,36" fill="#ffffff" stroke="#94a3b8" strokeWidth={2} />
        <rect x={24} y={16} width={22} height={4} rx={2} fill="#38bdf8" />
        <rect x={24} y={25} width={15} height={4} rx={2} fill="#f97316" />
        <path d="M26 36 L22 52 M58 36 L62 52" stroke="#64748b" strokeWidth={3} strokeLinecap="round" />
      </>)
      break
    case 'chair':
      body = (<>{floor}
        <ellipse cx={42} cy={52} rx={14} ry={4.4} fill="#334155" />
        <rect x={40} y={38} width={4} height={13} fill="#64748b" />
        {box(-0.65, -0.3, 1.3, 0.85, 4, '#475569', '#334155', '#1f2937', 13)}
        <polygon points="29,34 55,34 53,9 31,9" fill="#334155" stroke="#1f2937" strokeWidth={1} />
        <polygon points="33,30 51,30 50,13 34,13" fill="#475569" />
      </>)
      break
    default:
      body = floor
  }
  return (
    <svg className="nx-build-thumb" viewBox="0 0 84 58" aria-hidden="true" focusable="false">
      {body}
    </svg>
  )
}

export function OfficeSection({ companyId, initialViewMode = '2d', onViewModeChange }: {
  companyId: string
  initialViewMode?: '2d' | '3d'
  onViewModeChange?: (mode: '2d' | '3d') => void
}) {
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
  const [buildOpen, setBuildOpen] = useState(false)
  const [decorKind, setDecorKind] = useState<DecorKind>('plant')
  const [customWidth, setCustomWidth] = useState('')
  const [customDepth, setCustomDepth] = useState('')
  const [ghost, setGhost] = useState<{ x: number; y: number } | null>(null)
  const [history, setHistory] = useState<OfficeLayoutData[]>([])
  const [saveState, setSaveState] = useState<'idle' | 'saving' | 'saved'>('idle')
  const [selectedItem, setSelectedItem] = useState<SelectedItem>(null)
  const [draggedItem, setDraggedItem] = useState<DraggedItem>(null)
  const [wallEndDrag, setWallEndDrag] = useState<{
    id: string; end: 'start' | 'end'; snapshot: OfficeLayoutData; moved: boolean
  } | null>(null)
  const [assignState, setAssignState] = useState<AssignState>(null)
  const [pan, setPan] = useState({ x: 0, y: 0 })
  const [zoom, setZoom] = useState(1)
  const [unsavedChanges, setUnsavedChanges] = useState(false)
  const [showDetailPanel, setShowDetailPanel] = useState<{ employee: EmployeePresence; deskId: string } | null>(null)
  const [renameInput, setRenameInput] = useState<string | null>(null)
  const [resizeWidth, setResizeWidth] = useState('')
  const [resizeHeight, setResizeHeight] = useState('')
  const [versionConflict, setVersionConflict] = useState(false)
  const [layoutUpdateNotice, setLayoutUpdateNotice] = useState(false)
  const [viewMode, setViewModeState] = useState<'2d' | '3d'>(initialViewMode)
  const [camPreset, setCamPreset] = useState<'iso' | 'top'>('iso')
  const [camNonce, setCamNonce] = useState(0)
  const setViewMode = useCallback((mode: '2d' | '3d') => {
    setViewModeState(mode)
    onViewModeChange?.(mode)
  }, [onViewModeChange])
  // Sidebar Office 2D / Office 3D entries switch the mounted section.
  const initialModeRef = useRef(initialViewMode)
  useEffect(() => {
    if (initialModeRef.current !== initialViewMode) {
      initialModeRef.current = initialViewMode
      setViewModeState(initialViewMode)
    }
  }, [initialViewMode])
  const [taskBoard, setTaskBoard] = useState<TaskBoardResponse | null>(null)
  const [memoryBoard, setMemoryBoard] = useState<BoardCardPublic[]>([])
  const [boardsLoading, setBoardsLoading] = useState(false)
  const [showTaskBoard, setShowTaskBoard] = useState(true)
  const [showMemoryBoard, setShowMemoryBoard] = useState(true)
  // Calm walking clock for idle employees (2D). Throttled tick, paused
  // when the tab is hidden or reduced motion is preferred.
  const [walkNow, setWalkNow] = useState(() => performance.now() / 1000)
  const reducedMotion = typeof window !== 'undefined' &&
    window.matchMedia('(prefers-reduced-motion: reduce)').matches

  const svgRef = useRef<SVGSVGElement>(null)
  const canvasContainerRef = useRef<HTMLDivElement>(null)
  const fittedRef = useRef(false)
  const viewAdjustedRef = useRef(false)
  const prevCanvasCellsRef = useRef<{ w: number; d: number } | null>(null)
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

  const hasIdleSeated = !!layoutData && layoutData.desks.some(
    (d) => d.employee_id && ['idle', 'paused'].includes(presenceMap.get(d.employee_id)?.status ?? 'idle'))
  useEffect(() => {
    if (viewMode !== '2d' || reducedMotion || !hasIdleSeated) return
    const id = window.setInterval(() => {
      if (!document.hidden) setWalkNow(performance.now() / 1000)
    }, 80)
    return () => window.clearInterval(id)
  }, [viewMode, reducedMotion, hasIdleSeated])

  // Presence with name/title fallback from the employee list, so 3D
  // labels show the same names as 2D even before an SSE snapshot lands.
  const effectivePresenceMap = useMemo(() => {
    const merged = new Map(presenceMap)
    for (const desk of layoutData?.desks ?? []) {
      if (!desk.employee_id) continue
      const existing = merged.get(desk.employee_id)
      const emp = allEmployees.find((e) => e.id === desk.employee_id)
      if (!existing && emp) {
        merged.set(desk.employee_id, {
          employee_id: emp.id, name: emp.name, title: emp.role,
          status: 'idle', status_text: '', current_task: null, model_name: null,
        })
      } else if (existing && !existing.name && emp) {
        merged.set(desk.employee_id, { ...existing, name: emp.name, title: existing.title || emp.role })
      }
    }
    return merged
  }, [presenceMap, layoutData, allEmployees])


  // SSE connection. layoutVersion/unsavedChanges are read through a ref:
  // depending on presenceMap/layoutVersion here closed and reopened the
  // EventSource on every snapshot, causing an endless reconnect loop.
  const sseStateRef = useRef({ layoutVersion, unsavedChanges })
  sseStateRef.current = { layoutVersion, unsavedChanges }
  useEffect(() => {
    const token = getAccessToken()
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
        const eventVersion = (event.data as { layout_version?: number }).layout_version
          ?? event.data.version
        if (eventVersion !== undefined && eventVersion <= currentVersion) return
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


  // Fit the whole layout into the canvas (never clipped). Re-fits when
  // the container changes size (tablet rotation, phone resize) until
  // the user pans/zooms by hand.
  const fitCanvas = useCallback(() => {
    const el = canvasContainerRef.current
    if (!el || !layoutData || el.clientWidth === 0 || el.clientHeight === 0) return false
    const cells = layoutToCanvasSize(layoutData)
    const origin = isoOriginFor(cells.height / GRID_SIZE)
    const size = isoCanvasSize(cells.width / GRID_SIZE, cells.height / GRID_SIZE, origin)
    const z = Math.min(1.9, (el.clientWidth - 32) / size.width, (el.clientHeight - 32) / size.height)
    const zoomFit = Math.max(MIN_ZOOM, Math.min(MAX_ZOOM, z))
    setZoom(zoomFit)
    setPan({
      x: Math.max(16, (el.clientWidth - size.width * zoomFit) / 2),
      y: Math.max(8, (el.clientHeight - size.height * zoomFit) / 2),
    })
    return true
  }, [layoutData])

  useEffect(() => {
    if (!layoutData || viewMode !== '2d') return
    if (!fittedRef.current && fitCanvas()) fittedRef.current = true
    const el = canvasContainerRef.current
    if (!el || typeof ResizeObserver === 'undefined') return
    let lastW = el.clientWidth
    let lastH = el.clientHeight
    const observer = new ResizeObserver(() => {
      if (Math.abs(el.clientWidth - lastW) < 24 && Math.abs(el.clientHeight - lastH) < 24) return
      lastW = el.clientWidth
      lastH = el.clientHeight
      if (!viewAdjustedRef.current) fitCanvas()
    })
    observer.observe(el)
    return () => observer.disconnect()
  }, [layoutData, viewMode, fitCanvas])

  // Office/canvas size changed (resize or grow-to-fit, in either view):
  // refit if the user has not taken over pan/zoom; otherwise shift pan
  // by the iso-origin delta so the scene stays put on screen.
  useEffect(() => {
    if (!layoutData || viewMode !== '2d') return
    const cells = layoutToCanvasSize(layoutData)
    const next = { w: cells.width / GRID_SIZE, d: cells.height / GRID_SIZE }
    const prev = prevCanvasCellsRef.current
    prevCanvasCellsRef.current = next
    if (!prev || (prev.w === next.w && prev.d === next.d)) return
    if (!viewAdjustedRef.current) {
      fitCanvas()
    } else {
      const dx = isoOriginFor(next.d).x - isoOriginFor(prev.d).x
      if (dx) setPan((p) => ({ x: p.x - dx * zoom, y: p.y }))
    }
    // zoom is read for the pan shift only; refitting on zoom would loop.
  }, [layoutData, viewMode, fitCanvas])

  // Pan handlers
  const handlePanStart = (e: React.MouseEvent | React.TouchEvent) => {
    if (tool !== 'select' || draggedItem || wallEndDrag || assignState) return
    const clientX = 'touches' in e ? e.touches[0].clientX : e.clientX
    const clientY = 'touches' in e ? e.touches[0].clientY : e.clientY
    viewAdjustedRef.current = true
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
    viewAdjustedRef.current = true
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

  const zoomIn = () => { viewAdjustedRef.current = true; setZoom((z) => Math.min(MAX_ZOOM, z + ZOOM_STEP)) }
  const zoomOut = () => { viewAdjustedRef.current = true; setZoom((z) => Math.max(MIN_ZOOM, z - ZOOM_STEP)) }
  const zoomReset = () => {
    viewAdjustedRef.current = false
    fittedRef.current = true
    if (!fitCanvas()) {
      setZoom(1)
      setPan({ x: 0, y: 0 })
    }
  }
  const addFurniture = () => {
    setBuildOpen(true)
    setDecorKind('plant')
    setTool('addDecor')
    setAssignState(null)
    // The build palette sits below the canvas fold, so opening it
    // alone looked like a dead button: bring it into view and move
    // focus to the armed decor item once it has rendered open.
    // Wait out the palette's 0.24s open transition: scrolling while
    // it is still collapsed lands short of the opened palette.
    setTimeout(() => {
      const palette = document.getElementById('office-build-palette')
      if (!palette) return
      if (typeof palette.scrollIntoView === 'function') {
        palette.scrollIntoView({ behavior: 'smooth', block: 'nearest' })
      }
      palette.querySelector<HTMLElement>('[data-decor-kind="plant"]')
        ?.focus({ preventScroll: true })
    }, 280)
  }
  // Layout coordinates are grid cells; the SVG is scaled by zoom and
  // translated by pan, and its bounding rect already includes both, so
  // client -> cells is (client - rect origin) / zoom / GRID_SIZE.
  const clientToCellFloat = (clientX: number, clientY: number) => {
    const rect = svgRef.current?.getBoundingClientRect()
    if (!rect) return null
    // Origin follows the CURRENT canvas depth (office size / content),
    // never a stale first-load depth: after a resize in either view the
    // floor is neither clipped nor offset in 2D.
    const origin = isoOriginFor(layoutData ? layoutToCanvasSize(layoutData).height / GRID_SIZE : 18)
    return isoUnproject(
      (clientX - rect.left) / zoom,
      (clientY - rect.top) / zoom,
      origin,
    )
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
      decor: layoutData.decor ?? [],
      office_size: officeSizeOf(layoutData),
    }
    // Every edit funnels through here and re-syncs the main room to the
    // office floor, so 2D and 3D always render the same state.
    setLayoutData(syncMainRoom(fn(normalized)))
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

  const toolSize = (activeTool: Exclude<Tool, 'select'>) =>
    activeTool === 'addDecor'
      ? { w: decorCatalogEntry(decorKind).w, h: decorCatalogEntry(decorKind).h }
      : TOOL_SIZES[activeTool]

  const placeAt = (activeTool: Exclude<Tool, 'select'>, rawCell: { x: number; y: number }) => {
    if (!layoutData) return
    const { w, h } = toolSize(activeTool)
    // Unrestricted placement: anywhere on the grid (origin is the only
    // bound); the office floor grows to fit instead of clamping the item
    // back inside. Walls/doors magnet-snap to a joining endpoint.
    let cell = { x: Math.max(0, rawCell.x), y: Math.max(0, rawCell.y) }
    if (activeTool === 'addWall' || activeTool === 'addWallH' || activeTool === 'addDoor') {
      const snapped = snapSegmentPlacement(
        { id: '__new__', ...cell, w, h },
        [...(layoutData.walls ?? []), ...(layoutData.doors ?? [])],
      )
      cell = { x: snapped.x, y: snapped.y }
    }
    const placed = { ...cell, w, h }
    if (activeTool === 'addRoom') {
      const item: RoomItem = { id: generateId('room'), name: t("غرفة جديدة"), ...cell, w, h, color: '#e0e0e0' }
      mutateLayout((l) => growOfficeToFit({ ...l, rooms: [...l.rooms, item] }, placed))
      setSelectedItem({ type: 'room', id: item.id })
    } else if (activeTool === 'addDesk') {
      const item: DeskItem = {
        id: generateId('desk'),
        label: t("مكتب {0}", { 0: layoutData.desks.length + 1 }),
        ...cell, w, h,
      }
      mutateLayout((l) => growOfficeToFit({ ...l, desks: [...l.desks, item] }, placed))
      setSelectedItem({ type: 'desk', id: item.id })
    } else if (activeTool === 'addZone') {
      const item: ZoneItem = { id: generateId('zone'), name: t("منطقة جديدة"), ...cell, w, h, color: '#d0e0ff' }
      mutateLayout((l) => growOfficeToFit({ ...l, zones: [...l.zones, item] }, placed))
      setSelectedItem({ type: 'zone', id: item.id })
    } else if (activeTool === 'addDecor') {
      const entry = decorCatalogEntry(decorKind)
      const item: DecorItem = { id: generateId('decor'), kind: decorKind, ...cell, w, h, color: entry.color }
      mutateLayout((l) => growOfficeToFit({ ...l, decor: [...(l.decor ?? []), item] }, placed))
      setSelectedItem({ type: 'decor', id: item.id })
    } else if (activeTool === 'addDoor') {
      const item = { id: generateId('door'), ...cell, w, h }
      mutateLayout((l) => growOfficeToFit({ ...l, doors: [...(l.doors ?? []), item] }, placed))
      setSelectedItem({ type: 'door', id: item.id })
    } else {
      const item = { id: generateId('wall'), ...cell, w, h }
      // Joining a collinear wall merges into one segment (no overlap
      // stacking, no hairline gap); the new wall's id survives.
      mutateLayout((l) => growOfficeToFit(
        { ...l, walls: mergeCollinearWalls([...(l.walls ?? []), item], item.id) }, placed))
      setSelectedItem({ type: 'wall', id: item.id })
    }
    // Tool stays active for placing several items; Esc / Cancel stops.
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

    // Same selection priority as 3D picking: desk, decor, wall/door,
    // zone, then room (the main room covers the whole floor, so it is
    // last or zones/rooms inside it could never be selected).
    const desk = layoutData && getDeskAt(layoutData, x, y)
    if (desk) {
      if (desk.employee_id) {
        const presence = effectivePresenceMap.get(desk.employee_id)
        if (presence) {
          setShowDetailPanel({ employee: { ...presence, deskId: desk.id, deskPosition: { x: desk.x, y: desk.y, w: desk.w, h: desk.h } }, deskId: desk.id })
        }
      }
      setSelectedItem({ type: 'desk', id: desk.id })
      return
    }

    const decor = layoutData && getDecorAt(layoutData, x, y)
    if (decor) {
      setSelectedItem({ type: 'decor', id: decor.id })
      return
    }

    const seg = layoutData && [...(layoutData.walls ?? []).map((w) => ({ ...w, segType: 'wall' as const })),
      ...(layoutData.doors ?? []).map((d) => ({ ...d, segType: 'door' as const }))]
      .find((w) => x >= w.x && x < w.x + w.w && y >= w.y && y < w.y + w.h)
    if (seg) {
      setSelectedItem({ type: seg.segType, id: seg.id })
      return
    }

    const zone = layoutData && getZoneAt(layoutData, x, y)
    if (zone) {
      setSelectedItem({ type: 'zone', id: zone.id })
      return
    }

    const room = layoutData && getRoomAt(layoutData, x, y)
    if (room) {
      setSelectedItem({ type: 'room', id: room.id })
      return
    }

    setSelectedItem(null)
  }

  // Drag desks / walls / doors / decor with 1-cell grid snap. The drag
  // state is in layout cells, shared by the 2D canvas and the 3D view:
  // a move made in either view is the same layout edit.
  const startDragAtCell = (
    type: 'desk' | 'wall' | 'door' | 'decor', id: string, f: { x: number; y: number },
  ) => {
    if (tool !== 'select' || assignState || !layoutData) return
    const key = type === 'desk' ? 'desks' : type === 'wall' ? 'walls' : type === 'decor' ? 'decor' : 'doors'
    const item = (layoutData[key] ?? []).find((i) => i.id === id)
    if (!item) return
    setDraggedItem({
      type, id, startX: f.x, startY: f.y,
      origX: item.x, origY: item.y, snapshot: layoutData, moved: false,
    })
    setSelectedItem({ type, id })
  }

  const startDrag = (
    e: { clientX: number; clientY: number; stopPropagation: () => void },
    type: 'desk' | 'wall' | 'door' | 'decor',
    item: { id: string; x: number; y: number },
  ) => {
    if (tool !== 'select' || assignState || !layoutData) return
    e.stopPropagation()
    const f = clientToCellFloat(e.clientX, e.clientY)
    if (!f) return
    // Walls/doors/decor have no canvas-click action of their own; desks
    // keep theirs (detail panel) unless the drag actually moved.
    if (type !== 'desk') suppressCanvasClickRef.current = true
    startDragAtCell(type, item.id, f)
  }

  const dragMoveToCell = (f: { x: number; y: number }) => {
    if (!draggedItem || !layoutData) return
    const key = draggedItem.type === 'desk' ? 'desks' : draggedItem.type === 'wall' ? 'walls' : draggedItem.type === 'decor' ? 'decor' : 'doors'
    const current = (layoutData[key] ?? []).find((i) => i.id === draggedItem.id)
    if (!current) return
    // Unrestricted: no floor clamp, no overlap block (origin only).
    // Walls/doors magnet-snap to a joining endpoint near the drop cell.
    let newX = Math.max(0, Math.round(draggedItem.origX + (f.x - draggedItem.startX)))
    let newY = Math.max(0, Math.round(draggedItem.origY + (f.y - draggedItem.startY)))
    if (draggedItem.type === 'wall' || draggedItem.type === 'door') {
      const snapped = snapSegmentPlacement(
        { id: draggedItem.id, x: newX, y: newY, w: current.w, h: current.h },
        [...(layoutData.walls ?? []), ...(layoutData.doors ?? [])],
      )
      newX = snapped.x; newY = snapped.y
    }
    if (current.x === newX && current.y === newY) return
    if (!draggedItem.moved) {
      pushHistory(draggedItem.snapshot)
      setDraggedItem({ ...draggedItem, moved: true })
    }
    setLayoutData(syncMainRoom(growOfficeToFit({
      ...layoutData,
      [key]: (layoutData[key] ?? []).map((i) =>
        i.id === draggedItem.id ? { ...i, x: newX, y: newY } : i),
    }, { x: newX, y: newY, w: current.w, h: current.h })))
    setUnsavedChanges(true)
    setSaveState('idle')
  }

  const dragMove = (clientX: number, clientY: number) => {
    const f = clientToCellFloat(clientX, clientY)
    if (f) dragMoveToCell(f)
  }

  // suppressClick only for the 2D canvas (the click after mouseup);
  // a 3D drag must not swallow the next 2D click after switching views.
  const endDrag = (suppressClick = true) => {
    if (draggedItem?.moved) {
      if (suppressClick) suppressCanvasClickRef.current = true
      // Dropping a wall onto/next to a collinear wall joins them.
      if (draggedItem.type === 'wall' && layoutData) {
        setLayoutData({
          ...layoutData,
          walls: mergeCollinearWalls(layoutData.walls ?? [], draggedItem.id),
        })
      }
    }
    if (wallEndDrag?.moved && layoutData) {
      suppressCanvasClickRef.current = true
      setLayoutData({
        ...layoutData,
        walls: mergeCollinearWalls(layoutData.walls ?? [], wallEndDrag.id),
      })
    }
    setDraggedItem(null)
    setWallEndDrag(null)
    handlePanEnd()
  }

  // Drag a selected wall's endpoint handle to lengthen/shorten it; the
  // end snaps to the exact joining cell of a nearby wall/door.
  const startWallEndDrag = (
    e: { clientX: number; clientY: number; stopPropagation: () => void },
    wall: { id: string }, end: 'start' | 'end',
  ) => {
    if (tool !== 'select' || !layoutData) return
    e.stopPropagation()
    suppressCanvasClickRef.current = true
    setWallEndDrag({ id: wall.id, end, snapshot: layoutData, moved: false })
    setSelectedItem({ type: 'wall', id: wall.id })
  }

  const wallEndMove = (clientX: number, clientY: number) => {
    if (!wallEndDrag || !layoutData) return
    const cell = clientToCell(clientX, clientY)
    const wall = (layoutData.walls ?? []).find((w) => w.id === wallEndDrag.id)
    if (!cell || !wall) return
    const horiz = wall.w >= wall.h
    const others = [...(layoutData.walls ?? []), ...(layoutData.doors ?? [])]
    const coord = snapWallEnd(wall, wallEndDrag.end, horiz ? cell.x : cell.y, others)
    let next = wall
    if (horiz && wallEndDrag.end === 'end') next = { ...wall, w: Math.max(1, coord - wall.x + 1) }
    else if (horiz) {
      const x = Math.min(Math.max(0, coord), wall.x + wall.w - 1)
      next = { ...wall, x, w: wall.x + wall.w - x }
    } else if (wallEndDrag.end === 'end') next = { ...wall, h: Math.max(1, coord - wall.y + 1) }
    else {
      const y = Math.min(Math.max(0, coord), wall.y + wall.h - 1)
      next = { ...wall, y, h: wall.y + wall.h - y }
    }
    if (next.x === wall.x && next.y === wall.y && next.w === wall.w && next.h === wall.h) return
    if (!wallEndDrag.moved) {
      pushHistory(wallEndDrag.snapshot)
      setWallEndDrag({ ...wallEndDrag, moved: true })
    }
    setLayoutData(growOfficeToFit({
      ...layoutData,
      walls: (layoutData.walls ?? []).map((w) => (w.id === wall.id ? next : w)),
    }, next))
    setUnsavedChanges(true)
    setSaveState('idle')
  }

  const handleCanvasMouseMove = (e: React.MouseEvent) => {
    if (tool !== 'select') {
      const cell = clientToCell(e.clientX, e.clientY)
      // Ghost shows the exact cell a wall/door will snap-join onto.
      if (cell && layoutData && (tool === 'addWall' || tool === 'addWallH' || tool === 'addDoor')) {
        const snapped = snapSegmentPlacement(
          { id: '__ghost__', ...cell, ...toolSize(tool) },
          [...(layoutData.walls ?? []), ...(layoutData.doors ?? [])],
        )
        setGhost({ x: snapped.x, y: snapped.y })
      } else setGhost(cell)
    }
    if (wallEndDrag) wallEndMove(e.clientX, e.clientY)
    else if (draggedItem) dragMove(e.clientX, e.clientY)
    else handlePanMove(e)
  }

  const handleCanvasTouchMove = (e: React.TouchEvent) => {
    if (wallEndDrag) {
      e.preventDefault()
      wallEndMove(e.touches[0].clientX, e.touches[0].clientY)
    } else if (draggedItem) {
      e.preventDefault()
      dragMove(e.touches[0].clientX, e.touches[0].clientY)
    } else {
      handlePanMove(e)
    }
  }

  // Assign employee to desk. The assign endpoint edits the SAVED layout
  // and bumps its version; reloading it wholesale would silently discard
  // unsaved moves/decor/resizes made in either view. Instead adopt the
  // new server version, apply only the assignment to the local layout,
  // and keep the unsaved-changes state exactly as it was.
  const handleAssign = async (employeeId: string, deskId: string | null) => {
    try {
      await assignEmployeeToDesk(companyId, { employee_id: employeeId, desk_id: deskId })
      const fresh = await getOfficeLayout(companyId).catch(() => null)
      if (fresh) {
        setLayoutVersion(fresh.version)
        lastSavedRef.current = serializeLayout(parseLayout(fresh.layout))
      } else if (!unsavedChanges) {
        loadData()
        return
      }
      setLayoutData((prev) => prev ? syncMainRoom({
        ...prev,
        desks: prev.desks.map((d) => {
          if (deskId && d.id === deskId) return { ...d, employee_id: employeeId }
          if (d.employee_id === employeeId) return { ...d, employee_id: undefined }
          return d
        }),
      }) : prev)
      setUnassignedEmployees((prev) => {
        const without = prev.filter((e) => e.employee_id !== employeeId)
        if (deskId) return without
        const emp = allEmployees.find((e) => e.id === employeeId)
        return emp && !without.some((e) => e.employee_id === employeeId)
          ? [...without, { employee_id: emp.id, name: emp.name, role: emp.role }]
          : without
      })
      setEmployeesPlacement((prev) => {
        const without = prev.filter((e) => e.employee_id !== employeeId)
        const desk = deskId ? layoutData?.desks.find((d) => d.id === deskId) : null
        const emp = allEmployees.find((e) => e.id === employeeId)
        return desk && emp
          ? [...without, {
              employee_id: employeeId, desk_id: desk.id, name: emp.name, role: emp.role,
              desk_position: { x: desk.x, y: desk.y, w: desk.w, h: desk.h },
            }]
          : without
      })
      setLayoutUpdateNotice(false)
      if (!unsavedChanges) setSaveState('saved')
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

  /** Resize the whole office (preset or custom) to exactly the chosen
   *  size: no minimum beyond 1 cell, no content clamp — shrinking never
   *  deletes or clips placed items (the canvas still covers them and
   *  editing grows the floor back). Only the sane safety cap applies. */
  const resizeOffice = (width: number, depth: number) => {
    if (!layoutData || !Number.isFinite(width) || !Number.isFinite(depth)) return
    const next = {
      width: Math.min(OFFICE_MAX_WIDTH, Math.max(OFFICE_MIN_WIDTH, Math.round(width))),
      depth: Math.min(OFFICE_MAX_DEPTH, Math.max(OFFICE_MIN_DEPTH, Math.round(depth))),
    }
    const current = officeSizeOf(layoutData)
    if (next.width === current.width && next.depth === current.depth) return
    // Main room follows via syncMainRoom in mutateLayout.
    mutateLayout((l) => ({ ...l, office_size: next }))
    setCustomWidth('')
    setCustomDepth('')
  }

  const itemKey = (type: NonNullable<SelectedItem>['type']) =>
    type === 'room' ? 'rooms' : type === 'desk' ? 'desks' : type === 'zone' ? 'zones'
    : type === 'wall' ? 'walls' : type === 'decor' ? 'decor' : 'doors'

  const moveSelected = (dx: number, dy: number) => {
    if (!selectedItem || !layoutData) return
    // The main room IS the floor (origin + office_size in both views);
    // it cannot be moved away from the origin.
    if (selectedItem.type === 'room' && isMainRoom(layoutData, selectedItem.id)) return
    const key = itemKey(selectedItem.type)
    const item = ((layoutData[key] ?? []) as Array<{ id: string; x: number; y: number; w: number; h: number }>)
      .find((w) => w.id === selectedItem.id)
    if (!item) return
    const moved = { ...item, x: Math.max(0, item.x + dx), y: Math.max(0, item.y + dy) }
    mutateLayout((l) => growOfficeToFit({
      ...l,
      [key]: ((l[key] ?? []) as Array<{ id: string }>).map((w) =>
        w.id === selectedItem.id ? { ...w, x: moved.x, y: moved.y } : w),
    }, moved))
  }

  const rotateSelected = () => {
    if (!selectedItem || !layoutData) return
    if (selectedItem.type === 'room' && isMainRoom(layoutData, selectedItem.id)) {
      const size = officeSizeOf(layoutData)
      resizeOffice(size.depth, size.width)
      return
    }
    const key = itemKey(selectedItem.type)
    const item = ((layoutData[key] ?? []) as Array<{ id: string; x: number; y: number; w: number; h: number }>)
      .find((w) => w.id === selectedItem.id)
    if (!item) return
    mutateLayout((l) => {
      const rotated = {
        ...l,
        [key]: ((l[key] ?? []) as Array<{ id: string; w: number; h: number }>).map((w) =>
          w.id === selectedItem.id ? { ...w, w: w.h, h: w.w } : w),
      }
      const joined = selectedItem.type === 'wall'
        ? { ...rotated, walls: mergeCollinearWalls(rotated.walls ?? [], selectedItem.id) }
        : rotated
      return growOfficeToFit(joined, { ...item, w: item.h, h: item.w })
    })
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
    if (item && (item.type === 'room' || item.type === 'desk' || item.type === 'zone')) {
      const named = item.item as RoomItem | DeskItem | ZoneItem
      setRenameInput('label' in named ? named.label : named.name)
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

  /** Resize the selected item to an exact size. Unrestricted: minimum
   *  1 cell, no floor bound, no overlap block; the floor grows to fit
   *  and a wall resized into a collinear neighbour joins it. */
  const applyResize = (w: number, h: number) => {
    if (!selectedItem || !layoutData) return
    const item = findSelectedItem(layoutData, selectedItem.id)
    if (!item) return
    const nextW = Math.max(1, Math.round(w))
    const nextH = Math.max(1, Math.round(h))
    if (nextW === item.item.w && nextH === item.item.h) return
    // Resizing the main room resizes the office floor itself, so the
    // 2D floor, 3D floor and office_size never disagree.
    if (item.type === 'room' && isMainRoom(layoutData, item.item.id)) {
      resizeOffice(nextW, nextH)
      setResizeWidth(String(nextW))
      setResizeHeight(String(nextH))
      return
    }
    const key = itemKey(item.type)
    mutateLayout((l) => {
      const resized = {
        ...l,
        [key]: ((l[key] ?? []) as Array<{ id: string }>).map((it) =>
          it.id === item.item.id ? { ...it, w: nextW, h: nextH } : it),
      }
      const joined = item.type === 'wall'
        ? { ...resized, walls: mergeCollinearWalls(resized.walls ?? [], item.item.id) }
        : resized
      return growOfficeToFit(joined, { ...item.item, w: nextW, h: nextH })
    })
    setResizeWidth(String(nextW))
    setResizeHeight(String(nextH))
  }

  const handleResizeChange = (dimension: 'width' | 'height', delta: number) => {
    if (!selectedItem || !layoutData) return
    const item = findSelectedItem(layoutData, selectedItem.id)
    if (!item) return
    applyResize(
      dimension === 'width' ? item.item.w + delta : item.item.w,
      dimension === 'height' ? item.item.h + delta : item.item.h,
    )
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

  // Handle employee selection from 3D view (assign mode assigns instead)
  const handle3DSelectEmployee = useCallback((employeeId: string) => {
    if (!layoutData) return
    const desk = layoutData.desks.find((d) => d.employee_id === employeeId)
    if (!desk) return
    if (assignState) {
      handleAssign(assignState.employeeId, desk.id)
      setAssignState(null)
      return
    }
    const presence = effectivePresenceMap.get(employeeId)
    if (presence) {
      setShowDetailPanel({
        employee: { ...presence, deskId: desk.id, deskPosition: { x: desk.x, y: desk.y, w: desk.w, h: desk.h } },
        deskId: desk.id,
      })
    }
    setSelectedItem({ type: 'desk', id: desk.id })
    // handleAssign is recreated each render; assignState gates its use.
  }, [layoutData, effectivePresenceMap, assignState, allEmployees, unsavedChanges])

  // Item selection from 3D picking (assign mode: clicking a desk assigns)
  const handle3DSelectItem = useCallback((item: SelectedItem) => {
    if (assignState) {
      if (item?.type === 'desk') handleAssign(assignState.employeeId, item.id)
      setAssignState(null)
      return
    }
    setSelectedItem(item)
  }, [assignState, layoutData, allEmployees, unsavedChanges])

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

  // Update resize inputs when the selection (or its size) changes.
  // Depending on the whole `selected` object re-ran this on every
  // render and overwrote typed values before blur/Enter could apply.
  const selectedId = selected?.item.id
  const selectedW = selected?.item.w
  const selectedH = selected?.item.h
  useEffect(() => {
    setResizeWidth(selectedW != null ? String(selectedW) : '')
    setResizeHeight(selectedH != null ? String(selectedH) : '')
  }, [selectedId, selectedW, selectedH])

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

  // Idle employees (capped) stroll between their desk and a zone;
  // working/waiting/blocked employees stay seated. Visual only.
  const walkerZones = new Map<string, { zone: ZoneItem; slot: number; slots: number }>()
  if (layoutData && layoutData.zones.length > 0 && !reducedMotion) {
    const idle = layoutData.desks
      .filter((d) => d.employee_id && ['idle', 'paused'].includes(presenceMap.get(d.employee_id)?.status ?? 'idle'))
      .map((d) => d.employee_id as string)
      .sort((a, b) => hashEmployeeId(a) - hashEmployeeId(b))
      .slice(0, MAX_WALKERS)
    const perZone = new Map<string, string[]>()
    for (const id of idle) {
      const zone = layoutData.zones[hashEmployeeId(id) % layoutData.zones.length]
      perZone.set(zone.id, [...(perZone.get(zone.id) ?? []), id])
    }
    for (const id of idle) {
      const zone = layoutData.zones[hashEmployeeId(id) % layoutData.zones.length]
      const group = perZone.get(zone.id) ?? [id]
      walkerZones.set(id, { zone, slot: group.indexOf(id), slots: group.length })
    }
  }

  /* ---- Isometric 2D scene prep (same shape/style as the 3D office) ---- */
  const cellW = canvasSize.width / GRID_SIZE
  const cellD = canvasSize.height / GRID_SIZE
  // The floor is exactly office_size in both views; the canvas may be
  // larger only to keep items visible after an explicit shrink below
  // the content (they sit outside the floor, as in 3D).
  const floorSize = layoutData ? officeSizeOf(layoutData) : { width: cellW, depth: cellD }
  const floorW = floorSize.width
  const floorD = floorSize.depth
  const isoOrigin = isoOriginFor(cellD)
  const isoSize = isoCanvasSize(cellW, cellD, isoOrigin)
  const P = (cx: number, cy: number) => isoProject(cx, cy, isoOrigin)
  const customFloor = !!layoutData?.theme?.floor_color
    && layoutData.theme.floor_color !== DEFAULT_THEME.floor_color
  const customWall = !!layoutData?.theme?.wall_color
    && layoutData.theme.wall_color !== DEFAULT_THEME.wall_color
  const customDesk = !!layoutData?.theme?.desk_color
    && layoutData.theme.desk_color !== DEFAULT_THEME.desk_color
  const gridLines = (
    <g stroke="var(--office-grid)" strokeWidth={0.7} opacity={0.5}>
      {Array.from({ length: Math.floor(floorW / 2) + 1 }, (_, i) => i * 2).map((i) => (
        <line key={`gx${i}`} x1={P(i, 0).x} y1={P(i, 0).y} x2={P(i, floorD).x} y2={P(i, floorD).y} />
      ))}
      {Array.from({ length: Math.floor(floorD / 2) + 1 }, (_, j) => j * 2).map((j) => (
        <line key={`gy${j}`} x1={P(0, j).x} y1={P(0, j).y} x2={P(floorW, j).x} y2={P(floorW, j).y} />
      ))}
    </g>
  )
  const wallPanelLines = (
    <g stroke="var(--office-wall-edge)" strokeWidth={0.8} opacity={0.45}>
      {Array.from({ length: Math.floor(floorW / 4) + 1 }, (_, i) => i * 4).map((i) => (
        <line key={`wx${i}`} x1={P(i, 0).x} y1={P(i, 0).y} x2={P(i, 0).x} y2={P(i, 0).y - ISO_WALL_H} />
      ))}
      {Array.from({ length: Math.floor(floorD / 4) + 1 }, (_, j) => j * 4).map((j) => (
        <line key={`wy${j}`} x1={P(0, j).x} y1={P(0, j).y} x2={P(0, j).x} y2={P(0, j).y - ISO_WALL_H} />
      ))}
      <line x1={P(0, 0).x} y1={P(0, 0).y - 10} x2={P(floorW, 0).x} y2={P(floorW, 0).y - 10} />
      <line x1={P(0, 0).x} y1={P(0, 0).y - 10} x2={P(0, floorD).x} y2={P(0, floorD).y - 10} />
    </g>
  )

  const isoItems = (() => {
    if (!layoutData) return null
    type Entry = { depth: number; node: React.ReactNode }
    const entries: Entry[] = []
    const deskTop = customDesk ? layoutData.theme!.desk_color : 'var(--office-desk)'
    for (const desk of layoutData.desks) {
      const isSelected = selectedItem?.type === 'desk' && selectedItem.id === desk.id
      const isDragging = draggedItem?.id === desk.id
      const inset = 0.14
      const monL = P(desk.x + 0.65, desk.y + 0.5)
      const monR = P(desk.x + desk.w - 0.65, desk.y + 0.5)
      const kbL = P(desk.x + desk.w / 2 - 0.55, desk.y + desk.h - 0.42)
      const kbR = P(desk.x + desk.w / 2 + 0.55, desk.y + desk.h - 0.42)
      const mug = P(desk.x + desk.w - 0.5, desk.y + desk.h - 0.55)
      entries.push({
        depth: desk.x + desk.w + desk.y + desk.h,
        node: (
          <g key={`desk-${desk.id}`} data-testid={`desk-${desk.id}`}
            style={{ cursor: isDragging ? 'grabbing' : 'grab' }}
            onMouseDown={(e) => startDrag(e, 'desk', desk)}
            onTouchStart={(e) => startDrag({ clientX: e.touches[0].clientX, clientY: e.touches[0].clientY, stopPropagation: () => e.stopPropagation() }, 'desk', desk)}>
            <polygon points={isoRectPoints(desk.x, desk.y, desk.w, desk.h, isoOrigin)} fill="transparent" />
            <ellipse cx={P(desk.x + desk.w / 2, desk.y + desk.h / 2).x}
              cy={P(desk.x + desk.w / 2, desk.y + desk.h / 2).y + 4}
              rx={(desk.w + desk.h) * 8} ry={(desk.w + desk.h) * 3.4}
              fill="#7c5a36" opacity={0.13} pointerEvents="none" />
            {/* side leg panels + drawer unit, then the top slab */}
            <IsoBox x={desk.x + inset} y={desk.y + inset}
              w={0.16} h={Math.max(0.4, desk.h - inset * 2)}
              height={13} origin={isoOrigin} top="var(--office-desk-left)"
              left="var(--office-desk-left)" right="var(--office-desk-right)"
              stroke="var(--office-desk-edge)" strokeWidth={0.9} />
            <IsoBox x={desk.x + desk.w - inset - 0.62} y={desk.y + inset + 0.12}
              w={0.62} h={Math.max(0.4, desk.h - inset * 2 - 0.24)}
              height={12} origin={isoOrigin} top="var(--office-desk-left)"
              left="var(--office-desk-left)" right="var(--office-desk-right)"
              stroke="var(--office-desk-edge)" strokeWidth={0.9} />
            <IsoBox x={desk.x + inset} y={desk.y + inset}
              w={Math.max(0.4, desk.w - inset * 2)} h={Math.max(0.4, desk.h - inset * 2)}
              height={4} lift={13} origin={isoOrigin} top={deskTop}
              left="var(--office-desk-left)" right="var(--office-desk-right)"
              stroke={isSelected || isDragging ? 'var(--color-accent)' : 'var(--office-desk-edge)'}
              strokeWidth={isSelected || isDragging ? 2.4 : 1.2} />
            {/* desk mat, keyboard, mug */}
            <polygon points={isoRectPoints(desk.x + desk.w / 2 - 0.85, desk.y + desk.h - 0.78, 1.7, 0.62, isoOrigin, 17.4)}
              fill="var(--office-zone-inner)" fillOpacity={0.35} pointerEvents="none" />
            <g pointerEvents="none">
              <polygon points={`${kbL.x},${kbL.y - 17} ${kbR.x},${kbR.y - 17} ${kbR.x + 7},${kbR.y - 12} ${kbL.x + 7},${kbL.y - 12}`}
                fill="#e5e7eb" stroke="#b6bcc7" strokeWidth={0.8} strokeLinejoin="round" />
              <circle cx={mug.x} cy={mug.y - 19} r={3.6} fill="#e8930c" stroke="#b45309" strokeWidth={0.8} />
            </g>
            {/* monitor on a stand along the back edge */}
            <g pointerEvents="none">
              <polygon
                points={`${(monL.x + monR.x) / 2 - 3},${(monL.y + monR.y) / 2 - 17} ${(monL.x + monR.x) / 2 + 3},${(monL.y + monR.y) / 2 - 17} ${(monL.x + monR.x) / 2 + 3},${(monL.y + monR.y) / 2 - 27} ${(monL.x + monR.x) / 2 - 3},${(monL.y + monR.y) / 2 - 27}`}
                fill="var(--office-monitor)" />
              <polygon
                points={`${monL.x},${monL.y - 24} ${monR.x},${monR.y - 24} ${monR.x},${monR.y - 55} ${monL.x},${monL.y - 55}`}
                fill="var(--office-monitor)" stroke="var(--office-desk-edge)" strokeWidth={1.2} strokeLinejoin="round" />
              <polygon
                points={`${monL.x + 5},${monL.y - 28} ${monR.x - 5},${monR.y - 28} ${monR.x - 5},${monR.y - 51} ${monL.x + 5},${monL.y - 51}`}
                fill={desk.employee_id ? 'var(--office-screen-on)' : 'var(--office-screen-off)'} />
            </g>
            {/* every desk has a chair, assigned or not */}
            <DeskChair2D desk={desk} origin={isoOrigin} />
          </g>
        ),
      })
    }
    for (const item of layoutData.decor ?? []) {
      const isSelected = selectedItem?.type === 'decor' && selectedItem.id === item.id
      const anchor = P(item.x + item.w / 2, item.y + item.h / 2)
      const oldCx = (item.x + item.w / 2) * GRID_SIZE
      const oldCy = (item.y + item.h / 2) * GRID_SIZE
      entries.push({
        depth: item.x + item.w + item.y + item.h,
        node: (
          <g key={`decor-${item.id}`} data-testid={`decor-${item.id}`} data-decor-item-kind={item.kind}
            style={{ cursor: draggedItem?.id === item.id ? 'grabbing' : 'grab' }}
            onMouseDown={(e) => startDrag(e, 'decor', item)}
            onTouchStart={(e) => startDrag({ clientX: e.touches[0].clientX, clientY: e.touches[0].clientY, stopPropagation: () => e.stopPropagation() }, 'decor', item)}>
            <polygon points={isoRectPoints(item.x, item.y, item.w, item.h, isoOrigin)} fill="transparent" />
            {item.kind === 'rug' ? (
              <polygon points={isoRectPoints(item.x + 0.15, item.y + 0.15, item.w - 0.3, item.h - 0.3, isoOrigin)}
                fill={item.color || decorCatalogEntry(item.kind).color} fillOpacity={0.45}
                stroke="var(--office-zone-inner)" strokeWidth={1.4} pointerEvents="none" />
            ) : (
              <g transform={`translate(${anchor.x} ${anchor.y}) scale(0.92) translate(${-oldCx} ${-oldCy})`}>
                <Decor2D item={item} />
              </g>
            )}
            {isSelected && (
              <polygon points={isoRectPoints(item.x, item.y, item.w, item.h, isoOrigin)}
                fill="none" stroke="var(--color-accent)" strokeWidth={2.2}
                strokeDasharray="5,3" pointerEvents="none" />
            )}
          </g>
        ),
      })
    }
    for (const wall of layoutData.walls ?? []) {
      const others = [...(layoutData.walls ?? []), ...(layoutData.doors ?? [])]
      const bar = wallRenderRect(wall, others)
      const bx = bar.x / GRID_SIZE, by = bar.y / GRID_SIZE
      const bw = bar.w / GRID_SIZE, bh = bar.h / GRID_SIZE
      const horizontal = wall.w >= wall.h
      const isWallSelected = selectedItem?.type === 'wall' && selectedItem.id === wall.id
      const handlePos = horizontal
        ? [{ end: 'start' as const, at: P(bx, by + bh / 2) }, { end: 'end' as const, at: P(bx + bw, by + bh / 2) }]
        : [{ end: 'start' as const, at: P(bx + bw / 2, by) }, { end: 'end' as const, at: P(bx + bw / 2, by + bh) }]
      entries.push({
        depth: wall.x + wall.w + wall.y + wall.h,
        node: (
          <g key={`wall-${wall.id}`} data-testid={`wall-${wall.id}`}
            style={{ cursor: draggedItem?.id === wall.id ? 'grabbing' : 'grab' }}
            onMouseDown={(e) => startDrag(e, 'wall', wall)}
            onTouchStart={(e) => startDrag({ clientX: e.touches[0].clientX, clientY: e.touches[0].clientY, stopPropagation: () => e.stopPropagation() }, 'wall', wall)}>
            <polygon points={isoRectPoints(wall.x, wall.y, wall.w, wall.h, isoOrigin)} fill="transparent" />
            <IsoBox x={bx} y={by} w={bw} h={bh} height={38} origin={isoOrigin}
              top={customWall ? layoutData.theme!.wall_color : 'var(--office-wall-top)'}
              left="var(--office-wall-left)" right="var(--office-wall-right)"
              stroke={isWallSelected ? 'var(--color-accent)' : 'var(--office-wall-edge)'}
              strokeWidth={isWallSelected ? 2.4 : 1.1} />
            {isWallSelected && handlePos.map((handle) => (
              <circle key={handle.end} data-testid={`wall-handle-${handle.end}`}
                cx={handle.at.x} cy={handle.at.y - 38} r={7}
                fill="var(--color-accent)" stroke="var(--color-bg-primary)" strokeWidth={2}
                style={{ cursor: horizontal ? 'ew-resize' : 'ns-resize' }}
                aria-label={t("طرف الحائط")}
                onMouseDown={(e) => startWallEndDrag(e, wall, handle.end)}
                onTouchStart={(e) => startWallEndDrag(
                  { clientX: e.touches[0].clientX, clientY: e.touches[0].clientY, stopPropagation: () => e.stopPropagation() },
                  wall, handle.end)} />
            ))}
          </g>
        ),
      })
    }
    for (const door of layoutData.doors ?? []) {
      const bar = doorRenderRect(door, layoutData.walls ?? [])
      const bx = bar.x / GRID_SIZE, by = bar.y / GRID_SIZE
      const bw = bar.w / GRID_SIZE, bh = bar.h / GRID_SIZE
      const isDoorSelected = selectedItem?.type === 'door' && selectedItem.id === door.id
      entries.push({
        depth: door.x + door.w + door.y + door.h,
        node: (
          <g key={`door-${door.id}`} data-testid={`door-${door.id}`}
            style={{ cursor: draggedItem?.id === door.id ? 'grabbing' : 'grab' }}
            onMouseDown={(e) => startDrag(e, 'door', door)}
            onTouchStart={(e) => startDrag({ clientX: e.touches[0].clientX, clientY: e.touches[0].clientY, stopPropagation: () => e.stopPropagation() }, 'door', door)}>
            <polygon points={isoRectPoints(door.x, door.y, door.w, door.h, isoOrigin)} fill="transparent" />
            <IsoBox x={bx} y={by} w={bw} h={bh} height={38} origin={isoOrigin}
              top="#fde68a" left="#fcd34d" right="#fbbf24"
              stroke={isDoorSelected ? 'var(--color-accent)' : '#b45309'}
              strokeWidth={1.4} dash="4,2" />
          </g>
        ),
      })
    }
    return entries.sort((a, b) => a.depth - b.depth).map((e) => e.node)
  })()

  const roomCounts = {
    desks: layoutData?.desks.length ?? 0,
    working: [...presenceMap.values()].filter((p) => p.status === 'working').length,
    waiting: [...presenceMap.values()].filter(
      (p) => p.status === 'waiting_approval' || p.status === 'waiting_input').length,
    idle: [...presenceMap.values()].filter(
      (p) => p.status === 'idle' || p.status === 'paused').length,
    decor: layoutData?.decor?.length ?? 0,
  }


  /* Bottom build dock: one Build button opens a rectangular palette of
   * every build/decor item with a 3D-style preview. Pick an item, then
   * click/tap anywhere in the office to place it (2D floor or 3D floor).
   * The palette stays mounted while closed so the open/close motion is
   * smooth; its buttons leave the tab order until it opens. */
  const buildTools: Array<[Exclude<Tool, 'select'>, string]> = [
    ['addRoom', t("إضافة غرفة")],
    ['addDesk', t("إضافة مكتب")],
    ['addZone', t("إضافة منطقة")],
    ['addWall', t("إضافة حائط")],
    ['addWallH', t("حائط أفقي")],
    ['addDoor', t("إضافة باب")],
  ]
  const activeBuildName = tool === 'addDecor'
    ? t(decorCatalogEntry(decorKind).label)
    : buildTools.find(([id]) => id === tool)?.[1]
  const buildDock = (
    <div className="nx-build-dock">
      <div className="nx-build-bar">
        <button type="button" className="nx-build-toggle" data-testid="build-toggle"
          aria-expanded={buildOpen} aria-controls="office-build-palette"
          onClick={() => setBuildOpen((open) => !open)}>
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor"
            strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <path d="M13.2 3.8a5.2 5.2 0 0 0-5.9 6.1L3 14.2V21h6.8l4.3-4.3a5.2 5.2 0 0 0 6.1-5.9l-3.6 3.6-2.9-2.9 3.6-3.6a5.2 5.2 0 0 0-4.1-4.1Z" />
          </svg>
          {t("أدوات البناء")}
          <span aria-hidden="true">{buildOpen ? '▾' : '▴'}</span>
        </button>
        <span className="nx-build-status" role="status" aria-live="polite">
          {tool !== 'select'
            ? `${activeBuildName ?? ''} · ${t("اضغط في أي مكان فاضي لوضع القطعة. تقدر تحركها وتدوّرها وتحذفها بعد كده.")}`
            : t("اسحب المكاتب والحوائط والأبواب والديكور لتحريكها. R للتدوير، Delete للحذف، Ctrl+Z للتراجع.")}
        </span>
        {tool !== 'select' && (
          <button type="button" className="btn btn-secondary" onClick={cancelTool}>
            {t("إلغاء")}
          </button>
        )}
      </div>
      <div id="office-build-palette" data-testid="build-palette"
        className={`nx-build-palette${buildOpen ? ' open' : ''}`}
        aria-hidden={!buildOpen}>
        <div className="nx-build-palette-inner">
          <div className="nx-build-row" role="toolbar" aria-label={t("أدوات البناء")}>
            <span className="nx-build-group-label">{t("أدوات البناء")}</span>
            {buildTools.map(([id, label]) => (
              <button key={id} type="button" data-tool={id} tabIndex={buildOpen ? 0 : -1}
                className={`nx-build-item${tool === id ? ' active' : ''}`}
                aria-label={label} title={label}
                aria-pressed={tool === id}
                onClick={() => { setTool(id); setAssignState(null) }}>
                <BuildThumb kind={id} />
                <span className="nx-build-name">{label}</span>
              </button>
            ))}
            <span className="nx-build-group-label">{t("ديكور وأثاث")}</span>
            {DECOR_CATALOG.map((entry) => (
              <button key={entry.kind} type="button" data-decor-kind={entry.kind}
                tabIndex={buildOpen ? 0 : -1}
                className={`nx-build-item${tool === 'addDecor' && decorKind === entry.kind ? ' active' : ''}`}
                aria-label={t(entry.label)} title={t(entry.label)}
                aria-pressed={tool === 'addDecor' && decorKind === entry.kind}
                onClick={() => {
                  // Re-clicking the armed piece keeps it armed: "+ Add
                  // furniture" pre-arms Plant, and clicking Plant to
                  // confirm used to silently disarm it, so floor clicks
                  // did nothing and Save stayed disabled (sweep
                  // 2026-12-29 15:54). Esc / Cancel disarms.
                  setDecorKind(entry.kind); setTool('addDecor'); setAssignState(null)
                }}>
                <BuildThumb kind={entry.kind} />
                <span className="nx-build-name">{t(entry.label)}</span>
              </button>
            ))}
          </div>
        </div>
      </div>
    </div>
  )

  if (loading) {
    return <div className="section-loading">{t("جاري تحميل المكتب...")}</div>
  }

  if (error && !layoutData) {
    return <div className="error-message">{error}</div>
  }

  return (
    <div className="office-section nx-office">
      <div className="office-header">
        <div className="office-header-text">
          <h2>{viewMode === '3d' ? t("مكتب ثلاثي الأبعاد") : t("مكتب ثنائي الأبعاد")}</h2>
          {viewMode === '3d' && (
            <p className="office-subtitle">{t("نفس الطابق من الأعلى. حرّك مكتبًا في العرض ثنائي الأبعاد وسيتحرك هنا.")}</p>
          )}
        </div>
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
          <div className="segmented" role="group" aria-label={t("المكتب")}>
            <button
              className={`segmented-btn ${viewMode === '2d' ? 'active' : ''}`}
              onClick={() => setViewMode('2d')}
              aria-label={t("ثنائي الأبعاد")}
              aria-pressed={viewMode === '2d'}
              disabled={viewMode === '3d' && loading}
            >
              2D
            </button>
            <button
              className={`segmented-btn ${viewMode === '3d' ? 'active' : ''}`}
              onClick={() => setViewMode('3d')}
              aria-label={t("ثلاثي الأبعاد")}
              aria-pressed={viewMode === '3d'}
              disabled={viewMode === '2d' && loading}
            >
              3D
            </button>
          </div>
          <button className="btn btn-secondary" onClick={handleSave} disabled={!unsavedChanges || saveState === 'saving'}>
            {saveState === 'saving' ? t("جاري الحفظ...") : t("حفظ")}
          </button>
          <button className="btn btn-primary" onClick={addFurniture}>
            + {t("إضافة أثاث")}
          </button>
        </div>
      </div>

      {error && <div className="error-message">{error}</div>}

      <div className="office-main">
        {viewMode === '2d' && (
          <div className="office-canvas-card">
            <div className="office-canvas-bar">
              <button type="button" className={`canvas-bar-btn ${tool === 'select' ? 'active' : ''}`}
                onClick={cancelTool} aria-label={t("تحديد")} title={t("تحديد")}>
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true"><circle cx="12" cy="12" r="8" /><circle cx="12" cy="12" r="2.5" /></svg>
              </button>
              <button type="button" className="canvas-bar-btn" onClick={handleUndo}
                disabled={history.length === 0} aria-label={t("تراجع")} title={t("تراجع")}>
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M9 14 4 9l5-5" /><path d="M4 9h10a6 6 0 0 1 0 12h-3" /></svg>
              </button>
              <button type="button" className="canvas-bar-btn" onClick={zoomReset}
                aria-label={t("إعادة تعيين")} title={t("إعادة تعيين")}>
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M21 12a9 9 0 1 1-2.64-6.36M21 3v6h-6" /></svg>
              </button>
              <span className="canvas-bar-sep" aria-hidden="true" />
              <button type="button" className="canvas-bar-btn" onClick={zoomOut} aria-label={t("تصغير")}>−</button>
              <button type="button" className="canvas-bar-btn" onClick={zoomIn} aria-label={t("تكبير")}>+</button>
              <span className="canvas-bar-meta">{t("أيزومتري")} · {Math.round(zoom * 100)}%</span>
            </div>
          <div
            ref={canvasContainerRef}
            className={`office-canvas-container${tool !== 'select' ? ' is-building' : ''}`}
            data-testid="office-canvas"
            onMouseDown={handlePanStart}
            onMouseMove={handleCanvasMouseMove}
            onMouseUp={() => endDrag()}
            onMouseLeave={() => { setGhost(null); endDrag() }}
            onTouchStart={handlePanStart}
            onTouchMove={handleCanvasTouchMove}
            onTouchEnd={() => endDrag()}
            onWheel={handleWheel}
            onClick={handleCanvasClick}
          >
            <svg
              ref={svgRef}
              className="office-iso-svg"
              width={isoSize.width}
              height={isoSize.height}
              style={{
                transform: `translate(${pan.x}px, ${pan.y}px) scale(${zoom})`,
                transformOrigin: '0 0',
              }}
              role="img"
              aria-label={t("مكتب ثنائي الأبعاد")}
            >
              {/* Isometric floor slab + two back walls (same shape as 3D) */}
              <g pointerEvents="none" aria-hidden="true" data-testid="office-iso-floor">
                <polygon
                  points={`${P(0, floorD).x},${P(0, floorD).y} ${P(floorW, floorD).x},${P(floorW, floorD).y} ${P(floorW, floorD).x},${P(floorW, floorD).y + 12} ${P(0, floorD).x},${P(0, floorD).y + 12}`}
                  fill="var(--office-slab-left)" />
                <polygon
                  points={`${P(floorW, 0).x},${P(floorW, 0).y} ${P(floorW, floorD).x},${P(floorW, floorD).y} ${P(floorW, floorD).x},${P(floorW, floorD).y + 12} ${P(floorW, 0).x},${P(floorW, 0).y + 12}`}
                  fill="var(--office-slab-right)" />
                <polygon points={isoRectPoints(0, 0, floorW, floorD, isoOrigin)}
                  data-testid="office-floor" data-floor-width={floorW} data-floor-depth={floorD}
                  fill={customFloor ? layoutData?.theme?.floor_color : 'var(--office-floor)'}
                  stroke="var(--office-floor-line)" strokeWidth={1.2} />
                {gridLines}
                {/* back-left wall (x = 0 edge) */}
                <polygon
                  points={`${P(0, 0).x},${P(0, 0).y} ${P(0, floorD).x},${P(0, floorD).y} ${P(0, floorD).x},${P(0, floorD).y - ISO_WALL_H} ${P(0, 0).x},${P(0, 0).y - ISO_WALL_H}`}
                  fill={customWall ? layoutData?.theme?.wall_color : 'var(--office-wall-left)'}
                  stroke="var(--office-wall-edge)" strokeWidth={1} />
                {/* back-right wall (y = 0 edge) */}
                <polygon
                  points={`${P(0, 0).x},${P(0, 0).y} ${P(floorW, 0).x},${P(floorW, 0).y} ${P(floorW, 0).x},${P(floorW, 0).y - ISO_WALL_H} ${P(0, 0).x},${P(0, 0).y - ISO_WALL_H}`}
                  fill={customWall ? layoutData?.theme?.wall_color : 'var(--office-wall-right)'}
                  fillOpacity={customWall ? 0.82 : 1}
                  stroke="var(--office-wall-edge)" strokeWidth={1} />
                {wallPanelLines}
              </g>

              {/* Zones: tinted floor areas */}
              {layoutData?.zones.map((zone) => {
                const kind = zoneKind(zone)
                const color = zone.color || ZONE_KIND_COLORS[kind]
                return (
                  <g key={zone.id} data-zone-kind={kind} pointerEvents="none">
                    <polygon points={isoRectPoints(zone.x, zone.y, zone.w, zone.h, isoOrigin)}
                      fill={color} fillOpacity={0.32} stroke={color} strokeWidth={1.6} />
                    <polygon points={isoRectPoints(zone.x + 0.3, zone.y + 0.3, Math.max(0.1, zone.w - 0.6), Math.max(0.1, zone.h - 0.6), isoOrigin)}
                      fill="none" stroke="var(--office-zone-inner)" strokeOpacity={0.65}
                      strokeWidth={1.2} strokeDasharray="5,4" />
                  </g>
                )
              })}

              {/* Rooms: floor outlines (main room is the floor itself) */}
              {layoutData?.rooms.map((room) => (
                <polygon key={room.id} pointerEvents="none"
                  points={isoRectPoints(room.x, room.y, room.w, room.h, isoOrigin)}
                  fill="var(--office-room)" fillOpacity={0.16}
                  stroke={selectedItem?.type === 'room' && selectedItem.id === room.id ? 'var(--color-accent)' : 'var(--office-floor-line)'}
                  strokeWidth={selectedItem?.type === 'room' && selectedItem.id === room.id ? 2.2 : 1} />
              ))}

              {/* Desks, decor, walls, doors — painter order by depth */}
              {isoItems}

              {/* Characters + name pills stay upright, above the floor */}
              {layoutData?.desks.map((desk) => {
                if (!desk.employee_id) {
                  const { display: labelDisplay } = truncateWithTooltip(desk.label, 12)
                  const anchor = P(desk.x + desk.w / 2, desk.y + desk.h + 0.55)
                  const w = Math.max(52, labelDisplay.length * 7 + 18)
                  return (
                    <g key={`label-${desk.id}`} pointerEvents="none">
                      <rect x={anchor.x - w / 2} y={anchor.y - 10} width={w} height={20} rx={10}
                        fill="var(--office-pill)" fillOpacity={0.95} stroke="var(--color-border)" />
                      <text x={anchor.x} y={anchor.y + 4} textAnchor="middle" fontSize={11}
                        fontWeight={600} fill="var(--color-text-secondary)">{labelDisplay}</text>
                    </g>
                  )
                }
                const presence = presenceMap.get(desk.employee_id)
                const employee = allEmployees.find((e) => e.id === desk.employee_id)
                const employeeName = employee?.name || presence?.name || ''
                const role = presence?.title || employee?.role || ''
                const { display: nameDisplay } = truncateWithTooltip(employeeName, 16)
                const { display: roleDisplay } = truncateWithTooltip(role, 20)
                const statusText = presence ? tDynamic(presence.status_text) : ''
                const { display: statusDisplay } = truncateWithTooltip(statusText, 20)

                // Same seated/stroll geometry (cells) as the 3D view.
                const homeCell = seatedCell(desk)
                const home = { x: homeCell.x * GRID_SIZE, y: homeCell.y * GRID_SIZE }
                let charPos = home
                let charMode: 'seated' | 'standing' | 'walking' = 'seated'
                let facingLeft = false
                const stroll = tool === 'select' && !assignState
                  ? walkerZones.get(desk.employee_id) : undefined
                if (stroll) {
                  const { zone, slot, slots } = stroll
                  const targetCell = strollTargetCell(zone, slot, slots)
                  const target = { x: targetCell.x * GRID_SIZE, y: targetCell.y * GRID_SIZE }
                  const aisleY = strollAisleY(homeCell.y, targetCell.y) * GRID_SIZE
                  const path = [home, { x: home.x, y: aisleY }, { x: target.x, y: aisleY }, target]
                  const cycle = walkCycle(desk.employee_id, walkNow)
                  if (cycle.phase === 'to' || cycle.phase === 'back') {
                    const p = cycle.phase === 'to' ? cycle.progress : 1 - cycle.progress
                    const pt = pointAlongPath(path, p)
                    charPos = { x: pt.x, y: pt.y }
                    charMode = 'walking'
                    facingLeft = (cycle.phase === 'to' ? pt.dx : -pt.dx) < -2
                  } else if (cycle.phase === 'at') {
                    const wander = strollWanderCell(desk.employee_id, walkNow)
                    charPos = {
                      x: target.x + wander.x * GRID_SIZE,
                      y: target.y + wander.y * GRID_SIZE,
                    }
                    charMode = 'standing'
                  }
                }
                const feet = charMode === 'seated'
                  ? P(homeCell.x, homeCell.y)
                  : P(charPos.x / GRID_SIZE, charPos.y / GRID_SIZE)
                const pillW = Math.max(58, Math.min(124,
                  Math.max(nameDisplay.length * 7.4, roleDisplay.length * 6, statusDisplay.length * 5.8) + 24))
                const pillH = roleDisplay || statusDisplay ? 34 : 23
                const pillTop = feet.y + 10 + pillH > isoSize.height - 6
                  ? feet.y - 76 - pillH : feet.y + 10
                const pillCx = Math.max(pillW / 2 + 4,
                  Math.min(isoSize.width - pillW / 2 - 4, feet.x))
                return (
                  <g key={`emp-${desk.id}`}>
                    <DeskCharacter
                      employeeId={desk.employee_id}
                      name={employeeName}
                      status={presence?.status || 'idle'}
                      statusText={statusText}
                      deskWidth={desk.w * GRID_SIZE}
                      deskHeight={desk.h * GRID_SIZE}
                      mode={charMode}
                      cx={feet.x}
                      feetY={feet.y}
                      facingLeft={facingLeft}
                      walkPhase={walkNow * 7 + hashEmployeeId(desk.employee_id)}
                    />
                    <g pointerEvents="none" data-testid={`employee-label-${desk.employee_id}`}>
                      <rect x={pillCx - pillW / 2} y={pillTop} width={pillW} height={pillH} rx={10}
                        fill="var(--office-pill)" fillOpacity={0.97} stroke="var(--color-border)" strokeWidth={1.1} />
                      <circle cx={pillCx - pillW / 2 + 12} cy={pillTop + 12} r={3.6}
                        fill={getPresenceColor(presence?.status || 'idle')} />
                      <text x={pillCx + 5} y={pillTop + 16} textAnchor="middle"
                        fontSize={11} fontWeight={700} fill="var(--color-text-primary)">
                        {nameDisplay}
                      </text>
                      {roleDisplay && (
                        <text x={pillCx} y={pillTop + 30} textAnchor="middle"
                          fontSize={9} fill="var(--color-text-secondary)">
                          {roleDisplay}
                        </text>
                      )}
                      {statusDisplay && !roleDisplay && (
                        <text x={pillCx} y={pillTop + 30} textAnchor="middle"
                          fontSize={9} fontWeight={600} fill={getPresenceColor(presence?.status || 'idle')}>
                          {statusDisplay}
                        </text>
                      )}
                    </g>
                  </g>
                )
              })}

              {/* Room labels */}
              {layoutData?.rooms.map((room) => {
                const anchor = P(room.x + Math.min(room.w / 2, 2.4), room.y + 0.35)
                const w = Math.max(84, room.name.length * 9 + 22)
                return (
                  <g key={`label-${room.id}`} pointerEvents="none">
                    <rect x={anchor.x - w / 2} y={anchor.y - 30} width={w} height={21} rx={10.5}
                      fill="var(--color-bg-primary)" fillOpacity={0.92} stroke="var(--color-border)" />
                    <text x={anchor.x} y={anchor.y - 15} textAnchor="middle"
                      fontSize={12} fill="var(--color-text-primary)" fontWeight={700}>
                      {room.name}
                    </text>
                  </g>
                )
              })}

              {/* Detected enclosed rooms */}
              {previewRooms.map(room => (
                <g key={`detected-${room.id}`} pointerEvents="none"
                  data-testid={building ? 'detected-room-preview' : 'detected-room'}>
                  <polygon points={isoRectPoints(room.x, room.y, room.w, room.h, isoOrigin)}
                    fill="#22c55e" fillOpacity={building ? 0.16 : 0.07}
                    stroke="#22c55e" strokeWidth={building ? 2.4 : 1} strokeDasharray="4,3" />
                </g>
              ))}

              {/* Drag preview */}
              {draggedItem && layoutData && (() => {
                const key = draggedItem.type === 'desk' ? 'desks' : draggedItem.type === 'wall' ? 'walls' : draggedItem.type === 'decor' ? 'decor' : 'doors'
                const item = (layoutData[key] ?? []).find((i) => i.id === draggedItem.id)
                if (!item) return null
                return (
                  <polygon points={isoRectPoints(item.x, item.y, item.w, item.h, isoOrigin)}
                    fill="var(--color-accent)" fillOpacity={0.18}
                    stroke="var(--color-accent)" strokeWidth={2} strokeDasharray="5,4"
                    pointerEvents="none" />
                )
              })()}

              {/* Ghost preview while an add tool is active */}
              {tool !== 'select' && ghost && (
                <g pointerEvents="none">
                  <polygon
                    data-testid="build-ghost"
                    data-cell-x={ghost.x}
                    data-cell-y={ghost.y}
                    data-w={toolSize(tool).w}
                    data-h={toolSize(tool).h}
                    points={isoRectPoints(ghost.x, ghost.y, toolSize(tool).w, toolSize(tool).h, isoOrigin)}
                    fill="var(--color-accent)" fillOpacity={0.22}
                    stroke="var(--color-accent)" strokeWidth={2} strokeDasharray="5,3"
                  />
                  <text
                    x={P(ghost.x + toolSize(tool).w / 2, ghost.y + toolSize(tool).h / 2).x}
                    y={P(ghost.x + toolSize(tool).w / 2, ghost.y + toolSize(tool).h / 2).y + 6}
                    textAnchor="middle" fontSize={17} fontWeight={700} fill="var(--color-accent)"
                  >+</text>
                </g>
              )}
            </svg>
            {layoutData && layoutData.zones.length > 0 && (
              <div className="office-legend" data-testid="office-legend" aria-hidden="true">
                {departments
                  .filter((dept) => layoutData.desks.some((d) => d.employee_id
                    && allEmployees.some((e) => e.id === d.employee_id && e.department_id === dept.id)))
                  .map((dept) => (
                    <span key={`dept-${dept.id}`} className="office-legend-chip">
                      <span className="office-legend-dot" style={{ background: dept.color || '#64748b' }} />
                      {dept.name}
                    </span>
                  ))}
                {layoutData.zones.map((zone) => (
                  <span key={zone.id} className="office-legend-chip">
                    <span className="office-legend-dot"
                      style={{ background: zone.color || ZONE_KIND_COLORS[zoneKind(zone)] }} />
                    {zone.name}
                  </span>
                ))}
              </div>
            )}
          </div>
          {buildDock}
          </div>
      )}

      {viewMode === '3d' && layoutData && (
        <div className="office-canvas-card office-3d-wrapper" data-testid="office-3d-container">
          <div className="office-canvas-bar">
            <span className="canvas-bar-meta canvas-bar-meta-start">
              {camPreset === 'top' ? t("من الأعلى") : t("أيزومتري")} · 100%
            </span>
          </div>
          <Suspense fallback={<div style={{ height: '100%', display: 'flex', alignItems: 'center', justifyContent: 'center', color: 'var(--color-text-secondary)' }}>{t("جاري تحميل العرض ثلاثي الأبعاد...")}</div>}>
            <Office3DView
              layout={layoutData}
              presenceMap={effectivePresenceMap}
              onSelectEmployee={handle3DSelectEmployee}
              selectedEmployeeId={showDetailPanel?.employee.employee_id ?? null}
              onFallbackTo2D={() => setViewMode('2d')}
              cameraPreset={camPreset}
              cameraNonce={camNonce}
              placementSize={tool !== 'select' ? toolSize(tool) : null}
              onPlaceAtCell={tool !== 'select' ? (cell) => placeAt(tool, cell) : undefined}
              selectedItem={selectedItem}
              onSelectItem={handle3DSelectItem}
              onItemDragStart={startDragAtCell}
              onItemDragMove={dragMoveToCell}
              onItemDragEnd={() => endDrag(false)}
              assignMode={!!assignState}
            />
          </Suspense>
          {buildDock}
        </div>
      )}

        {/* Right sidebar: Unassigned employees + Detail panel */}
        <div className="office-sidebar">
          <div className="sidebar-section camera-panel">
            <h3>{t("الكاميرا")} <small>{viewMode === '3d' && camPreset === 'top' ? t("من الأعلى") : t("أيزومتري")}</small></h3>
            <div className="camera-presets">
              <button type="button"
                className={`btn btn-secondary ${viewMode === '2d' || camPreset === 'iso' ? 'camera-active' : ''}`}
                aria-pressed={viewMode === '2d' || camPreset === 'iso'}
                onClick={() => { setCamPreset('iso'); setCamNonce((n) => n + 1) }}>
                {t("أيزومتري")}
              </button>
              <button type="button"
                className={`btn btn-secondary ${viewMode === '3d' && camPreset === 'top' ? 'camera-active' : ''}`}
                aria-pressed={viewMode === '3d' && camPreset === 'top'}
                onClick={() => { setCamPreset('top'); setCamNonce((n) => n + 1); setViewMode('3d') }}>
                {t("من الأعلى")}
              </button>
            </div>
            <dl className="camera-rows">
              <div><dt>{t("الدوران")}</dt><dd dir="ltr">45°</dd></div>
              <div><dt>{t("التكبير")}</dt><dd dir="ltr">{viewMode === '2d' ? `${Math.round(zoom * 100)}%` : '100%'}</dd></div>
            </dl>
          </div>

          <div className="sidebar-section room-panel">
            <h3>{t("في الغرفة")} <small>{roomCounts.desks === 1 ? t("مكتب واحد") : `${roomCounts.desks} ${t("مكاتب")}`}</small></h3>
            <dl className="camera-rows">
              <div><dt>{t("يعمل")}</dt><dd>{roomCounts.working}</dd></div>
              <div><dt>{t("قيد الانتظار")}</dt><dd>{roomCounts.waiting}</dd></div>
              <div><dt>{t("خامل")}</dt><dd>{roomCounts.idle}</dd></div>
            </dl>
          </div>

          <div className="sidebar-section empty-room-panel">
            {roomCounts.decor === 0 && roomCounts.desks === 0 && allEmployees.length === 0 ? (
              <>
                <span className="empty-room-icon" aria-hidden="true">+</span>
                <h3>{t("غرفة فارغة")}</h3>
                <p>{t("لا ديكور ولا نباتات ولا شيء لم تضعه بنفسك. أضف أثاثًا عندما تحتاجه الغرفة.")}</p>
              </>
            ) : (
              <>
                <h3>{t("ديكور وأثاث")}</h3>
                <p>{roomCounts.decor === 1
                  ? t("قطعة أثاث واحدة في الغرفة")
                  : t("{0} قطعة أثاث في الغرفة", { 0: roomCounts.decor })}</p>
              </>
            )}
            <button type="button" className="btn btn-primary" onClick={addFurniture}>
              + {t("إضافة أثاث")}
            </button>
          </div>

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
                  <p>{t("من فيها")}: {occupants.length ? occupants.map(e => e.name).join(', ') : t("لا أحد بعد")}</p>
                  <p>{t("يعمل الآن")}: {working.length ? working.map(e => e.name).join(', ') : '0'}</p>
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
                                fontSize: '0.82rem',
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
                                    <div style={{ fontSize: '0.82rem', color: 'var(--color-text-secondary)', display: '-webkit-box', WebkitLineClamp: 2, WebkitBoxOrient: 'vertical', overflow: 'hidden' }}>
                                      {card.body}
                                    </div>
                                  )}
                                </div>
                              ))}
                              {column.cards.length > 5 && (
                                <div style={{
                                  textAlign: 'center',
                                  padding: '8px',
                                  fontSize: '0.82rem',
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
                        <div style={{ marginTop: '8px', fontSize: '0.82rem', color: 'var(--color-text-secondary)', display: 'flex', gap: '12px', flexWrap: 'wrap' }}>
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
                <button type="button" className="btn-close" onClick={closeDetailPanel} aria-label={t("إغلاق")} title={t("إغلاق")}>×</button>
              </div>
              <div className="detail-content">
                <div className="detail-avatar">
                  <div className="avatar-circle">{getInitials(showDetailPanel.employee.name)}</div>
                </div>
                <div className="detail-info">
                  <div className="detail-name">{showDetailPanel.employee.name}</div>
                  <div className="detail-title">{showDetailPanel.employee.title}</div>
                  {(() => {
                    const emp = allEmployees.find((e) => e.id === showDetailPanel.employee.employee_id)
                    const dept = departments.find((d) => d.id === emp?.department_id)
                    return dept ? <div className="detail-department">{t("القسم")}: {dept.name}</div> : null
                  })()}
                  <div className="detail-status" style={{ color: getPresenceColor(showDetailPanel.employee.status) }}>
                    <span className={`presence-dot ${getPresencePulseClass(showDetailPanel.employee.status)}`}></span>
                    {showDetailPanel.employee.status_text}
                  </div>
                  {showDetailPanel.employee.current_task && (
                    <div className="detail-task">
                      <strong>{t("المهمة الحالية:")}</strong> {showDetailPanel.employee.current_task.title}
                      <br />
                      <small>{t("الحالة:") + ' '}{showDetailPanel.employee.current_task.status}</small>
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
                <span>{selected.type === 'room' ? t("غرفة") : selected.type === 'desk' ? t("مكتب") : selected.type === 'wall' ? t("حائط") : selected.type === 'door' ? t("باب") : selected.type === 'decor' ? t(decorCatalogEntry((selected.item as DecorItem).kind).label) : t("منطقة")}</span>
              </div>
              <div className="property-row">
                <label>{t("العرض:")}</label>
                <div className="stepper">
                  <button type="button" className="btn btn-secondary" aria-label={t("تقليل العرض")} onClick={() => handleResizeChange('width', -1)}>−</button>
                  <input type="number" min={1} aria-label={t("العرض")} value={resizeWidth}
                    onChange={(e) => setResizeWidth(e.target.value)}
                    onBlur={() => applyResize(parseInt(resizeWidth) || selected.item.w, selected.item.h)}
                    onKeyDown={(e) => e.key === 'Enter' && !e.nativeEvent.isComposing && applyResize(parseInt(resizeWidth) || selected.item.w, selected.item.h)} />
                  <button type="button" className="btn btn-secondary" aria-label={t("زيادة العرض")} onClick={() => handleResizeChange('width', 1)}>+</button>
                </div>
              </div>
              <div className="property-row">
                <label>{t("العمق:")}</label>
                <div className="stepper">
                  <button type="button" className="btn btn-secondary" aria-label={t("تقليل العمق")} onClick={() => handleResizeChange('height', -1)}>−</button>
                  <input type="number" min={1} aria-label={t("العمق")} value={resizeHeight}
                    onChange={(e) => setResizeHeight(e.target.value)}
                    onBlur={() => applyResize(selected.item.w, parseInt(resizeHeight) || selected.item.h)}
                    onKeyDown={(e) => e.key === 'Enter' && !e.nativeEvent.isComposing && applyResize(selected.item.w, parseInt(resizeHeight) || selected.item.h)} />
                  <button type="button" className="btn btn-secondary" aria-label={t("زيادة العمق")} onClick={() => handleResizeChange('height', 1)}>+</button>
                </div>
              </div>
            </div>
          )}
        </div>
      </div>
      <div className="office-toolbar">
          <div className="toolbar-group" role="toolbar" aria-label={t("أدوات البناء")}>
            <button type="button" className={`btn office-tool ${tool === 'select' ? 'btn-primary office-tool-active' : 'btn-secondary'}`}
              data-tool="select" aria-pressed={tool === 'select'} onClick={cancelTool}>
              <span aria-hidden="true">↖</span> {t("تحديد")}
            </button>
            <button type="button" className="btn btn-secondary" onClick={handleUndo}
              disabled={history.length === 0} title="Ctrl+Z">
              <span aria-hidden="true">↩</span> {t("تراجع")}
            </button>
            <button type="button" className="btn btn-secondary" onClick={rotateSelected}
              disabled={!selectedItem} title="R">
              <span aria-hidden="true">⟳</span> {t("تدوير")}
            </button>
            <button type="button" className="btn btn-danger" onClick={handleDeleteSelected}
              disabled={!selectedItem} title="Delete">
              {t("حذف المحدد")}
            </button>
          </div>
          <div className="toolbar-group office-size-controls" data-testid="office-size-controls">
            <span className="office-tools-label">{t("حجم المكتب")}</span>
            {layoutData && (
              <span className="office-size-current" data-testid="office-size-current">
                {officeSizeOf(layoutData).width}×{officeSizeOf(layoutData).depth}
              </span>
            )}
            {OFFICE_SIZE_PRESETS.map((preset) => {
              const current = layoutData ? officeSizeOf(layoutData) : null
              const active = !!current && current.width === preset.width && current.depth === preset.depth
              return (
                <button
                  key={preset.label}
                  type="button"
                  data-office-preset={`${preset.width}x${preset.depth}`}
                  className={`btn office-tool ${active ? 'btn-primary office-tool-active' : 'btn-secondary'}`}
                  aria-pressed={active}
                  onClick={() => resizeOffice(preset.width, preset.depth)}
                >
                  {t(preset.label)} {preset.width}×{preset.depth}
                </button>
              )
            })}
            <label className="office-size-custom">
              {t("العرض")}
              <input type="number" min={OFFICE_MIN_WIDTH} max={OFFICE_MAX_WIDTH}
                aria-label={t("عرض المكتب")} data-testid="office-custom-width"
                value={customWidth}
                placeholder={layoutData ? String(officeSizeOf(layoutData).width) : ''}
                onChange={(e) => setCustomWidth(e.target.value)} />
            </label>
            <label className="office-size-custom">
              {t("العمق")}
              <input type="number" min={OFFICE_MIN_DEPTH} max={OFFICE_MAX_DEPTH}
                aria-label={t("عمق المكتب")} data-testid="office-custom-depth"
                value={customDepth}
                placeholder={layoutData ? String(officeSizeOf(layoutData).depth) : ''}
                onChange={(e) => setCustomDepth(e.target.value)} />
            </label>
            <button type="button" className="btn btn-secondary" data-testid="office-custom-apply"
              disabled={!layoutData || (!customWidth && !customDepth)}
              onClick={() => layoutData && resizeOffice(
                customWidth ? Number(customWidth) : officeSizeOf(layoutData).width,
                customDepth ? Number(customDepth) : officeSizeOf(layoutData).depth)}>
              {t("تطبيق الحجم")}
            </button>
          </div>
          <div className="office-build-hint" role="status" aria-live="polite" data-testid="build-hint">
            {tool === 'select'
                ? t("اسحب المكاتب والحوائط والأبواب والديكور لتحريكها. R للتدوير، Delete للحذف، Ctrl+Z للتراجع.")
                : tool === 'addDecor'
                  ? t("اضغط في أي مكان فاضي لوضع القطعة. تقدر تحركها وتدوّرها وتحذفها بعد كده.")
                  : tool === 'addWall' || tool === 'addWallH' || tool === 'addDoor'
                    ? t("الحوائط والأبواب تلتصق بنهايات الحوائط القريبة وتتصل بها بدون فجوات. اسحب طرف الحائط المحدد لتطويله أو تقصيره.")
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
            {selected && (selected.type === 'room' || selected.type === 'desk' || selected.type === 'zone') && (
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
                      onKeyDown={(e) => e.key === 'Enter' && !e.nativeEvent.isComposing && handleRenameConfirm()}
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

    </div>
  )
}
