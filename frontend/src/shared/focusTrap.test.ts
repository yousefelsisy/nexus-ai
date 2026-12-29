import { afterEach, describe, expect, it } from 'vitest'
import { trapTabInModal } from './focusTrap'

function tab(shiftKey = false): KeyboardEvent {
  const event = new KeyboardEvent('keydown', { key: 'Tab', shiftKey, cancelable: true })
  trapTabInModal(event)
  return event
}

afterEach(() => {
  document.body.innerHTML = ''
})

describe('trapTabInModal (real-use sweep 2026-12-29 08:54)', () => {
  it('wraps Tab from the last control back to the first', () => {
    document.body.innerHTML = `
      <button id="behind">Behind</button>
      <div role="dialog" aria-modal="true">
        <input id="a" /><button id="b">Save</button>
      </div>`
    document.getElementById('b')!.focus()
    const event = tab()
    expect(event.defaultPrevented).toBe(true)
    expect(document.activeElement?.id).toBe('a')
  })

  it('wraps Shift+Tab from the first control to the last', () => {
    document.body.innerHTML = `
      <div role="dialog" aria-modal="true">
        <input id="a" /><button id="b">Save</button>
      </div>`
    document.getElementById('a')!.focus()
    const event = tab(true)
    expect(event.defaultPrevented).toBe(true)
    expect(document.activeElement?.id).toBe('b')
  })

  it('pulls focus back inside when it has escaped the dialog', () => {
    document.body.innerHTML = `
      <button id="behind">Behind</button>
      <div role="dialog" aria-modal="true">
        <input id="a" /><button id="b">Save</button>
      </div>`
    document.getElementById('behind')!.focus()
    const event = tab()
    expect(event.defaultPrevented).toBe(true)
    expect(document.activeElement?.id).toBe('a')
  })

  it('leaves Tab alone with no modal open and mid-dialog', () => {
    document.body.innerHTML = `<button id="x">X</button>`
    document.getElementById('x')!.focus()
    expect(tab().defaultPrevented).toBe(false)
    document.body.innerHTML = `
      <div role="dialog" aria-modal="true">
        <input id="a" /><input id="b" /><button id="c">Save</button>
      </div>`
    document.getElementById('b')!.focus()
    expect(tab().defaultPrevented).toBe(false)
  })
})
