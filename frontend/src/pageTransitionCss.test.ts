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

// Regression (cycle hunt 2026-12-30 23:33): the toast stack sat at
// z-index 300, under create/edit modals (400) and the wizard (1200),
// so an Undo toast was dimmed and unclickable if a modal opened
// during its window. A long unbroken company name also stretched
// its grid track past every small viewport (761px at 390px wide).
describe('toast + card-grid CSS (cycle 2026-12-30 23:33)', () => {
  it('keeps toasts above modals/wizard, below the palette', () => {
    const appCss = readFileSync(join(process.cwd(), 'src/App.css'), 'utf8')
    const css = appCss.replace(/\/\*[\s\S]*?\*\//g, '')
    const z = Number(css.match(/\.toast-stack\{[^}]*z-index:(\d+)/)?.[1] ?? 0)
    expect(z).toBeGreaterThan(1200)
    expect(z).toBeLessThan(1300)
  })
  it('wraps long unbroken card text instead of widening the grid', () => {
    const appCss = readFileSync(join(process.cwd(), 'src/App.css'), 'utf8')
    const css = appCss.replace(/\/\*[\s\S]*?\*\//g, '')
    expect(css).toMatch(/\.companies-list > \*[\s\S]*?min-width: 0/)
    expect(css).toMatch(/\.company-info, \.company-desc[\s\S]*?overflow-wrap: anywhere/)
  })
})

// Cycle hunt 2026-12-30 23:54: a long unbroken project name stretched
// its card to 843px on a 390px phone; the grid track must shrink.
describe('.project-grid CSS', () => {
  it('lets project cards shrink and wrap long names', () => {
    const css = readFileSync(join(process.cwd(), 'src/App.css'), 'utf8')
    expect(css).toMatch(/\.project-grid > \* \{ min-width: 0; \}/)
    expect(css).toMatch(/\.project-card h3, \.project-card p \{ overflow-wrap: anywhere; \}/)
  })
  it('global shortcuts treat nx-modal overlays as overlays', () => {
    const app = readFileSync(join(process.cwd(), 'src/App.tsx'), 'utf8')
    expect(app).toContain("'.modal-overlay, .nx-modal-overlay, .drawer-overlay, .language-dropdown:not(.is-closing), .notif-panel:not(.is-closing)'")
  })
})

// Regression (mega hunt cycle 7): light --muted #7c7362 on --bg
// #f7f4ee is 4.26:1, below WCAG AA 4.5:1 for the small text that
// uses it everywhere (descriptions, badges, breadcrumbs).
describe('--muted contrast', () => {
  it('light muted text meets WCAG AA on the app background', () => {
    const appCss = readFileSync(join(process.cwd(), 'src/App.css'), 'utf8')
    const muted = appCss.match(/--muted:\s*(#[0-9a-f]{6})/i)?.[1] ?? ''
    const bg = appCss.match(/--bg:\s*(#[0-9a-f]{6})/i)?.[1] ?? ''
    const lum = (hex: string) => {
      const [r, g, b] = [1, 3, 5].map((i) => {
        const v = parseInt(hex.slice(i, i + 2), 16) / 255
        return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4)
      })
      return 0.2126 * r + 0.7152 * g + 0.0722 * b
    }
    const ratio = (lum(bg) + 0.05) / (lum(muted) + 0.05)
    expect(ratio).toBeGreaterThanOrEqual(4.5)
  })
})

// Regression (sweep 2026-12-31 03:54): a drawer title that is one
// long unbroken word overflowed the drawer head and clipped, and a
// long task title widened the dashboard Recent runs table to
// ~3000px inside its scroll wrap.
describe('drawer + runs-table long-word CSS', () => {
  it('wraps drawer titles/details and fixes runs-table layout', () => {
    const appCss = readFileSync(join(process.cwd(), 'src/App.css'), 'utf8')
    const css = appCss.replace(/\/\*[\s\S]*?\*\//g, '')
    expect(css).toMatch(/\.drawer-head h3 \{[^}]*overflow-wrap:\s*anywhere/)
    expect(css).toMatch(/\.detail-list dd \{[^}]*overflow-wrap:\s*anywhere/)
    expect(css).toMatch(/\.runs-table \{ table-layout: fixed; width: 100%; \}/)
    expect(css).toMatch(/\.runs-table td \{ overflow-wrap: anywhere; \}/)
  })
})

// Regression (sweep 2026-12-31 04:54): a memory card title that is
// one long unbroken string stretched the card past the viewport
// (tablet page scroll, phone clip); a long project name pushed the
// status badge half outside its card; the Budgets by-employee
// table was ~1339px wide on a 390px phone.
describe('memory/project/budget long-word CSS', () => {
  it('shrinks and wraps memory cards, project heads, budget tables', () => {
    const appCss = readFileSync(join(process.cwd(), 'src/App.css'), 'utf8')
    const css = appCss.replace(/\/\*[\s\S]*?\*\//g, '')
    expect(css).toMatch(/\.memory-grid > \* \{ min-width: 0; \}/)
    expect(css).toMatch(/\.memory-card-head strong \{[^}]*overflow-wrap: anywhere/)
    expect(css).toMatch(/\.project-card-head \{ flex-wrap: wrap; \}/)
    expect(css).toMatch(/\.project-card-head \.status-badge \{ flex: none; \}/)
    expect(css).toMatch(/\.budgets-section \.ux-table \{ table-layout: fixed;/)
    expect(css).toMatch(/\.budgets-section \.ux-table td \{ overflow-wrap: anywhere; \}/)
  })
})

// Regression (sweep 2026-12-31 06:54): on phones the presence chip's
// max-width:100% was relative to an unconstrained <li>, so a very
// long unbroken employee name made a 1225px chip on a 390px phone.
describe('.presence-list mobile CSS', () => {
  it('caps the list item so the chip ellipsis can engage', () => {
    const appCss = readFileSync(join(process.cwd(), 'src/App.css'), 'utf8')
    const css = appCss.replace(/\/\*[\s\S]*?\*\//g, '')
    expect(css).toMatch(/\.presence-list li\{max-width:100%;min-width:0\}/)
  })
})

// Regression (real-use sweep 2026-12-31 07:54): a short Arabic
// company name in the LTR sidebar hugged the far edge (dir="auto"
// makes text-align:start the right side), leaving a ~70px gap after
// the avatar. Align to the UI direction; dir="auto" stays so long
// names still truncate at their logical end.
describe('.company-switcher-text strong CSS', () => {
  it('aligns the company name to the UI inline start', () => {
    const appCss = readFileSync(join(process.cwd(), 'src/App.css'), 'utf8')
    const css = appCss.replace(/\/\*[\s\S]*?\*\//g, '')
    expect(css).toMatch(/\.app\[dir="ltr"\] \.company-switcher-text strong \{ text-align: left; \}/)
    expect(css).toMatch(/\.app\[dir="rtl"\] \.company-switcher-text strong \{ text-align: right; \}/)
  })
})
