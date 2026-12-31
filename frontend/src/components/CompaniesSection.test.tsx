import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { render, screen, cleanup, fireEvent, waitFor } from '@testing-library/react'
import { CompaniesSection } from './CompaniesSection'
import {
  archiveCompany, createCompany, listCompanies, deleteCompany, restoreCompany, updateCompany,
  type CompanyPublic,
} from '../api/companies'
import { leaveCompany } from '../api/collab'

vi.mock('../api/companies', () => ({
  listCompanies: vi.fn(),
  createCompany: vi.fn(),
  updateCompany: vi.fn(),
  archiveCompany: vi.fn(),
  deleteCompany: vi.fn(),
  restoreCompany: vi.fn(),
}))
vi.mock('../api/collab', () => ({ leaveCompany: vi.fn() }))

const ADMIN_PERMS = {
  can_update_company: true, can_archive_company: true, can_delete_company: true,
}
function company(partial: Partial<CompanyPublic>): CompanyPublic {
  return {
    id: 'c1', name: 'Acme', description: null, status: 'active',
    created_at: '', updated_at: '', my_role: 'owner',
    permissions: { ...ADMIN_PERMS },
    can_delete_company: true, can_update_company: true,
    ...partial,
  }
}

const COMPANIES = [
  company({ id: 'own', name: 'Mine', my_role: 'owner' }),
  company({ id: 'adm', name: 'AdminCo', my_role: 'admin' }),
  company({
    id: 'mem', name: 'MemberCo', my_role: 'member',
    permissions: { can_update_company: false, can_archive_company: false, can_delete_company: false },
    can_delete_company: false, can_update_company: false,
  }),
  company({ id: 'old', name: 'OldCo', status: 'archived', my_role: 'owner' }),
]

describe('CompaniesSection owner controls', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    localStorage.clear()
    vi.mocked(listCompanies).mockResolvedValue(COMPANIES)
    vi.spyOn(window, 'confirm').mockReturnValue(true)
  })
  afterEach(() => cleanup())

  it('shows controls by server permissions: admin+ delete/archive, member neither', async () => {
    render(<CompaniesSection userId="u1" selectedCompanyId="own" />)
    await screen.findByText('Mine')
    // Hard delete + archive for owner AND admin companies, not member.
    expect(screen.getAllByRole('button', { name: 'حذف الشركة نهائيًا' })).toHaveLength(2)
    expect(screen.getAllByRole('button', { name: 'أرشفة' })).toHaveLength(2)
    // Edit for owner + admin, not member.
    expect(screen.getAllByRole('button', { name: 'تعديل' })).toHaveLength(2)
    // Leave for admin + member (non-owners), not owner.
    expect(screen.getAllByRole('button', { name: 'مغادرة الشركة' })).toHaveLength(2)
    // Archived hidden until asked, then owner can restore it.
    expect(screen.queryByText('OldCo')).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: /إظهار المؤرشفة/ }))
    expect(await screen.findByText('OldCo')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'إلغاء الأرشفة' })).toBeInTheDocument()
    // Frozen note, and no Open/Edit on the archived card.
    expect(screen.getByText(/مؤرشفة ومجمدة/)).toBeInTheDocument()
    expect(screen.getAllByRole('button', { name: 'فتح الشركة' })).toHaveLength(3)
    // Archived company can still be hard-deleted by admin+.
    expect(screen.getAllByRole('button', { name: 'حذف الشركة نهائيًا' })).toHaveLength(3)
  })

  it('archive is separate from hard delete and reversible', async () => {
    vi.mocked(archiveCompany).mockResolvedValue(
      company({ id: 'own', name: 'Mine', status: 'archived', my_role: 'owner' }),
    )
    const onSelectedRemoved = vi.fn()
    render(
      <CompaniesSection userId="u1" selectedCompanyId="own"
        onSelectedRemoved={onSelectedRemoved} />,
    )
    await screen.findByText('Mine')
    fireEvent.click(screen.getAllByRole('button', { name: 'أرشفة' })[0])
    await waitFor(() => expect(archiveCompany).toHaveBeenCalledWith('own'))
    expect(deleteCompany).not.toHaveBeenCalled()
    await waitFor(() => expect(onSelectedRemoved).toHaveBeenCalledWith('adm'))
    await waitFor(() => expect(screen.queryByText('Mine')).toBeNull())
  })

  // Sweep 2026-12-31 06:54: archiving is one click, no confirm, and
  // its toast had no Undo unlike every other reversible action.
  it('archive toast offers Undo that restores and reselects', async () => {
    vi.mocked(archiveCompany).mockResolvedValue(
      company({ id: 'own', name: 'Mine', status: 'archived', my_role: 'owner' }),
    )
    vi.mocked(restoreCompany).mockResolvedValue(
      company({ id: 'own', name: 'Mine', status: 'active', my_role: 'owner' }),
    )
    const onSelectedRemoved = vi.fn()
    const toasts: Array<{ actionLabel?: string; onAction?: () => void }> = []
    const onToast = (e: Event) => toasts.push((e as CustomEvent).detail)
    window.addEventListener('nexus-toast', onToast)
    try {
      render(
        <CompaniesSection userId="u1" selectedCompanyId="own"
          onSelectedRemoved={onSelectedRemoved} />,
      )
      await screen.findByText('Mine')
      fireEvent.click(screen.getAllByRole('button', { name: 'أرشفة' })[0])
      await waitFor(() => expect(screen.queryByText('Mine')).toBeNull())
      const undo = toasts.find(x => x.actionLabel === 'تراجع')
      expect(undo).toBeTruthy()
      undo?.onAction?.()
      await waitFor(() => expect(restoreCompany).toHaveBeenCalledWith('own'))
      expect(await screen.findByText('Mine')).toBeInTheDocument()
      expect(onSelectedRemoved).toHaveBeenLastCalledWith('own')
    } finally {
      window.removeEventListener('nexus-toast', onToast)
    }
  })

  it('hard delete needs confirm; cancelling does nothing', async () => {
    vi.mocked(window.confirm).mockReturnValue(false)
    render(<CompaniesSection userId="u1" selectedCompanyId="own" />)
    await screen.findByText('Mine')
    fireEvent.click(screen.getAllByRole('button', { name: 'حذف الشركة نهائيًا' })[0])
    expect(window.confirm).toHaveBeenCalledWith(
      expect.stringContaining('حذف الشركة نهائيًا'),
    )
    // The confirmation names the company and says permanent /
    // cannot be restored, pointing at archive as the reversible
    // alternative — a single click must never delete outright.
    const message = vi.mocked(window.confirm).mock.calls[0][0] as string
    expect(message).toContain('Mine')
    expect(message).toContain('نهائيًا ولا يمكن استعادتها')
    expect(message).toContain('الأرشفة')
    expect(deleteCompany).not.toHaveBeenCalled()
    expect(screen.getByText('Mine')).toBeInTheDocument()
  })

  it('hard-deleting the selected company removes it for good and re-points selection', async () => {
    vi.mocked(deleteCompany).mockResolvedValue(
      company({ id: 'own', name: 'Mine', status: 'deleted', deleted: true, my_role: 'owner' }),
    )
    const onSelectedRemoved = vi.fn()
    render(
      <CompaniesSection userId="u1" selectedCompanyId="own"
        onSelectedRemoved={onSelectedRemoved} />,
    )
    await screen.findByText('Mine')
    fireEvent.click(screen.getAllByRole('button', { name: 'حذف الشركة نهائيًا' })[0])
    await waitFor(() => expect(deleteCompany).toHaveBeenCalledWith('own'))
    await waitFor(() => expect(onSelectedRemoved).toHaveBeenCalledWith('adm'))
    // Hard-deleted: gone entirely, not in the archived list either.
    await waitFor(() => expect(screen.queryByText('Mine')).toBeNull())
    expect(screen.queryByRole('button', { name: /إظهار المؤرشفة/ })).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: /إظهار المؤرشفة/ }))
    expect(await screen.findByText('OldCo')).toBeInTheDocument()
    expect(screen.queryByText('Mine')).toBeNull()
  })

  it('renaming reports the new name so the sidebar updates without reload', async () => {
    vi.mocked(updateCompany).mockResolvedValue(
      company({ id: 'own', name: 'Renamed Co', my_role: 'owner' }),
    )
    const onRenamed = vi.fn()
    render(
      <CompaniesSection userId="u1" selectedCompanyId="own" onRenamed={onRenamed} />,
    )
    await screen.findByText('Mine')
    fireEvent.click(screen.getAllByRole('button', { name: 'تعديل' })[0])
    fireEvent.change(screen.getByLabelText('اسم الشركة'), { target: { value: 'Renamed Co' } })
    fireEvent.click(screen.getByRole('button', { name: 'حفظ' }))
    await waitFor(() => expect(onRenamed).toHaveBeenCalledWith('own', 'Renamed Co'))
    expect(await screen.findByText('Renamed Co')).toBeInTheDocument()
  })

  it('archived-only companies get archived wording, not "no companies"', async () => {
    vi.mocked(listCompanies).mockResolvedValue([
      company({ id: 'old', name: 'OldCo', status: 'archived', my_role: 'owner' }),
    ])
    render(<CompaniesSection userId="u1" selectedCompanyId={null} />)
    expect(await screen.findByText(/لا توجد شركات نشطة/)).toBeInTheDocument()
    expect(screen.queryByText('لا توجد شركات. أنشئ شركة جديدة أولاً.')).toBeNull()
    expect(screen.getByRole('button', { name: /إظهار المؤرشفة/ })).toBeInTheDocument()
  })

  it('restore and leave call their APIs', async () => {
    vi.mocked(restoreCompany).mockResolvedValue(
      company({ id: 'old', name: 'OldCo', status: 'active', my_role: 'owner' }),
    )
    vi.mocked(leaveCompany).mockResolvedValue({ success: true, message: 'ok' })
    render(<CompaniesSection userId="u1" selectedCompanyId="own" />)
    await screen.findByText('Mine')
    fireEvent.click(screen.getByRole('button', { name: /إظهار المؤرشفة/ }))
    fireEvent.click(await screen.findByRole('button', { name: 'إلغاء الأرشفة' }))
    await waitFor(() => expect(restoreCompany).toHaveBeenCalledWith('old'))
    const leaveButtons = screen.getAllByRole('button', { name: 'مغادرة الشركة' })
    fireEvent.click(leaveButtons[leaveButtons.length - 1])
    await waitFor(() => expect(leaveCompany).toHaveBeenCalledWith('mem'))
  })

  it('validation error offers no useless Retry button (sweep 2026-12-29 01:54)', async () => {
    render(<CompaniesSection userId="u1" selectedCompanyId="own" />)
    await screen.findByText('Mine')
    fireEvent.click(screen.getByRole('button', { name: 'إنشاء شركة جديدة' }))
    const nameInput = await screen.findByLabelText('اسم الشركة')
    fireEvent.change(nameInput, { target: { value: '   ' } })
    fireEvent.click(screen.getByRole('button', { name: 'إنشاء' }))
    expect(await screen.findByText('أدخل اسم الشركة')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'إعادة المحاولة' })).toBeNull()
    expect(createCompany).not.toHaveBeenCalled()
  })

  // Regression (sweep 2026-12-29 15:54): Esc did not close the inline
  // create/edit forms, unlike every modal.
  it('Escape closes the inline create and edit forms', async () => {
    render(<CompaniesSection userId="u1" selectedCompanyId="own" />)
    await screen.findByText('Mine')
    fireEvent.click(screen.getByRole('button', { name: 'إنشاء شركة جديدة' }))
    const nameInput = await screen.findByLabelText('اسم الشركة')
    // Regression (sweep 2026-12-30 05:54): focus stayed on the toggle
    // button outside the form, so Escape (and typing) did nothing in
    // real use even though the form has an Escape handler.
    expect(document.activeElement).toBe(nameInput)
    fireEvent.keyDown(nameInput, { key: 'Escape' })
    expect(screen.queryByLabelText('اسم الشركة')).toBeNull()
    // Regression (sweep 2026-12-30 06:54): closing with Escape dropped
    // keyboard focus to <body>; it must return to the toggle button.
    const toggle = screen.getByRole('button', { name: 'إنشاء شركة جديدة' })
    expect(document.activeElement).toBe(toggle)
    expect(toggle).toHaveAttribute('aria-expanded', 'false')
    fireEvent.click(screen.getAllByRole('button', { name: 'تعديل' })[0])
    const editInput = await screen.findByLabelText('اسم الشركة')
    fireEvent.keyDown(editInput, { key: 'Escape' })
    expect(screen.queryByLabelText('اسم الشركة')).toBeNull()
  })

  // Regression (sweep 2026-12-29 18:54, two-tab): a company created
  // in another tab updated the sidebar badge but this list stayed
  // stale until reload. Regaining focus must quietly refetch.
  it('refetches quietly when the tab regains focus', async () => {
    render(<CompaniesSection userId="u1" selectedCompanyId="own" />)
    await screen.findByText('Mine')
    vi.mocked(listCompanies).mockResolvedValue([
      ...COMPANIES, company({ id: 'new', name: 'OtherTabCo' }),
    ])
    fireEvent(window, new Event('focus'))
    expect(await screen.findByText('OtherTabCo')).toBeInTheDocument()
  })
})
