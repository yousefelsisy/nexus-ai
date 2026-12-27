import { describe, it, expect } from 'vitest'
import { classifyViewport } from './viewport'
import { pickInitialCompany } from './selectedCompany'

const touch = { coarsePointer: true, hoverNone: true }
const mouse = { coarsePointer: false, hoverNone: false }

describe('classifyViewport', () => {
  it('tablet portrait (iPad 820x1180, Galaxy Tab 800x1280) is not phone/rail', () => {
    expect(classifyViewport({ width: 820, height: 1180, ...touch })).toBe('tablet-portrait')
    expect(classifyViewport({ width: 800, height: 1280, ...touch })).toBe('tablet-portrait')
    expect(classifyViewport({ width: 768, height: 1024, ...touch })).toBe('tablet-portrait')
  })

  it('tablet landscape incl. large touch tablets', () => {
    expect(classifyViewport({ width: 1180, height: 820, ...touch })).toBe('tablet-landscape')
    expect(classifyViewport({ width: 1366, height: 1024, ...touch })).toBe('tablet-landscape')
    // Same geometry with a mouse is a desktop window.
    expect(classifyViewport({ width: 1366, height: 1024, ...mouse })).toBe('desktop')
  })

  it('phones in both orientations', () => {
    expect(classifyViewport({ width: 390, height: 844, ...touch })).toBe('phone')
    expect(classifyViewport({ width: 844, height: 390, ...touch })).toBe('phone')
  })

  it('desktop and narrow desktop windows', () => {
    expect(classifyViewport({ width: 1600, height: 900, ...mouse })).toBe('desktop')
    expect(classifyViewport({ width: 1024, height: 768, ...mouse })).toBe('tablet-landscape')
    expect(classifyViewport({ width: 900, height: 1200, ...mouse })).toBe('tablet-portrait')
  })
})

describe('pickInitialCompany', () => {
  const companies = [
    { id: 'archived-1', status: 'archived' },
    { id: 'active-1', status: 'active' },
    { id: 'active-2', status: 'active' },
  ]
  it('existing company is selected on login without recreating', () => {
    expect(pickInitialCompany(companies, null)).toBe('active-1')
  })
  it('remembered active company wins', () => {
    expect(pickInitialCompany(companies, 'active-2')).toBe('active-2')
  })
  it('archived or foreign remembered id falls back to first active', () => {
    expect(pickInitialCompany(companies, 'archived-1')).toBe('active-1')
    expect(pickInitialCompany(companies, 'someone-elses')).toBe('active-1')
  })
  it('null only when no active company exists', () => {
    expect(pickInitialCompany([{ id: 'a', status: 'archived' }], 'a')).toBeNull()
    expect(pickInitialCompany([], null)).toBeNull()
  })
})
