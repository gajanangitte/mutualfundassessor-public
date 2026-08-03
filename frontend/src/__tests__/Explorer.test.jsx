import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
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

vi.mock('../lib/analytics', () => ({
  trackFundSearch: vi.fn(),
  trackFundView: vi.fn(),
  trackFeatureUse: vi.fn(),
  bumpSessionEngagement: vi.fn(),
  trackPageView: vi.fn(),
  startPageTimer: vi.fn(),
  endPageTimer: vi.fn(),
  initScrollTracking: vi.fn(),
  flushScrollDepth: vi.fn(),
}))

vi.mock('recharts', () => ({
  LineChart: ({ children }) => <div>{children}</div>,
  Line: () => null,
  BarChart: ({ children }) => <div>{children}</div>,
  Bar: () => null,
  PieChart: ({ children }) => <div>{children}</div>,
  Pie: () => null,
  Cell: () => null,
  XAxis: () => null,
  YAxis: () => null,
  CartesianGrid: () => null,
  Tooltip: () => null,
  Legend: () => null,
  ResponsiveContainer: ({ children }) => <div>{children}</div>,
}))

import api from '../lib/api'
import Explorer from '../pages/Explorer'

function renderExplorer(initialEntry = '/explorer') {
  return render(
    <MemoryRouter initialEntries={[initialEntry]}>
      <Routes>
        <Route path="/explorer" element={<Explorer />} />
        <Route path="/fund/:code" element={<Explorer />} />
      </Routes>
    </MemoryRouter>
  )
}

describe('Explorer', () => {
  beforeEach(() => {
    vi.useRealTimers()
    vi.clearAllMocks()
    // Default: categories call returns empty
    api.get.mockImplementation((url) => {
      if (url === '/funds/categories') return Promise.resolve({ data: [] })
      return Promise.resolve({ data: [] })
    })
  })

  it('renders the page heading', async () => {
    renderExplorer()
    expect(screen.getByText('🔍 Find & Compare Funds')).toBeInTheDocument()
  })

  it('renders the search bar', () => {
    renderExplorer()
    expect(screen.getByPlaceholderText(/Search by fund name/)).toBeInTheDocument()
  })

  it('shows search results dropdown', async () => {
    const user = userEvent.setup()
    api.get.mockImplementation((url) => {
      if (url === '/funds/categories') return Promise.resolve({ data: [] })
      if (url === '/funds/search') {
        return Promise.resolve({
          data: [{ scheme_code: '100', scheme_name: 'HDFC Top 100', category: 'Equity' }],
        })
      }
      if (url === '/funds/search-live') {
        return Promise.resolve({
          data: [{ scheme_code: '101', scheme_name: 'HDFC Mid-Cap', category: 'Equity' }],
        })
      }
      return Promise.resolve({ data: [] })
    })

    renderExplorer()
    const searchInput = screen.getByPlaceholderText(/Search by fund name/)
    await user.type(searchInput, 'HDFC')

    await waitFor(() => {
      expect(screen.getByText('HDFC Top 100')).toBeInTheDocument()
    })
  })

  it('keeps cached results when the optional live search fails', async () => {
    const user = userEvent.setup()
    api.get.mockImplementation((url) => {
      if (url === '/funds/categories' || url === '/funds/list') {
        return Promise.resolve({ data: [] })
      }
      if (url === '/funds/search') {
        return Promise.resolve({
          data: [{ scheme_code: '100', scheme_name: 'Cached HDFC Fund', category: 'Equity' }],
        })
      }
      if (url === '/funds/search-live') return Promise.reject(new Error('provider unavailable'))
      return Promise.resolve({ data: [] })
    })

    renderExplorer()
    await user.type(screen.getByPlaceholderText(/Search by fund name/), 'HDFC')

    expect(await screen.findByText('Cached HDFC Fund')).toBeInTheDocument()
  })

  it('aborts an in-flight search before scheduling a newer query', async () => {
    vi.useFakeTimers()
    let resolveFirstSearch
    let firstSignal
    const firstSearch = new Promise((resolve) => {
      resolveFirstSearch = resolve
    })
    api.get.mockImplementation((url, config = {}) => {
      if (url === '/funds/categories' || url === '/funds/list') {
        return Promise.resolve({ data: [] })
      }
      if (url === '/funds/search' && config.params?.q === 'Alpha') {
        firstSignal = config.signal
        return firstSearch
      }
      if (url === '/funds/search' && config.params?.q === 'Beta') {
        return Promise.resolve({
          data: [
            { scheme_code: 'B1', scheme_name: 'Beta Fund', category: 'Equity' },
            ...Array.from({ length: 4 }, (_, index) => ({
              scheme_code: `B${index + 2}`,
              scheme_name: `Beta Peer ${index + 2}`,
              category: 'Equity',
            })),
          ],
        })
      }
      return Promise.resolve({ data: [] })
    })

    renderExplorer()
    const input = screen.getByPlaceholderText(/Search by fund name/)
    fireEvent.change(input, { target: { value: 'Alpha' } })
    await act(async () => {
      vi.advanceTimersByTime(400)
      await Promise.resolve()
    })
    expect(firstSignal?.aborted).toBe(false)

    fireEvent.change(input, { target: { value: 'Beta' } })
    expect(firstSignal.aborted).toBe(true)
    await act(async () => {
      vi.advanceTimersByTime(400)
      await Promise.resolve()
    })
    expect(screen.getByText('Beta Fund')).toBeInTheDocument()

    await act(async () => {
      resolveFirstSearch({
        data: [{ scheme_code: 'A1', scheme_name: 'Alpha Fund', category: 'Equity' }],
      })
      await Promise.resolve()
    })
    expect(screen.queryByText('Alpha Fund')).not.toBeInTheDocument()
    vi.useRealTimers()
  })

  it('loads fund detail view on selection', async () => {
    const user = userEvent.setup()
    api.get.mockImplementation((url) => {
      if (url === '/funds/categories') return Promise.resolve({ data: [] })
      if (url === '/funds/search') {
        return Promise.resolve({
          data: [{ scheme_code: '100', scheme_name: 'HDFC Top 100', category: 'Equity' }],
        })
      }
      if (url === '/funds/search-live') {
        return Promise.resolve({ data: [] })
      }
      if (url === '/funds/100') {
        return Promise.resolve({
          data: {
            scheme_code: '100',
            scheme_name: 'HDFC Top 100',
            category: 'Equity',
            latest_nav: 45.5,
            aum: 25000,
          },
        })
      }
      if (url === '/funds/100/rating') {
        return Promise.resolve({
          data: { overall_rating: 4, overall_verdict: 'Good' },
        })
      }
      return Promise.resolve({ data: [] })
    })

    renderExplorer()
    const searchInput = screen.getByPlaceholderText(/Search by fund name/)
    await user.type(searchInput, 'HDFC')

    await waitFor(() => {
      expect(screen.getByText('HDFC Top 100')).toBeInTheDocument()
    })

    await user.click(screen.getByText('HDFC Top 100'))

    await waitFor(() => {
      const elements = screen.getAllByText('HDFC Top 100')
      expect(elements.length).toBeGreaterThanOrEqual(1)
    })
    expect(api.get.mock.calls.filter(([url]) => url === '/funds/100')).toHaveLength(1)
    expect(api.post.mock.calls.filter(([url]) => url === '/analysis/fund/100')).toHaveLength(0)
    const metricLabel = screen.getAllByText('3Y Return (p.a.)')
      .find((element) => element.tagName === 'P')
    expect(metricLabel.parentElement.parentElement).toHaveClass(
      'grid-cols-2',
      'sm:grid-cols-4'
    )
  })

  it('labels NAV projections as experimental and uncalibrated', async () => {
    api.get.mockImplementation((url) => {
      if (url === '/funds/categories') return Promise.resolve({ data: [] })
      if (url === '/funds/100') {
        return Promise.resolve({
          data: { scheme_code: '100', scheme_name: 'HDFC Top 100', category: 'large cap', latest_nav: 45.5 },
        })
      }
      if (url === '/funds/100/rating') return Promise.resolve({ data: { overall_rating: 4, overall_verdict: 'Good' } })
      if (url === '/funds/100/ml-forecast') {
        return Promise.resolve({
          data: {
            forecasts: [{
              horizon: '3M',
              predicted_return_pct: 3.2,
              confidence_low_pct: -8,
              confidence_high_pct: 12,
              trend: 'Bullish',
            }],
          },
        })
      }
      return Promise.resolve({ data: [] })
    })

    renderExplorer('/fund/100')

    expect(await screen.findByText('Experimental Statistical Projections')).toBeInTheDocument()
    expect(screen.getByText(/not validated for future-return accuracy/i)).toBeInTheDocument()
    expect(screen.queryByText('Return Forecasts')).not.toBeInTheDocument()
  })
})
