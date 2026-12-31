import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { render, screen, cleanup, fireEvent, waitFor } from '@testing-library/react'
import { ProvidersSection } from './ProvidersSection'
import {
  listProviders, createProvider, updateProvider, deleteProvider, probeProvider,
  type ProviderPublic,
} from '../api/providers'

vi.mock('../api/providers', () => ({
  listProviders: vi.fn(),
  createProvider: vi.fn(),
  updateProvider: vi.fn(),
  deleteProvider: vi.fn(),
  probeProvider: vi.fn(),
}))

function provider(partial: Partial<ProviderPublic>): ProviderPublic {
  return {
    id: 'p1', name: 'Sweep Local', base_url: 'http://127.0.0.1:9/v1',
    status: 'active', created_at: '', updated_at: '', has_secret: false,
    ...partial,
  }
}

describe('ProvidersSection duplicate names', () => {
  beforeEach(() => {
    vi.mocked(listProviders).mockResolvedValue([provider({})])
    vi.mocked(createProvider).mockResolvedValue(provider({ id: 'p2' }))
    vi.mocked(updateProvider).mockResolvedValue(provider({}))
    vi.mocked(deleteProvider).mockResolvedValue(undefined as never)
    vi.mocked(probeProvider).mockResolvedValue([])
  })
  afterEach(() => { cleanup(); vi.clearAllMocks() })

  it('blocks creating a second provider with the same name', async () => {
    render(<ProvidersSection />)
    await screen.findByText('Sweep Local')
    fireEvent.click(screen.getByRole('button', { name: 'إنشاء مزود جديد' }))
    fireEvent.change(screen.getByLabelText('اسم المزود'), { target: { value: 'sweep local' } })
    fireEvent.change(screen.getByLabelText('URL الأساسي'), { target: { value: 'http://127.0.0.1:9/v1' } })
    fireEvent.click(screen.getByRole('button', { name: 'إنشاء' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('يوجد مزود بنفس الاسم بالفعل. اختر اسمًا مختلفًا.')
    expect(createProvider).not.toHaveBeenCalled()
  })

  it('still creates a provider with a fresh name', async () => {
    render(<ProvidersSection />)
    await screen.findByText('Sweep Local')
    fireEvent.click(screen.getByRole('button', { name: 'إنشاء مزود جديد' }))
    fireEvent.change(screen.getByLabelText('اسم المزود'), { target: { value: 'Other Local' } })
    fireEvent.change(screen.getByLabelText('URL الأساسي'), { target: { value: 'http://127.0.0.1:9/v1' } })
    fireEvent.click(screen.getByRole('button', { name: 'إنشاء' }))
    await waitFor(() => expect(createProvider).toHaveBeenCalled())
  })
})

// Regression (sweep 2026-12-28 18:54): Explore models succeeded and
// listed models, but the card still said "Not tested yet" because the
// probe endpoint does not persist status. The UI now marks + persists.
describe('ProvidersSection probe status', () => {
  beforeEach(() => {
    vi.mocked(listProviders).mockResolvedValue([provider({ status: 'untested' })])
    vi.mocked(updateProvider).mockResolvedValue(provider({ status: 'active' }))
  })
  afterEach(() => { cleanup(); vi.clearAllMocks() })

  it('marks the provider active after a successful Explore models', async () => {
    vi.mocked(probeProvider).mockResolvedValue([
      { id: 'm1', display_name: 'gpt-4', provider_model_id: 'gpt-4', capabilities: {} },
    ])
    render(<ProvidersSection />)
    await screen.findByText('Sweep Local')
    expect(screen.getByText('لم يُختبر بعد')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'استكشاف النماذج' }))
    expect(await screen.findByText('gpt-4')).toBeInTheDocument()
    await waitFor(() => expect(screen.queryByText('لم يُختبر بعد')).toBeNull())
    expect(screen.getByText('نشط')).toBeInTheDocument()
    expect(updateProvider).toHaveBeenCalledWith('p1', { status: 'active' })
  })

  it('marks the provider error after a failed Explore models', async () => {
    vi.mocked(probeProvider).mockRejectedValue(new Error('down'))
    render(<ProvidersSection />)
    await screen.findByText('Sweep Local')
    fireEvent.click(screen.getByRole('button', { name: 'استكشاف النماذج' }))
    expect(await screen.findByText('خطأ')).toBeInTheDocument()
    expect(updateProvider).toHaveBeenCalledWith('p1', { status: 'error' })
  })
})

// Regression (sweep 2026-12-28 17:54): the empty-name validation banner
// offered "Retry", which only reloads the provider list and leaves the
// invalid form untouched. Validation errors get no Retry button.
describe('ProvidersSection validation error', () => {
  beforeEach(() => {
    vi.mocked(listProviders).mockResolvedValue([])
  })
  afterEach(() => { cleanup(); vi.clearAllMocks() })

  it('shows no Retry button for an empty provider name', async () => {
    render(<ProvidersSection />)
    fireEvent.click(await screen.findByRole('button', { name: 'إنشاء مزود جديد' }))
    fireEvent.click(screen.getByRole('button', { name: 'إنشاء' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('أدخل اسم المزود ورابطه')
    expect(screen.queryByRole('button', { name: 'إعادة المحاولة' })).toBeNull()
  })

  // Sweep 2026-12-31 03:54: a filled-in but invalid URL said "Enter
  // the provider name and URL", sending the user to re-check fields
  // that were already filled. Name the actual problem.
  it('invalid provider URL gets its own message', async () => {
    render(<ProvidersSection />)
    fireEvent.click(await screen.findByRole('button', { name: 'إنشاء مزود جديد' }))
    fireEvent.change(document.querySelector('#provider-name')!, { target: { value: 'Bad' } })
    fireEvent.change(document.querySelector('#provider-url')!, { target: { value: 'ht!tp://bad url' } })
    fireEvent.click(screen.getByRole('button', { name: 'إنشاء' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('رابط المزود غير صالح')
  })
})

// Cycle hunt 2026-12-30 23:54: deleting a provider unmounted the
// focused Delete button and dropped keyboard focus to <body>.
describe('ProvidersSection delete focus', () => {
  beforeEach(() => {
    vi.mocked(listProviders).mockResolvedValue([
      provider({ id: 'p1', name: 'First' }), provider({ id: 'p2', name: 'Second' }),
    ])
    vi.mocked(deleteProvider).mockResolvedValue(undefined as never)
    vi.spyOn(window, 'confirm').mockReturnValue(true)
  })
  afterEach(() => { cleanup(); vi.clearAllMocks(); vi.restoreAllMocks() })
  it('focus lands on the next delete button after delete', async () => {
    render(<ProvidersSection />)
    await screen.findByText('First')
    const dels = document.querySelectorAll<HTMLElement>('[data-provider-delete]')
    expect(dels).toHaveLength(2)
    dels[0].focus()
    fireEvent.click(dels[0])
    await waitFor(() => {
      expect(document.activeElement?.hasAttribute('data-provider-delete')).toBe(true)
    })
    expect(screen.queryByText('First')).toBeNull()
  })
})

// Sweep 2026-12-31 05:54: Explore models disables its own button
// while probing, dropping focus to <body> for good.
describe('ProvidersSection probe focus (sweep 2026-12-31 05:54)', () => {
  beforeEach(() => {
    vi.mocked(listProviders).mockResolvedValue([provider({ status: 'untested' })])
    vi.mocked(updateProvider).mockResolvedValue(provider({ status: 'active' }))
    vi.mocked(probeProvider).mockResolvedValue([
      { id: 'm1', display_name: 'gpt-4', provider_model_id: 'gpt-4', capabilities: {} },
    ])
  })
  afterEach(() => { cleanup(); vi.clearAllMocks() })

  it('returns focus to the Explore models button after probing', async () => {
    render(<ProvidersSection />)
    await screen.findByText('Sweep Local')
    const btn = screen.getByRole('button', { name: 'استكشاف النماذج' })
    btn.focus()
    fireEvent.click(btn)
    expect(await screen.findByText('gpt-4')).toBeInTheDocument()
    await waitFor(() => expect(document.activeElement).toBe(btn))
  })
})

describe('ProvidersSection empty create focus (sweep 2026-12-31 08:36)', () => {
  beforeEach(() => { vi.mocked(listProviders).mockResolvedValue([]) })
  afterEach(() => { cleanup(); vi.clearAllMocks() })
  it('focuses the first empty field', async () => {
    render(<ProvidersSection />)
    fireEvent.click(await screen.findByRole('button', { name: 'إنشاء مزود جديد' }))
    fireEvent.click(screen.getByRole('button', { name: 'إنشاء' }))
    expect(await screen.findByRole('alert')).toBeTruthy()
    expect(document.activeElement?.id).toBe('provider-name')
  })
})

