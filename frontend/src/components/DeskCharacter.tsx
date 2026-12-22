import { useMemo } from 'react'

interface DeskCharacterProps {
  status: 'working' | 'waiting_approval' | 'waiting_input' | 'blocked' | 'idle' | 'paused'
  statusText: string
  name: string
  employeeId: string
  deskWidth: number
  deskHeight: number
  x?: number
  y?: number
}

const STATUS_COLORS: Record<string, string> = {
  working: '#22c55e',
  waiting_approval: '#f59e0b',
  waiting_input: '#3b82f6',
  blocked: '#ef4444',
  paused: '#64748b',
  idle: '#9ca3af',
}

const SHIRT_COLORS = [
  '#1e3a8a', '#1e40af', '#2563eb', '#3b82f6', '#60a5fa',
  '#7c3aed', '#8b5cf6', '#a855f7', '#c084fc', '#d946ef',
  '#e11d48', '#f43f5e', '#fb7185', '#fdba74', '#fb923c',
  '#059669', '#10b981', '#34d399', '#6ee7b7', '#0d9488',
]

function hashString(str: string): number {
  let hash = 0
  for (let i = 0; i < str.length; i++) {
    hash = ((hash << 5) - hash) + str.charCodeAt(i)
    hash |= 0
  }
  return Math.abs(hash)
}

function getShirtColor(employeeId: string): string {
  return SHIRT_COLORS[hashString(employeeId) % SHIRT_COLORS.length]
}

function getSkinColor(employeeId: string): string {
  const skinTones = ['#fcd5b5', '#e8b4a0', '#d8a48c', '#c68e73', '#b07d62', '#8d5524']
  return skinTones[hashString(employeeId + 'skin') % skinTones.length]
}

function getHairColor(employeeId: string): string {
  const hairColors = ['#1c1c1c', '#2d1b0e', '#4a301a', '#6b4423', '#8b5e3c', '#a67c52', '#c5a880', '#e8d5b7']
  return hairColors[hashString(employeeId + 'hair') % hairColors.length]
}

export function DeskCharacter(props: DeskCharacterProps) {
  const { status, statusText, name, employeeId, deskWidth, deskHeight } = props
  const prefersReducedMotion = useMemo(
    () => typeof window !== 'undefined' && window.matchMedia('(prefers-reduced-motion: reduce)').matches,
    []
  )

  const shirtColor = useMemo(() => getShirtColor(employeeId), [employeeId])
  const skinColor = useMemo(() => getSkinColor(employeeId), [employeeId])
  const hairColor = useMemo(() => getHairColor(employeeId), [employeeId])
  const statusColor = useMemo(() => STATUS_COLORS[status] || STATUS_COLORS.idle, [status])

  const baseX = (props.x ?? 0) + deskWidth / 2
  const baseY = (props.y ?? 0) + deskHeight - 14

  const isWorking = status === 'working'
  const isWaiting = status === 'waiting_approval'
  const isBlocked = status === 'blocked'
  const isIdle = status === 'idle' || status === 'paused'

  const armAnimDuration = prefersReducedMotion ? '0s' : isWorking ? '0.6s' : '3s'
  const bobAnimDuration = prefersReducedMotion ? '0s' : isWorking ? '0.4s' : '4s'
  const pulseAnimDuration = prefersReducedMotion ? '0s' : '1.5s'

  const styles = useMemo(() => ({
    container: {
      transformOrigin: `${baseX}px ${baseY}px`,
      animation: prefersReducedMotion ? 'none' : isWorking || isIdle ? `character-bob ${bobAnimDuration} ease-in-out infinite` : 'none',
    } as React.CSSProperties,
    leftArm: {
      transformOrigin: `${baseX - 16}px ${baseY - 32}px`,
      animation: prefersReducedMotion ? 'none' : isWorking ? `arm-type ${armAnimDuration} ease-in-out infinite` : 'none',
    } as React.CSSProperties,
    rightArm: {
      transformOrigin: `${baseX + 16}px ${baseY - 32}px`,
      animation: prefersReducedMotion ? 'none' : isWorking ? `arm-type ${armAnimDuration} ease-in-out infinite reverse` : 'none',
    } as React.CSSProperties,
    raisedHand: {
      transformOrigin: `${baseX + 16}px ${baseY - 32}px`,
      animation: prefersReducedMotion ? 'none' : isWaiting ? `hand-raise ${pulseAnimDuration} ease-in-out infinite` : 'none',
      opacity: isWaiting ? 1 : 0,
    } as React.CSSProperties,
    pulseRing: {
      animation: prefersReducedMotion ? 'none' : isWaiting ? `pulse-ring ${pulseAnimDuration} ease-out infinite` : 'none',
      opacity: isWaiting ? 1 : 0,
    } as React.CSSProperties,
    body: {
      filter: isBlocked ? 'grayscale(1)' : 'none',
      opacity: isBlocked ? 0.6 : 1,
    } as React.CSSProperties,
  }), [prefersReducedMotion, isWorking, isWaiting, isBlocked, isIdle, baseX, baseY, bobAnimDuration, armAnimDuration, pulseAnimDuration])

  return (
    <g transform={`translate(${baseX} ${baseY}) scale(0.62) translate(${-baseX} ${-baseY})`}>
    <g className="desk-character" style={styles.container}>
      <defs>
        <style>{`
          @keyframes character-bob {
            0%, 100% { transform: translateY(0); }
            50% { transform: translateY(-2px); }
          }
          @keyframes arm-type {
            0%, 100% { transform: rotate(0deg); }
            50% { transform: rotate(-25deg); }
          }
          @keyframes hand-raise {
            0%, 100% { transform: rotate(-15deg); }
            50% { transform: rotate(-35deg); }
          }
          @keyframes pulse-ring {
            0% { r: 14; opacity: 0.4; }
            100% { r: 24; opacity: 0; }
          }
        `}</style>
      </defs>

      {/* Pulse ring for waiting_approval */}
      {isWaiting && (
        <circle
          cx={baseX + 22}
          cy={baseY - 42}
          r={14}
          fill="none"
          stroke={statusColor}
          strokeWidth={2}
          style={styles.pulseRing}
        />
      )}

      {/* Chair back (behind character) */}
      <path
        d={`
          M ${baseX - 18} ${baseY + 8}
          L ${baseX - 18} ${baseY - 40}
          Q ${baseX - 18} ${baseY - 44} ${baseX - 14} ${baseY - 44}
          L ${baseX + 14} ${baseY - 44}
          Q ${baseX + 18} ${baseY - 44} ${baseX + 18} ${baseY - 40}
          L ${baseX + 18} ${baseY + 8}
        `}
        fill="#3d3d3d"
        stroke="#2a2a2a"
        strokeWidth={1}
      />

      {/* Chair seat */}
      <rect
        x={baseX - 20}
        y={baseY + 8}
        width={40}
        height={6}
        fill="#3d3d3d"
        stroke="#2a2a2a"
        strokeWidth={1}
      />

      {/* Legs (sitting position) */}
      <rect
        x={baseX - 14}
        y={baseY + 14}
        width={10}
        height={18}
        fill={shirtColor}
        stroke="#1a2a5e"
        strokeWidth={0.5}
        rx={2}
      />
      <rect
        x={baseX + 4}
        y={baseY + 14}
        width={10}
        height={18}
        fill={shirtColor}
        stroke="#1a2a5e"
        strokeWidth={0.5}
        rx={2}
      />

      {/* Shoes */}
      <ellipse
        cx={baseX - 9}
        cy={baseY + 33}
        rx={6}
        ry={3}
        fill="#1a1a2e"
      />
      <ellipse
        cx={baseX + 9}
        cy={baseY + 33}
        rx={6}
        ry={3}
        fill="#1a1a2e"
      />

      {/* Torso */}
      <path
        d={`
          M ${baseX - 14} ${baseY + 8}
          L ${baseX - 16} ${baseY - 28}
          Q ${baseX - 16} ${baseY - 32} ${baseX - 12} ${baseY - 32}
          L ${baseX + 12} ${baseY - 32}
          Q ${baseX + 16} ${baseY - 32} ${baseX + 16} ${baseY - 28}
          L ${baseX + 14} ${baseY + 8}
          Z
        `}
        fill={shirtColor}
        stroke="#1a2a5e"
        strokeWidth={0.5}
        style={styles.body}
      />

      {/* Shirt details - collar */}
      <path
        d={`
          M ${baseX - 8} ${baseY - 24}
          Q ${baseX} ${baseY - 28} ${baseX + 8} ${baseY - 24}
          L ${baseX + 6} ${baseY - 22}
          Q ${baseX} ${baseY - 25} ${baseX - 6} ${baseY - 22}
          Z
        `}
        fill="#1a2a5e"
        opacity={0.3}
        style={styles.body}
      />

      {/* Left arm (always visible) */}
      <g style={styles.leftArm}>
        <path
          d={`
            M ${baseX - 16} ${baseY - 28}
            Q ${baseX - 24} ${baseY - 24} ${baseX - 26} ${baseY - 12}
            Q ${baseX - 28} ${baseY - 2} ${baseX - 22} ${baseY + 2}
          `}
          fill="none"
          stroke={skinColor}
          strokeWidth={10}
          strokeLinecap="round"
        />
        {/* Hand */}
        <circle
          cx={baseX - 22}
          cy={baseY + 2}
          r={5}
          fill={skinColor}
        />
      </g>

      {/* Right arm - typing or raised hand */}
      <g style={styles.rightArm}>
        <path
          d={`
            M ${baseX + 16} ${baseY - 28}
            Q ${baseX + 24} ${baseY - 24} ${baseX + 26} ${baseY - 12}
            Q ${baseX + 28} ${baseY - 2} ${baseX + 22} ${baseY + 2}
          `}
          fill="none"
          stroke={skinColor}
          strokeWidth={10}
          strokeLinecap="round"
        />
        <circle
          cx={baseX + 22}
          cy={baseY + 2}
          r={5}
          fill={skinColor}
        />
      </g>

      {/* Raised hand for waiting_approval (overlay) */}
      {isWaiting && (
        <g style={styles.raisedHand}>
          <path
            d={`
              M ${baseX + 16} ${baseY - 28}
              Q ${baseX + 18} ${baseY - 42} ${baseX + 12} ${baseY - 50}
              Q ${baseX + 6} ${baseY - 56} ${baseX + 2} ${baseY - 52}
            `}
            fill="none"
            stroke={skinColor}
            strokeWidth={10}
            strokeLinecap="round"
          />
          <circle
            cx={baseX + 2}
            cy={baseY - 52}
            r={5}
            fill={skinColor}
          />
        </g>
      )}

      {/* Head */}
      <circle
        cx={baseX}
        cy={baseY - 42}
        r={14}
        fill={skinColor}
        stroke="#d4a58c"
        strokeWidth={0.5}
        style={styles.body}
      />

      {/* Hair */}
      <path
        d={`
          M ${baseX - 14} ${baseY - 42}
          Q ${baseX - 16} ${baseY - 48} ${baseX} ${baseY - 56}
          Q ${baseX + 16} ${baseY - 48} ${baseX + 14} ${baseY - 42}
          Q ${baseX + 12} ${baseY - 40} ${baseX} ${baseY - 38}
          Q ${baseX - 12} ${baseY - 40} ${baseX - 14} ${baseY - 42}
        `}
        fill={hairColor}
        style={styles.body}
      />

      {/* Face - eyes */}
      {!isBlocked && (
        <>
          <circle cx={baseX - 5} cy={baseY - 44} r={1.5} fill="#1a1a2e" />
          <circle cx={baseX + 5} cy={baseY - 44} r={1.5} fill="#1a1a2e" />
        </>
      )}
      {isBlocked && (
        <>
          <line x1={baseX - 7} y1={baseY - 46} x2={baseX - 3} y2={baseY - 42} stroke="#1a1a2e" strokeWidth={1.5} strokeLinecap="round" />
          <line x1={baseX - 3} y1={baseY - 46} x2={baseX - 7} y2={baseY - 42} stroke="#1a1a2e" strokeWidth={1.5} strokeLinecap="round" />
          <line x1={baseX + 3} y1={baseY - 46} x2={baseX + 7} y2={baseY - 42} stroke="#1a1a2e" strokeWidth={1.5} strokeLinecap="round" />
          <line x1={baseX + 7} y1={baseY - 46} x2={baseX + 3} y2={baseY - 42} stroke="#1a1a2e" strokeWidth={1.5} strokeLinecap="round" />
        </>
      )}

      {/* Mouth */}
      {isWorking && (
        <ellipse cx={baseX} cy={baseY - 38} rx={2} ry={1} fill="#1a1a2e" />
      )}
      {isIdle && (
        <line x1={baseX - 3} y1={baseY - 38} x2={baseX + 3} y2={baseY - 38} stroke="#1a1a2e" strokeWidth={1.5} strokeLinecap="round" />
      )}
      {isWaiting && (
        <ellipse cx={baseX} cy={baseY - 38} rx={1.5} ry={2} fill="#1a1a2e" />
      )}
      {isBlocked && (
        <path d={`M ${baseX - 4} ${baseY - 37} Q ${baseX} ${baseY - 35} ${baseX + 4} ${baseY - 37}`} fill="none" stroke="#1a1a2e" strokeWidth={1.5} strokeLinecap="round" />
      )}

      {/* Status indicator dot */}
      <circle
        cx={baseX + 18}
        cy={baseY - 50}
        r={5}
        fill={statusColor}
        className={
          status === 'working' ? 'presence-pulse-green' :
          status === 'waiting_approval' ? 'presence-pulse-amber' :
          status === 'blocked' ? 'presence-pulse-red' : ''
        }
      />
    </g>
    </g>
  )
}