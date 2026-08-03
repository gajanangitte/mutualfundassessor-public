import { render, screen, fireEvent, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { vi } from 'vitest'

vi.mock('../lib/api', () => ({
  authenticatedFetch: vi.fn(),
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
  trackScreenerFilter: vi.fn(),
  bumpSessionEngagement: vi.fn(),
  trackPageView: vi.fn(),
  startPageTimer: vi.fn(),
  endPageTimer: vi.fn(),
  initScrollTracking: vi.fn(),
  flushScrollDepth: vi.fn(),
}))

import Screener from '../pages/Screener'
import { authenticatedFetch } from '../lib/api'

function renderScreener() {
  return render(
    <MemoryRouter>
      <Screener />
    </MemoryRouter>
  )
}

describe('Screener', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('renders page heading', () => {
    renderScreener()
    expect(screen.getByText('🔎 Fund Screener')).toBeInTheDocument()
  })

  it('renders filter controls', () => {
    renderScreener()
    expect(screen.getByText('Category')).toBeInTheDocument()
    expect(screen.getByText(/Min 1Y Return/)).toBeInTheDocument()
    expect(screen.getAllByText(/Expense Ratio/).length).toBeGreaterThanOrEqual(1)
    expect(screen.getAllByText(/AUM/).length).toBeGreaterThanOrEqual(1)
    expect(screen.getByText('Sort By')).toBeInTheDocument()
  })

  it('renders screen button', () => {
    renderScreener()
    expect(screen.getByText('Screen Funds')).toBeInTheDocument()
  })

  it('renders category dropdown with options', () => {
    renderScreener()
    expect(screen.getByText('All Categories')).toBeInTheDocument()
    expect(screen.getByText('Large Cap')).toBeInTheDocument()
    expect(screen.getByText('Small Cap')).toBeInTheDocument()
  })

  it('paginates with server-side offset (page 2 shows funds, not empty state)', async () => {
    // Regression: the old code sent page/size (ignored by backend) and sliced
    // client-side, so page 2 sliced past the returned array and showed
    // "No funds match". Now it must request offset=LIMIT and render that window.
    authenticatedFetch.mockImplementation((url) => {
      const offset = new URL(url, 'http://x').searchParams.get('offset')
      const page2 = offset === '30'
      const funds = page2
        ? [{ scheme_code: 'P2', scheme_name: 'Page Two Fund' }]
        : [{ scheme_code: 'P1', scheme_name: 'Page One Fund' }]
      return Promise.resolve({ ok: true, json: () => Promise.resolve({ funds, total_matches: 45 }) })
    })

    renderScreener()
    fireEvent.click(screen.getByText('Screen Funds'))
    await waitFor(() => expect(screen.getByText('Page One Fund')).toBeInTheDocument())

    fireEvent.click(screen.getByText('Next →'))
    await waitFor(() => expect(screen.getByText('Page Two Fund')).toBeInTheDocument())

    const lastUrl = authenticatedFetch.mock.calls.at(-1)[0]
    expect(lastUrl).toContain('offset=30')
    expect(lastUrl).toContain('limit=30')
    expect(screen.queryByText(/No funds match/)).not.toBeInTheDocument()
  })
})
