import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('../lib/api', () => ({
  default: {
    get: vi.fn(),
    post: vi.fn(),
    put: vi.fn(),
    delete: vi.fn(),
  },
}))

vi.mock('react-helmet-async', () => ({
  Helmet: () => null,
  HelmetProvider: ({ children }) => children,
}))

vi.mock('../lib/ToastContext', () => ({
  useToast: () => ({ toast: vi.fn(), success: vi.fn(), error: vi.fn(), warn: vi.fn() }),
}))

vi.mock('../lib/analytics', () => ({
  trackCompare: vi.fn(),
  bumpSessionEngagement: vi.fn(),
  trackPageView: vi.fn(),
  startPageTimer: vi.fn(),
  endPageTimer: vi.fn(),
  initScrollTracking: vi.fn(),
  flushScrollDepth: vi.fn(),
}))

import Compare from '../pages/Compare'
import { areScoresComparable, getBestIdx, normalizeMaxDrawdown } from '../lib/compare'

function renderCompare() {
  return render(
    <MemoryRouter>
      <Compare />
    </MemoryRouter>
  )
}

describe('Compare', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('renders page heading', () => {
    renderCompare()
    expect(screen.getByText('🔍 Find & Compare Funds')).toBeInTheDocument()
  })

  it('renders search input', () => {
    renderCompare()
    expect(screen.getByPlaceholderText('Search funds to compare...')).toBeInTheDocument()
  })

  it('renders instruction text', () => {
    renderCompare()
    expect(screen.getByText('Select 2-5 funds to compare side by side.')).toBeInTheDocument()
  })

  it('does not show compare button initially', () => {
    renderCompare()
    expect(screen.queryByText('Compare Funds')).not.toBeInTheDocument()
  })

  it('does not treat missing lower-is-better metrics as winners', () => {
    expect(getBestIdx([null, 0.6, 0.4], false)).toBe(2)
    expect(getBestIdx([null, 0.4], false)).toBe(-1)
  })

  it('selects the least severe max drawdown regardless of source sign', () => {
    const negativeDrawdowns = [-31.2, -41.84].map(normalizeMaxDrawdown)
    const positiveDrawdowns = [31.2, 41.84].map(normalizeMaxDrawdown)

    expect(getBestIdx(negativeDrawdowns, true)).toBe(0)
    expect(getBestIdx(positiveDrawdowns, true)).toBe(0)
    expect(normalizeMaxDrawdown(null)).toBeNull()
  })

  it('requires every fund to have the same known category for score comparison', () => {
    expect(areScoresComparable([{ category: 'Flexi Cap' }, { category: 'Flexi Cap' }])).toBe(true)
    expect(areScoresComparable([{ category: 'Flexi Cap' }, { category: null }])).toBe(false)
    expect(areScoresComparable([{ category: null }, { category: null }])).toBe(false)
  })
})
