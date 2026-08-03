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

vi.mock('../lib/analytics', () => ({
  trackSuggestionsView: vi.fn(),
  trackFunnelStep: vi.fn(),
  bumpSessionEngagement: vi.fn(),
  trackPageView: vi.fn(),
  startPageTimer: vi.fn(),
  endPageTimer: vi.fn(),
  initScrollTracking: vi.fn(),
  flushScrollDepth: vi.fn(),
}))

vi.mock('../lib/AuthContext', () => ({
  useAuth: () => ({ user: null }),
}))

import Suggestions from '../pages/Suggestions'
import { getWeakestFundPresentation } from '../lib/suggestionPresentation'

function renderSuggestions() {
  return render(
    <MemoryRouter>
      <Suggestions />
    </MemoryRouter>
  )
}

describe('Suggestions', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    sessionStorage.clear()
  })

  it('renders page heading', () => {
    renderSuggestions()
    expect(screen.getByText('AI Insights')).toBeInTheDocument()
  })

  it('renders description text', () => {
    renderSuggestions()
    expect(screen.getByText('Personalized recommendations to optimize your portfolio.')).toBeInTheDocument()
  })

  it('renders get recommendations button', () => {
    renderSuggestions()
    expect(screen.getAllByRole('button', { name: /Get Recommendations/ }).length).toBeGreaterThanOrEqual(1)
  })

  it('does not expose a misleading force refresh button', () => {
    renderSuggestions()
    expect(screen.queryByText('🔄 Force Refresh')).not.toBeInTheDocument()
  })

  it('does not recommend switching a fund above the replacement threshold', () => {
    const presentation = getWeakestFundPresentation(5.7)

    expect(presentation.label).toBe('Monitor')
    expect(presentation.action).toBe('Review periodically')
    expect(presentation.needsSwitch).toBe(false)
  })

  it('reserves switch guidance for scores below 4.5', () => {
    const presentation = getWeakestFundPresentation(4.4)

    expect(presentation.label).toBe('Needs Attention')
    expect(presentation.action).toBe('Consider switching')
    expect(presentation.needsSwitch).toBe(true)
  })

  it('presents an empty portfolio as a fresh start instead of healthy diversification', () => {
    sessionStorage.setItem('suggestions_data', JSON.stringify({
      summary: "You have Rs10,000/month to invest. Here's your recommended portfolio.",
      summary_data: { no_holdings: true },
      rebalancing: [],
      new_fund_suggestions: [],
      sip_optimization: [],
      sip_context: {
        ideal_plan_risk_profile: 'moderate',
        ideal_sip_plan: [],
      },
      top_picks: {},
      goal_progress: [],
    }))

    renderSuggestions()

    expect(screen.getByText('Fresh Start Plan')).toBeInTheDocument()
    expect(screen.getByText('2. Review the starter SIP')).toBeInTheDocument()
    expect(screen.queryByText('Review Weakest Fund')).not.toBeInTheDocument()
    expect(screen.queryByText(/good category coverage/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/low overlap/i)).not.toBeInTheDocument()
    expect(screen.queryByText('🎯 Fill Portfolio Gaps')).not.toBeInTheDocument()
  })
})
