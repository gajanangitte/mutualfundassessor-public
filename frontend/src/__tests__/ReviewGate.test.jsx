import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('../lib/api', () => ({
  default: {
    post: vi.fn(),
  },
}))

import ReviewGate from '../components/ReviewGate'
import { ThemeProvider } from '../lib/ThemeContext'
import { shouldShowReviewGate } from '../lib/reviewGate'

describe('ReviewGate', () => {
  beforeEach(() => {
    localStorage.clear()
  })

  it('does not reappear on another page immediately after being skipped', async () => {
    const user = userEvent.setup()
    const onComplete = vi.fn()

    render(
      <ThemeProvider>
        <ReviewGate trigger="analysis" onComplete={onComplete} />
      </ThemeProvider>
    )

    await user.click(screen.getByRole('button', { name: 'Skip for now' }))

    expect(onComplete).toHaveBeenCalledOnce()
    expect(shouldShowReviewGate()).toBe(false)
  })

  it('becomes eligible again after seven days', () => {
    const eightDaysAgo = Date.now() - (8 * 24 * 60 * 60 * 1000)
    localStorage.setItem('review_gate_last_shown', String(eightDaysAgo))

    expect(shouldShowReviewGate()).toBe(true)
  })
})
