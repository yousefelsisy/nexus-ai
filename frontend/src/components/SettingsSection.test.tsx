import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { SettingsSection } from './SettingsSection'

describe('SettingsSection', () => {
  it('hosts the language selector and interface actions', () => {
    const onCustomize = vi.fn()
    const { container } = render(
      <SettingsSection
        onCustomize={onCustomize}
        onGettingStarted={vi.fn()}
        onTour={vi.fn()}
        onShortcuts={vi.fn()}
      />,
    )
    expect(screen.getByRole('heading', { name: 'الإعدادات' })).toBeTruthy()
    expect(container.querySelector('.language-btn')).not.toBeNull()
    fireEvent.click(screen.getAllByRole('button', { name: 'تخصيص الواجهة' })[0])
    expect(onCustomize).toHaveBeenCalledTimes(1)
  })
})
