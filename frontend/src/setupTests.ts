// Test setup file for Vitest
import '@testing-library/jest-dom/vitest'

// Mock ResizeObserver for components that use it
globalThis.ResizeObserver = class {
  observe() {
    return null
  }
  unobserve() {
    return null
  }
  disconnect() {
    return null
  }
}

// Mock matchMedia for components that use prefers-reduced-motion
globalThis.matchMedia = globalThis.matchMedia || function (query: string) {
  return {
    matches: false,
    media: query,
    onchange: null,
    addListener: () => {},
    removeListener: () => {},
    addEventListener: () => {},
    removeEventListener: () => {},
    dispatchEvent: () => false,
  }
}