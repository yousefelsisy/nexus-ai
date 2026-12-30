import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'

// Regression (sweep 2026-12-28): `will-change: transform` on
// .page-transition permanently makes it a containing block for
// position:fixed descendants, so modal overlays rendered inside a
// section (e.g. the task plan preview) were confined to the section
// box and clipped top/bottom instead of covering the viewport.
// (CSS is read from disk: vitest stubs CSS imports, even ?raw.)
describe('.page-transition CSS', () => {
  it('does not declare will-change: transform', () => {
    const appCss = readFileSync(join(process.cwd(), 'src/App.css'), 'utf8')
    const css = appCss.replace(/\/\*[\s\S]*?\*\//g, '')
    const block = css.match(/\.page-transition\s*\{[^}]*\}/)?.[0] ?? ''
    expect(block).toContain('animation: elasticRise')
    expect(block).not.toMatch(/will-change\s*:[^;]*transform/)
  })
})

// Regression (sweep 2026-12-28 11:54): the global .kbd rule sets
// margin-inline-start:auto (sidebar/search), which spread the
// approvals A/R shortcut hint across the full width and clipped R.
describe('.ux-shortcut-hint CSS', () => {
  it('resets the global .kbd auto margin inside the hint', () => {
    const appCss = readFileSync(join(process.cwd(), 'src/App.css'), 'utf8')
    const css = appCss.replace(/\/\*[\s\S]*?\*\//g, '')
    const block = css.match(/\.ux-shortcut-hint \.kbd\s*\{[^}]*\}/)?.[0] ?? ''
    expect(block).toMatch(/margin-inline-start\s*:\s*0/)
  })
})

// Regression (sweep 2026-12-28 14:54): on phones the chat section is a
// grid whose track sized to the sidebar's max-content (long unbreakable
// thread preview), widening the page 8px past a 390px viewport.
describe('.chat-section mobile CSS', () => {
  it('constrains the grid track and children so content cannot widen it', () => {
    const appCss = readFileSync(join(process.cwd(), 'src/App.css'), 'utf8')
    const css = appCss.replace(/\/\*[\s\S]*?\*\//g, '')
    expect(css).toMatch(/\.chat-section\{[^}]*grid-template-columns:minmax\(0,1fr\)/)
    expect(css).toMatch(/\.chat-section>\*\{min-width:0\}/)
    expect(css).toMatch(/\.chat-layout>\*\{min-width:0/)
  })
})

// Regression (sweep 2026-12-28 15:54): task result/error <pre> used the
// default pre white-space, so a real (single-line) result widened the
// Tasks page past every viewport (scrollWidth 2785px at 1440px).
describe('.task-result pre CSS', () => {
  it('wraps long result/error text inside the card', () => {
    const appCss = readFileSync(join(process.cwd(), 'src/App.css'), 'utf8')
    const css = appCss.replace(/\/\*[\s\S]*?\*\//g, '')
    const block = css.match(/\.task-result pre, \.task-error pre\s*\{[^}]*\}/)?.[0] ?? ''
    expect(block).toMatch(/white-space\s*:\s*pre-wrap/)
    expect(block).toMatch(/overflow-wrap\s*:\s*anywhere/)
  })
})

// Regression (sweep 2026-12-28 15:54): in the tall employee modal, a
// label scrolled to the edge of .nx-modal-body sat half-clipped under
// the sticky head/foot; scroll-padding keeps it clear.
describe('.nx-modal-body CSS', () => {
  it('declares scroll-padding-block', () => {
    const css = readFileSync(
      join(process.cwd(), 'src/components/officePeople.css'), 'utf8',
    ).replace(/\/\*[\s\S]*?\*\//g, '')
    const block = css.match(/\.nx-modal-body\s*\{[^}]*\}/)?.[0] ?? ''
    expect(block).toMatch(/scroll-padding-block\s*:/)
  })
})

// Regression (sweep 2026-12-28 17:54): a toast naming a company with a
// long unbreakable name spilled its text outside the toast box
// (.toast-message is a flex item with no min-width:0 / wrap rule).
describe('.toast-message CSS', () => {
  it('wraps long unbreakable toast text inside the toast', () => {
    const appCss = readFileSync(join(process.cwd(), 'src/App.css'), 'utf8')
    const css = appCss.replace(/\/\*[\s\S]*?\*\//g, '')
    const block = css.match(/\.toast-message\s*\{[^}]*\}/)?.[0] ?? ''
    expect(block).toMatch(/min-width\s*:\s*0/)
    expect(block).toMatch(/overflow-wrap\s*:\s*anywhere/)
  })
})

// Regression (sweep 2026-12-29 01:54): at 320px the dashboard
// overview grid's 1fr track sized to a panel's min-content (307px),
// widening the page to 323px (3px horizontal overflow).
describe('.overview-grid narrow CSS', () => {
  it('constrains the single-column track and children', () => {
    const appCss = readFileSync(join(process.cwd(), 'src/App.css'), 'utf8')
    const css = appCss.replace(/\/\*[\s\S]*?\*\//g, '')
    expect(css).toMatch(/\.overview\s*\{\s*min-width:\s*0/)
    expect(css).toMatch(/\.overview-grid > \*\s*\{\s*min-width:\s*0/)
    expect(css).toMatch(
      /@media \(max-width: 900px\) \{\s*\.overview-grid \{ grid-template-columns: minmax\(0, 1fr\)/,
    )
  })
})

// Regression (sweep 2026-12-29 07:54): long unbreakable employee /
// department names widened dashboard (778px), tasks (813px) and
// departments (1170px) past a 390px phone viewport.
describe('long-name overflow CSS', () => {
  it('constrains .section track and wraps activity/assignee/org text', () => {
    const appCss = readFileSync(join(process.cwd(), 'src/App.css'), 'utf8')
      .replace(/\/\*[\s\S]*?\*\//g, '')
    expect(appCss).toMatch(/\.section \{ grid-template-columns: minmax\(0, 1fr\); \}/)
    expect(appCss).toMatch(/\.section > \* \{ min-width: 0; \}/)
    expect(appCss).toMatch(
      /\.overview-row-main > span, \.task-assignee, \.task-info \{[^}]*overflow-wrap: anywhere/,
    )
    const peopleCss = readFileSync(
      join(process.cwd(), 'src/components/officePeople.css'), 'utf8',
    ).replace(/\/\*[\s\S]*?\*\//g, '')
    expect(appCss).toMatch(/fieldset\.form-group, \.form-group \{ min-width: 0; \}/)
    expect(peopleCss).toMatch(
      /\.nx-org-row > span, \.nx-dept-card-head > \* \{[^}]*min-width: 0;[^}]*overflow-wrap: anywhere/,
    )
  })
})

// Sweep 2026-12-29 09:54: printing printed the whole app chrome
// (sidebar, search, presence, buttons) around the page content.
describe('@media print CSS', () => {
  it('hides app chrome and prints content full width', () => {
    const appCss = readFileSync(join(process.cwd(), 'src/App.css'), 'utf8')
    const css = appCss.replace(/\/\*[\s\S]*?\*\//g, '')
    const print = css.slice(css.indexOf('@media print'))
    expect(print).toContain('.app-header')
    expect(print).toContain('.topbar')
    expect(print).toContain('.presence-strip')
    expect(print).toMatch(/display:\s*none\s*!important/)
    expect(print).toMatch(/\.app-content[\s\S]*?max-width:\s*none\s*!important/)
  })
})

// Regression (sweep 2026-12-29 12:54): at 901-1100px the old
// icon-rail .notif-wrap{width:100%} leaked into the topbar, making
// the bell wrap 416px wide, pushing the avatar off-screen and
// overflowing the page (scrollWidth 1150 at a 1024px viewport).
// In the same range the full 224px sidebar had all labels hidden
// by the 721-1024 icon-rail layer.
describe('tablet topbar/sidebar CSS', () => {
  it('keeps the topbar bell wrap icon-sized and restores sidebar labels at 901-1024', () => {
    const appCss = readFileSync(join(process.cwd(), 'src/App.css'), 'utf8')
    const css = appCss.replace(/\/\*[\s\S]*?\*\//g, '')
    expect(css).toMatch(/\.topbar \.notif-wrap \{ width: auto; flex: none; \}/)
    expect(css).toMatch(
      /@media \(min-width: 901px\) and \(max-width: 1024px\) \{[\s\S]*?\.nav_label,[\s\S]*?display: block;/,
    )
  })
})

// Regression (sweep 2026-12-29 12:54): the chat empty-state employee
// picker button sized to a very long employee name (1798px in a
// 560px row), spilling past both sides of the chat card.
describe('.chat-area .btn CSS', () => {
  it('shrinks and wraps long employee names inside the card', () => {
    const appCss = readFileSync(join(process.cwd(), 'src/App.css'), 'utf8')
    const css = appCss.replace(/\/\*[\s\S]*?\*\//g, '')
    const block = css.match(/\.chat-area \.btn \{[^}]*\}/)?.[0] ?? ''
    expect(block).toMatch(/max-width:\s*100%/)
    expect(block).toMatch(/min-width:\s*0/)
    expect(block).toMatch(/overflow-wrap:\s*anywhere/)
  })
})

// Regression (sweep 2026-12-29 23:54): a Ctrl+K result with a very
// long label made its row 2065px tall, so the palette showed one
// giant blank row and hid every other result.
describe('.palette-item CSS', () => {
  it('clamps long labels/hints to one ellipsized line', () => {
    const appCss = readFileSync(join(process.cwd(), 'src/App.css'), 'utf8')
    const css = appCss.replace(/\/\*[\s\S]*?\*\//g, '')
    const block = css.match(/\.palette-item strong,\.palette-item small\{[^}]*\}/)?.[0] ?? ''
    expect(block).toMatch(/min-width:\s*0/)
    expect(block).toMatch(/overflow:\s*hidden/)
    expect(block).toMatch(/text-overflow:\s*ellipsis/)
    expect(block).toMatch(/white-space:\s*nowrap/)
    expect(css).toMatch(/\.palette-item \.badge\{flex-shrink:0\}/)
  })
})

// Regression (sweep 2026-12-30 14:54): the board-card footer button
// row is flex:none, so despite flex-wrap on the row it sized to its
// unwrapped content and Delete spilled 42px past the card border.
describe('.board-card footer CSS', () => {
  it('caps the button row at the card width so it can wrap', () => {
    const appCss = readFileSync(join(process.cwd(), 'src/App.css'), 'utf8')
    const css = appCss.replace(/\/\*[\s\S]*?\*\//g, '')
    const block = css.match(/\.board-card>div:last-child>div\{[^}]*\}/)?.[0] ?? ''
    expect(block).toMatch(/max-width:\s*100%/)
  })
})
