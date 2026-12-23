import { useMemo } from 'react'
import { characterPalette } from './officeHelpers'

interface DeskCharacterProps {
  status: 'working' | 'waiting_approval' | 'waiting_input' | 'blocked' | 'idle' | 'paused'
  statusText: string
  name: string
  employeeId: string
  deskWidth: number
  deskHeight: number
  x?: number
  y?: number
  /** seated at desk (default), standing at a zone, or mid-stride walking */
  mode?: 'seated' | 'standing' | 'walking'
  /** stride phase in radians while walking (drives leg/arm swing) */
  walkPhase?: number
  /** flip horizontally when walking toward -x */
  facingLeft?: boolean
  /** explicit centre-x / feet-y in SVG units (walking/standing placement) */
  cx?: number
  feetY?: number
}

const STATUS_COLORS: Record<string, string> = {
  working: '#22c55e',
  waiting_approval: '#f59e0b',
  waiting_input: '#3b82f6',
  blocked: '#ef4444',
  paused: '#64748b',
  idle: '#9ca3af',
}

/**
 * Procedural 2D employee: deterministic skin/hair/shirt/pants/shoes and
 * hair style per employee id, seated typing pose, or standing/walking
 * with procedural leg + arm swing. No external assets.
 */
export function DeskCharacter(props: DeskCharacterProps) {
  const { status, employeeId } = props
  const mode = props.mode ?? 'seated'
  const seated = mode === 'seated'
  const walking = mode === 'walking'
  const pal = useMemo(() => characterPalette(employeeId), [employeeId])
  const reduced = useMemo(
    () => typeof window !== 'undefined' && window.matchMedia('(prefers-reduced-motion: reduce)').matches,
    [],
  )
  const statusColor = STATUS_COLORS[status] || STATUS_COLORS.idle
  const cx = props.cx ?? (props.x ?? 0) + props.deskWidth / 2
  const feetY = props.feetY ?? (props.y ?? 0) + props.deskHeight + 20
  const phase = walking && !reduced ? (props.walkPhase ?? 0) : 0
  const swing = Math.sin(phase) * 26
  const bob = walking && !reduced ? Math.abs(Math.cos(phase)) * -2.2 : 0
  const flip = props.facingLeft ? -1 : 1

  const hipY = seated ? -34 : -46
  const shoulderY = seated ? -60 : -72
  const headCY = seated ? -74 : -86
  const isWorking = status === 'working'
  const isWaiting = status === 'waiting_approval'
  const isBlocked = status === 'blocked'

  const arm = (side: 1 | -1) => {
    const sx = side * 13
    // Walking: arms swing opposite the same-side leg. Typing: forearms
    // reach forward to the keyboard. Waiting: right hand raised.
    const rot = walking ? -side * swing * 0.8 : 0
    const raised = seated && isWaiting && side === 1
    const handX = raised ? side * 20 : seated ? side * 9 : side * 16
    const handY = raised ? shoulderY - 24 : seated ? hipY - 4 : hipY + 2
    const elbowX = raised ? side * 19 : seated ? side * 17 : side * 16
    const elbowY = raised ? shoulderY - 10 : (shoulderY + handY) / 2 + 3
    return (
      <g key={`arm${side}`} transform={`rotate(${rot} ${sx} ${shoulderY})`}
        className={seated && isWorking && !reduced ? 'office-arm-type' : undefined}
        style={seated && isWorking && !reduced
          ? { transformOrigin: `${sx}px ${shoulderY}px`, animationDelay: side === 1 ? '0.18s' : '0s' }
          : undefined}>
        <path d={`M ${sx} ${shoulderY} Q ${elbowX} ${elbowY} ${handX} ${handY}`}
          fill="none" stroke={pal.shirt} strokeWidth={8.5} strokeLinecap="round" />
        <path d={`M ${elbowX} ${elbowY} Q ${(elbowX + handX) / 2} ${(elbowY + handY) / 2} ${handX} ${handY}`}
          fill="none" stroke={pal.skin} strokeWidth={6} strokeLinecap="round" />
        <circle cx={handX} cy={handY} r={3.6} fill={pal.skin} />
      </g>
    )
  }

  const leg = (side: 1 | -1) => {
    if (seated) {
      // Bent seated leg: thigh forward, shin down, shoe on the floor.
      return (
        <g key={`leg${side}`}>
          <path d={`M ${side * 7} ${hipY} L ${side * 10} ${hipY + 13} L ${side * 10} -4`}
            fill="none" stroke={pal.pants} strokeWidth={9} strokeLinecap="round" strokeLinejoin="round" />
          <ellipse cx={side * 10} cy={-2} rx={6.5} ry={3} fill={pal.shoes} />
          <ellipse cx={side * 10} cy={-0.6} rx={6.5} ry={1.4} fill="#ffffff" opacity={0.75} />
        </g>
      )
    }
    const rot = walking ? side * swing : side * 3
    return (
      <g key={`leg${side}`} transform={`rotate(${rot} ${side * 6} ${hipY})`}>
        <path d={`M ${side * 6} ${hipY} L ${side * 7} -4`} fill="none"
          stroke={pal.pants} strokeWidth={9.5} strokeLinecap="round" />
        <ellipse cx={side * 7 + 1.5} cy={-2} rx={7} ry={3.2} fill={pal.shoes} />
        <ellipse cx={side * 7 + 1.5} cy={-0.5} rx={7} ry={1.5} fill="#ffffff" opacity={0.75} />
      </g>
    )
  }

  const hair = () => {
    const top = headCY - 11
    switch (pal.hairStyle) {
      case 1: // long hair down both sides
        return <path d={`M -12 ${headCY + 14} L -12 ${headCY - 4} Q -12 ${top - 2} 0 ${top - 2} Q 12 ${top - 2} 12 ${headCY - 4} L 12 ${headCY + 14} L 7 ${headCY + 14} L 7 ${headCY - 3} Q 0 ${headCY - 8} -7 ${headCY - 3} L -7 ${headCY + 14} Z`} fill={pal.hair} />
      case 2: // bun
        return (<>
          <circle cx={0} cy={top - 3} r={5} fill={pal.hair} />
          <path d={`M -11 ${headCY - 1} Q -11 ${top - 1} 0 ${top - 1} Q 11 ${top - 1} 11 ${headCY - 1} Q 5 ${headCY - 6} 0 ${headCY - 5} Q -5 ${headCY - 6} -11 ${headCY - 1} Z`} fill={pal.hair} />
        </>)
      case 3: // short crop + beard
        return (<>
          <path d={`M -11 ${headCY - 3} Q -10 ${top - 1} 0 ${top - 1} Q 10 ${top - 1} 11 ${headCY - 3} Q 0 ${headCY - 7} -11 ${headCY - 3} Z`} fill={pal.hair} />
          <path d={`M -8 ${headCY + 4} Q 0 ${headCY + 15} 8 ${headCY + 4} Q 6 ${headCY + 11} 0 ${headCY + 11} Q -6 ${headCY + 11} -8 ${headCY + 4} Z`} fill={pal.hair} opacity={0.9} />
        </>)
      default: // swept cap
        return <path d={`M -11.5 ${headCY} Q -12 ${top - 2} 1 ${top - 2} Q 12 ${top - 1} 11.5 ${headCY - 1} Q 6 ${headCY - 7} -2 ${headCY - 5} Q -8 ${headCY - 4} -11.5 ${headCY} Z`} fill={pal.hair} />
    }
  }

  return (
    <g className="desk-character" data-mode={mode}
      transform={`translate(${cx} ${feetY + bob}) scale(${0.68 * flip} 0.68)`}
      opacity={isBlocked ? 0.75 : 1}>
      <ellipse cx={0} cy={1} rx={17} ry={4} fill="#7c5a36" opacity={0.22} />
      {seated && (
        <g aria-hidden="true">
          <rect x={-17} y={headCY - 8} width={34} height={52} rx={11} fill="#334155" />
          <rect x={-13} y={headCY - 4} width={26} height={44} rx={9} fill="#475569" />
          <rect x={-21} y={hipY - 12} width={6} height={16} rx={3} fill="#1f2937" />
          <rect x={15} y={hipY - 12} width={6} height={16} rx={3} fill="#1f2937" />
          <rect x={-16} y={hipY + 1} width={32} height={7} rx={3.5} fill="#1f2937" />
          <rect x={-2} y={hipY + 8} width={4} height={16} fill="#64748b" />
          <ellipse cx={0} cy={hipY + 26} rx={15} ry={3.5} fill="#334155" />
        </g>
      )}
      {leg(-1)}{leg(1)}
      {/* torso with collar + buttons */}
      <path d={`M -13 ${hipY + 4} L -14 ${shoulderY + 4} Q -14 ${shoulderY - 3} -7 ${shoulderY - 4}
        L 7 ${shoulderY - 4} Q 14 ${shoulderY - 3} 14 ${shoulderY + 4} L 13 ${hipY + 4} Q 0 ${hipY + 8} -13 ${hipY + 4} Z`}
        fill={pal.shirt} />
      <path d={`M -6 ${shoulderY - 3} L 0 ${shoulderY + 4} L 6 ${shoulderY - 3} L 3 ${shoulderY - 5} L -3 ${shoulderY - 5} Z`}
        fill="#ffffff" opacity={0.85} />
      <circle cx={0} cy={shoulderY + 11} r={1.3} fill="#ffffff" opacity={0.7} />
      <circle cx={0} cy={shoulderY + 18} r={1.3} fill="#ffffff" opacity={0.7} />
      {arm(-1)}{arm(1)}
      {/* neck, ears, head, face */}
      <rect x={-3.5} y={headCY + 8} width={7} height={8} rx={3} fill={pal.skin} />
      <circle cx={-11} cy={headCY + 1} r={3} fill={pal.skin} />
      <circle cx={11} cy={headCY + 1} r={3} fill={pal.skin} />
      <ellipse cx={0} cy={headCY} rx={11} ry={12} fill={pal.skin} />
      {hair()}
      <path d={`M -7 ${headCY - 2.5} Q -4.5 ${headCY - 4} -2 ${headCY - 2.5}`} fill="none" stroke={pal.hair} strokeWidth={1.4} strokeLinecap="round" />
      <path d={`M 2 ${headCY - 2.5} Q 4.5 ${headCY - 4} 7 ${headCY - 2.5}`} fill="none" stroke={pal.hair} strokeWidth={1.4} strokeLinecap="round" />
      {isBlocked ? (
        <path d={`M -6.5 ${headCY + 1} l 4 0 M 2.5 ${headCY + 1} l 4 0`} stroke="#1f2937" strokeWidth={1.6} strokeLinecap="round" />
      ) : (<>
        <circle cx={-4.5} cy={headCY + 1} r={1.7} fill="#1f2937" />
        <circle cx={4.5} cy={headCY + 1} r={1.7} fill="#1f2937" />
        <circle cx={-3.9} cy={headCY + 0.4} r={0.55} fill="#ffffff" />
        <circle cx={5.1} cy={headCY + 0.4} r={0.55} fill="#ffffff" />
      </>)}
      {pal.hairStyle === 2 && (
        <g fill="none" stroke="#1f2937" strokeWidth={1.3}>
          <circle cx={-4.5} cy={headCY + 1} r={3.6} /><circle cx={4.5} cy={headCY + 1} r={3.6} />
          <path d={`M -0.9 ${headCY + 1} L 0.9 ${headCY + 1}`} />
        </g>
      )}
      <path d={`M 0 ${headCY + 2} Q 1.2 ${headCY + 5} 0 ${headCY + 6}`} fill="none" stroke="#00000033" strokeWidth={1.2} strokeLinecap="round" />
      <ellipse cx={-7.5} cy={headCY + 5.5} rx={2.4} ry={1.4} fill="#f9a8d4" opacity={0.45} />
      <ellipse cx={7.5} cy={headCY + 5.5} rx={2.4} ry={1.4} fill="#f9a8d4" opacity={0.45} />
      {isBlocked
        ? <path d={`M -3.5 ${headCY + 9} Q 0 ${headCY + 6.5} 3.5 ${headCY + 9}`} fill="none" stroke="#7f1d1d" strokeWidth={1.5} strokeLinecap="round" />
        : <path d={`M -3.5 ${headCY + 7.5} Q 0 ${headCY + 10.5} 3.5 ${headCY + 7.5}`} fill="none" stroke="#9a3412" strokeWidth={1.5} strokeLinecap="round" />}
      {/* presence dot */}
      <circle cx={15} cy={headCY - 9} r={4.6} fill={statusColor} stroke="#ffffff" strokeWidth={1.6}
        className={status === 'working' ? 'presence-pulse-green' : status === 'waiting_approval' ? 'presence-pulse-amber' : status === 'blocked' ? 'presence-pulse-red' : ''} />
      <title>{props.name}{props.statusText ? ` — ${props.statusText}` : ''}</title>
    </g>
  )
}
