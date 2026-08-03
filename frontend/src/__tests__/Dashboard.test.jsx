import { render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'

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

vi.mock('../lib/analytics', () => ({
  trackPageView: vi.fn(),
  trackFunnelStep: vi.fn(),
  bumpSessionEngagement: vi.fn(),
  startPageTimer: vi.fn(),
  endPageTimer: vi.fn(),
  initScrollTracking: vi.fn(),
  flushScrollDepth: vi.fn(),
  trackFeatureUse: vi.fn(),
}))

import api from '../lib/api'
import Dashboard from '../pages/Dashboard'

function renderDashboard() {
  return render(
    <MemoryRouter>
      <Dashboard />
    </MemoryRouter>
  )
}

describe('Dashboard', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    localStorage.clear()
    sessionStorage.clear()
  })

  it('renders welcome message', async () => {
    api.get.mockRejectedValue(new Error('Not found'))
    renderDashboard()
    expect(screen.getByText(/Welcome/)).toBeInTheDocument()
  })

  it('shows loading state initially', () => {
    api.get.mockReturnValue(new Promise(() => {}))
    renderDashboard()
    expect(screen.getByText('Loading…')).toBeInTheDocument()
  })

  it('shows stepper steps after loading', async () => {
    api.get.mockRejectedValue(new Error('Not found'))
    renderDashboard()
    await waitFor(() => {
      expect(screen.getAllByText('Set Up Profile').length).toBeGreaterThanOrEqual(1)
    })
    expect(screen.getByText('Add Your Holdings')).toBeInTheDocument()
    expect(screen.getByText('Health Check')).toBeInTheDocument()
    expect(screen.getAllByText('AI Insights').length).toBeGreaterThanOrEqual(1)
  })

  it('shows onboarding prompt when no profile exists', async () => {
    api.get.mockRejectedValue(new Error('Not found'))
    renderDashboard()
    await waitFor(() => {
      expect(screen.getByText(/Getting Started/)).toBeInTheDocument()
    })
  })

  it('shows official AMFI NAV synchronization status', async () => {
    api.get.mockImplementation((url) => {
      if (url === '/funds/data-freshness') {
        return Promise.resolve({
          data: {
            status: 'fresh',
            total_funds: 5352,
            official_feed: { latest_nav_date: '2026-07-15' },
            nav_coverage: { stale: 0 },
          },
        })
      }
      return Promise.reject(new Error('Not found'))
    })

    renderDashboard()

    expect(await screen.findByText(/NAVs synced with AMFI through 15 Jul/)).toHaveTextContent('5,352 funds')
  })

  it('does not present unavailable market valuation as a real signal', async () => {
    api.get.mockImplementation((url) => {
      if (url === '/analysis/market-valuation') {
        return Promise.resolve({
          data: {
            available: false,
            current_pe: null,
            zone: 'Unavailable',
            advice: 'Live Nifty valuation data is unavailable. No market-timing conclusion is shown.',
          },
        })
      }
      return Promise.reject(new Error('Not found'))
    })

    renderDashboard()

    expect(await screen.findByText('⚪ Market valuation unavailable')).toBeInTheDocument()
    expect(screen.getByText(/No market-timing conclusion is shown/)).toBeInTheDocument()
    expect(screen.queryByText(/PE 22\.5/)).not.toBeInTheDocument()
  })

  it('shows stats when profile and holdings exist', async () => {
    api.get.mockImplementation((url) => {
      if (url === '/user/profile') {
        return Promise.resolve({
          data: {
            monthly_salary: 80000,
            goals: [{ id: 1 }],
          },
        })
      }
      if (url === '/portfolio/holdings') {
        return Promise.resolve({
          data: {
            total_invested: 100000,
            current_value: 120000,
            funds: [{ id: 1 }, { id: 2 }],
          },
        })
      }
      return Promise.reject(new Error('Not found'))
    })
    renderDashboard()
    await waitFor(() => {
      expect(screen.getByText('Total Invested')).toBeInTheDocument()
    })
    expect(screen.getByText('Current Value')).toBeInTheDocument()
    expect(screen.getByText('Funds Held')).toBeInTheDocument()
  })

  it('shows a returning-user summary and portfolio trend', async () => {
    localStorage.setItem('guestId', 'guest.signature')
    api.get.mockImplementation((url) => {
      if (url === '/user/profile') {
        return Promise.resolve({ data: { monthly_salary: 80000, goals: [] } })
      }
      if (url === '/portfolio/holdings') {
        return Promise.resolve({
          data: {
            funds: [{
              id: 1,
              invested_amount: 100000,
              current_value: 110000,
              is_sip: true,
            }],
          },
        })
      }
      if (url === '/portfolio/snapshots?days=365') {
        return Promise.resolve({
          data: [
            { date: '2026-07-10', total_current_value: 100000 },
            { date: '2026-07-11', total_current_value: 105000 },
            { date: '2026-07-12', total_current_value: 110000 },
          ],
        })
      }
      if (url === '/user/return-summary') {
        return Promise.resolve({
          data: {
            previous_visit: '2026-07-10T10:00:00',
            portfolio_change: { amount: 10000, pct: 10 },
            latest_analysis: { portfolio: { age_days: 8 } },
            analysis_is_stale: true,
            sips_due_within_7_days: 1,
            upcoming_sips: [{
              scheme_name: 'Test SIP Fund',
              amount: 5000,
              days_until: 2,
            }],
            triggered_watchlist_count: 1,
          },
        })
      }
      if (url === '/watchlist') return Promise.resolve({ data: { items: [] } })
      return Promise.reject(new Error('Not found'))
    })

    renderDashboard()

    await waitFor(() => {
      expect(screen.getByText('✨ Since your last visit')).toBeInTheDocument()
    })
    expect(screen.getByText('+10.00% since your previous visit')).toBeInTheDocument()
    expect(screen.getByText('1 due this week')).toBeInTheDocument()
    expect(screen.getByText('1 triggered')).toBeInTheDocument()
    expect(screen.getByText('8d ago')).toBeInTheDocument()
    expect(screen.getByText('📈 Portfolio Value Trend')).toBeInTheDocument()
    expect(api.get).toHaveBeenCalledWith('/portfolio/snapshots?days=365')
  })

  it('bases dashboard gain only on funds with a live value', async () => {
    api.get.mockImplementation((url) => {
      if (url === '/user/profile') {
        return Promise.resolve({ data: { monthly_salary: 80000, goals: [{ id: 1 }] } })
      }
      if (url === '/portfolio/holdings') {
        return Promise.resolve({
          data: {
            funds: [
              { id: 1, invested_amount: 50000, current_value: 60000 },
              { id: 2, invested_amount: 30000 },
            ],
          },
        })
      }
      return Promise.reject(new Error('Not found'))
    })
    renderDashboard()
    await waitFor(() => {
      expect(screen.getByText('Current Value')).toBeInTheDocument()
    })
    // Gain uses only the valued fund (60000 - 50000). The old bug diluted the
    // percentage across all invested (10000 / 80000 = 12.50%) and showed no note.
    expect(screen.getByText('Gain shown across 1 of 2 funds with live NAV')).toBeInTheDocument()
  })
})
