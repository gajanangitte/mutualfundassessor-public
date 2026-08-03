import { fireEvent, render, screen } from '@testing-library/react'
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

vi.mock('../lib/analytics', () => ({
  trackPageView: vi.fn(),
  bumpSessionEngagement: vi.fn(),
  startPageTimer: vi.fn(),
  endPageTimer: vi.fn(),
  initScrollTracking: vi.fn(),
  flushScrollDepth: vi.fn(),
}))

import TopFunds from '../pages/TopFunds'
import api from '../lib/api'

function renderTopFunds() {
  return render(
    <MemoryRouter>
      <TopFunds />
    </MemoryRouter>
  )
}

describe('TopFunds', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('renders page heading', () => {
    renderTopFunds()
    expect(screen.getByText('🏆 Top Fund Picks')).toBeInTheDocument()
  })

  it('renders description text', () => {
    renderTopFunds()
    expect(screen.getByText(/Category-relative rankings with peer tier/)).toBeInTheDocument()
  })

  it('renders load button', () => {
    renderTopFunds()
    expect(screen.getByText('Load Top Funds')).toBeInTheDocument()
  })

  it('shows disclaimer text', () => {
    renderTopFunds()
    expect(screen.getByText(/Past performance doesn't guarantee future returns/)).toBeInTheDocument()
  })

  it('shows peer context, all factors, missing data, and warnings', async () => {
    api.get.mockResolvedValue({
      data: {
        top_picks: {
          flexi_cap: [{
            scheme_code: '123',
            scheme_name: 'Example Flexi Cap Fund - Direct Growth',
            verdict: 'Strong Buy',
            composite_score: 8.1,
            return_1y_pct: 14.5,
            return_3y_pct: 16.2,
            return_5y_pct: 15.4,
            scores: {
              returns: 8.2,
              risk_adjusted: 7.4,
              downside: 7.1,
              cost: 8.8,
              concentration: 7,
              consistency: 8,
            },
            peer_rank: 1,
            peer_count: 10,
            peer_tier: 'Top Tier',
            data_confidence: 'High',
            data_coverage: 83,
            missing_factors: ['concentration'],
            flags: ['AUM not available'],
          }],
        },
      },
    })

    renderTopFunds()
    fireEvent.click(screen.getByText('Load Top Funds'))

    expect(await screen.findByText('#1 of 10 peers')).toBeInTheDocument()
    expect(screen.getByText('Top Tier')).toBeInTheDocument()
    expect(screen.getByText(/High confidence · 83% coverage/)).toBeInTheDocument()
    expect(screen.getByText('Risk-adjusted')).toBeInTheDocument()
    expect(screen.getByText('Downside')).toBeInTheDocument()
    expect(screen.getByText('Cost')).toBeInTheDocument()
    expect(screen.getByText('Diversification')).toBeInTheDocument()
    expect(screen.getByText('Unavailable')).toBeInTheDocument()
    expect(screen.getByText('Watch-outs')).toBeInTheDocument()
    expect(screen.getByText(/AUM not available/)).toBeInTheDocument()
    expect(screen.getByText('Highest score band')).toBeInTheDocument()
    expect(screen.getByText(/5Y: ↑15.4%/)).toBeInTheDocument()
    expect(api.post).not.toHaveBeenCalled()
  })

  it('labels broad-index and short-horizon debt cohorts without overpromising', async () => {
    const fund = {
      scheme_code: '123',
      scheme_name: 'Example Fund - Direct Growth',
      verdict: 'Buy',
      composite_score: 7.2,
      scores: {},
      flags: [],
      missing_factors: [],
    }
    api.get.mockResolvedValue({
      data: {
        top_picks: {
          index_broad: [{ ...fund, scheme_code: 'INDEX' }],
          debt_liquid: [{ ...fund, scheme_code: 'LIQUID' }],
        },
      },
    })

    renderTopFunds()
    fireEvent.click(screen.getByText('Load Top Funds'))

    expect((await screen.findAllByText('Broad Equity Index')).length).toBeGreaterThan(0)
    expect(screen.getByText(/Diversification and volatility vary by index/)).toBeInTheDocument()
    fireEvent.click(screen.getAllByText('Liquid / Money Market')[0])
    expect(screen.getByText(/Liquidity, duration, credit risk, and exit loads vary/)).toBeInTheDocument()
    expect(screen.queryByText(/Near-zero risk/)).not.toBeInTheDocument()
  })
})
