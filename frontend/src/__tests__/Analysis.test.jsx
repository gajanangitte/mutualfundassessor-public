import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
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

const authState = vi.hoisted(() => ({
  user: null,
  profile: null,
  guestId: 'guest.signature',
}))

vi.mock('../lib/AuthContext', () => ({
  useAuth: () => authState,
}))

vi.mock('../lib/analytics', () => ({
  trackAnalysisRun: vi.fn(),
  trackSectionView: vi.fn(),
  trackValueMoment: vi.fn(),
  trackFunnelStep: vi.fn(),
  bumpSessionEngagement: vi.fn(),
  trackPageView: vi.fn(),
  startPageTimer: vi.fn(),
  endPageTimer: vi.fn(),
  initScrollTracking: vi.fn(),
  flushScrollDepth: vi.fn(),
}))

vi.mock('recharts', () => ({
  ResponsiveContainer: ({ children }) => <div>{children}</div>,
  ScatterChart: ({ children }) => <div>{children}</div>,
  Scatter: () => null,
  XAxis: () => null,
  YAxis: () => null,
  CartesianGrid: () => null,
  Tooltip: () => null,
  Legend: () => null,
  RadarChart: ({ children }) => <div>{children}</div>,
  Radar: () => null,
  PolarGrid: () => null,
  PolarAngleAxis: () => null,
  PolarRadiusAxis: () => null,
}))

import Analysis from '../pages/Analysis'
import api from '../lib/api'
import ForwardScenarioGrid from '../components/analysis/ForwardScenarioGrid'

function renderAnalysis() {
  return render(
    <MemoryRouter>
      <Analysis />
    </MemoryRouter>
  )
}

describe('Analysis', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    authState.user = null
    authState.profile = null
    authState.guestId = 'guest.signature'
    localStorage.clear()
    sessionStorage.clear()
  })

  it('renders page heading', () => {
    renderAnalysis()
    expect(screen.getByText('📊 Health Check')).toBeInTheDocument()
  })

  it('renders the run analysis button', () => {
    renderAnalysis()
    expect(screen.getByText('🚀 Run Full Analysis')).toBeInTheDocument()
  })

  it('shows market disclaimer', () => {
    renderAnalysis()
    expect(screen.getAllByText(/past performance/i).length).toBeGreaterThanOrEqual(1)
  })

  it('does not restore legacy unowned analysis data', () => {
    sessionStorage.setItem('analysis_data', JSON.stringify({ diversification_score: 95 }))

    renderAnalysis()

    expect(screen.queryByText('📄 Download CSV')).not.toBeInTheDocument()
  })

  it('hides cached analysis immediately when the account changes', () => {
    authState.user = { uid: 'user-a' }
    sessionStorage.setItem('analysis_data:user-a', JSON.stringify({
      diversification_score: 75,
      overlap_warnings: [],
      sector_concentration: { sectors: [], warnings: [] },
      market_cap_distribution: {},
      risk_return_profile: [],
      goal_alignment: {},
      fund_assessments: [],
      warnings: [],
    }))
    const view = renderAnalysis()
    expect(screen.getByText('📄 Download CSV')).toBeInTheDocument()

    authState.user = { uid: 'user-b' }
    view.rerender(
      <MemoryRouter>
        <Analysis />
      </MemoryRouter>
    )

    expect(screen.queryByText('📄 Download CSV')).not.toBeInTheDocument()
  })

  it('shows incomplete portfolio health coverage instead of hiding unscored funds', async () => {
    api.post.mockResolvedValue({
      data: {
        health: 'Excellent',
        health_score: 95,
        health_confidence: 'Low',
        total_alerts: 0,
        analysis_coverage: {
          total_funds: 2,
          scored_funds: 1,
          insufficient_data_funds: 1,
          fund_coverage_pct: 50,
          value_coverage_pct: 10,
          metric_coverage_pct: 8.3,
        },
        momentum_alerts: [],
        tax_harvest_suggestions: [],
        manager_alerts: [],
        er_alerts: [],
        peer_rankings: [],
        fund_scores: [
          {
            scheme_code: 'A',
            scheme_name: 'Scored Fund',
            score: 80,
            recommendation: 'Buy',
            peer_tier: 'Top Tier',
            flags: [],
            analysis_status: 'scored',
          },
          {
            scheme_code: 'B',
            scheme_name: 'Unknown Fund',
            score: null,
            recommendation: null,
            peer_tier: 'Unranked',
            flags: ['No comparable peer cohort is available for this holding.'],
            analysis_status: 'insufficient_data',
          },
        ],
      },
    })
    const user = userEvent.setup()

    renderAnalysis()
    await user.click(screen.getByText('Portfolio Health Check'))

    expect(await screen.findByText('Low confidence health result')).toBeInTheDocument()
    expect(screen.getByText(/1 of 2 holdings scored/)).toBeInTheDocument()
    expect(screen.getByText('Unknown Fund')).toBeInTheDocument()
    expect(screen.getByText('Insufficient data')).toBeInTheDocument()
    expect(screen.queryByText('Your portfolio is in great shape!')).not.toBeInTheDocument()
  })

  it('separates conditional macro scenarios from event predictions', () => {
    render(<ForwardScenarioGrid scenarios={[{
      scenario_id: 'tariff_escalation',
      name: 'Global tariff escalation',
      description: 'Conditional sensitivity to broad tariff increases.',
      horizon: '6-18 months',
      impact_range_pct: { low: -12, mid: -5, high: 1 },
      exposure_confidence: 'Low',
      transmission_channels: ['Export demand', 'Imported inputs'],
      calibrated_probability: null,
      probability_status: 'not_estimated',
    }]} />)

    expect(screen.getByText('🔭 Forward-looking what-if scenarios')).toBeInTheDocument()
    expect(screen.getByText('Global tariff escalation')).toBeInTheDocument()
    expect(screen.getByText('-12.0% to 1.0%')).toBeInTheDocument()
    expect(screen.getByText(/not event probabilities or return forecasts/i)).toBeInTheDocument()
  })
})
