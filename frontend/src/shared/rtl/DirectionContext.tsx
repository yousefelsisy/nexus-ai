import { createContext, useContext, useState, useEffect, type ReactNode } from 'react'

export type Direction = 'ltr' | 'rtl'

export interface DirectionContextType {
  direction: Direction
  toggleDirection: () => void
  setDirection: (dir: Direction) => void
}

export const DirectionContext = createContext<DirectionContextType | null>(null)

interface DirectionProviderProps {
  children: ReactNode
  defaultDirection?: Direction
}

export function DirectionProvider({
  children,
  defaultDirection = 'rtl',
}: DirectionProviderProps) {
  const [direction, setDirectionState] = useState<Direction>(defaultDirection)

  useEffect(() => {
    // Set html attribute for global direction
    document.documentElement.dir = direction
  }, [direction])

  const toggleDirection = () => {
    setDirectionState((prev) => (prev === 'ltr' ? 'rtl' : 'ltr'))
  }

  const setDirection = (dir: Direction) => {
    setDirectionState(dir)
  }

  return (
    <DirectionContext.Provider value={{ direction, toggleDirection, setDirection }}>
      {children}
    </DirectionContext.Provider>
  )
}

export function useDirectionContext(): DirectionContextType {
  const context = useContext(DirectionContext)
  if (!context) {
    throw new Error('useDirectionContext must be used within DirectionProvider')
  }
  return context
}