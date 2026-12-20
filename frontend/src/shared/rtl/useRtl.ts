import { useContext } from 'react'
import { DirectionContext, type DirectionContextType } from './DirectionContext'

export function useDirection(): DirectionContextType['direction'] {
  const context = useContext(DirectionContext)
  if (!context) {
    throw new Error('useDirection must be used within DirectionProvider')
  }
  return context.direction
}

export function useIsRtl(): boolean {
  return useDirection() === 'rtl'
}