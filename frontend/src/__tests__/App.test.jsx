import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import App from '../App'
import { vi } from 'vitest'

// Mock all API-calling pages to avoid network calls
vi.mock('../lib/api', () => ({
  authenticatedFetch: vi.fn(),
  ensureGuestId: vi.fn().mockResolvedValue('guest.signature'),
  default: {
    get: vi.fn().mockRejectedValue(new Error('Not found')),
    post: vi.fn(),
    put: vi.fn(),
    delete: vi.fn(),
  },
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

vi.mock('react-helmet-async', () => ({
  Helmet: () => null,
  HelmetProvider: ({ children }) => children,
}))

vi.mock('../lib/firebase', () => ({
  auth: {},
  isFirebaseConfigured: false,
  signInWithProvider: vi.fn(),
  signInWithEmail: vi.fn(),
  signUpWithEmail: vi.fn(),
  sendMagicLink: vi.fn(),
  completeMagicLinkSignIn: vi.fn(),
  signOut: vi.fn(),
  getIdToken: vi.fn(),
}))

vi.mock('firebase/auth', () => ({
  onAuthStateChanged: vi.fn((auth, cb) => { cb(null); return vi.fn() }),
}))

vi.mock('../lib/analytics', () => ({
  trackPageView: vi.fn(),
  trackFundSearch: vi.fn(),
  trackFundView: vi.fn(),
  trackPortfolioAction: vi.fn(),
  trackAnalysisRun: vi.fn(),
  trackSuggestionsView: vi.fn(),
  trackLogin: vi.fn(),
  trackSignup: vi.fn(),
  trackLogout: vi.fn(),
  trackProfileUpdate: vi.fn(),
  trackDataRefresh: vi.fn(),
  trackThemeChange: vi.fn(),
  setUserProperties: vi.fn(),
  startPageTimer: vi.fn(),
  endPageTimer: vi.fn(),
  trackSectionView: vi.fn(),
  initScrollTracking: vi.fn(),
  flushScrollDepth: vi.fn(),
  trackFeatureUse: vi.fn(),
  trackValueMoment: vi.fn(),
  trackFunnelStep: vi.fn(),
  trackCompare: vi.fn(),
  trackScreenerFilter: vi.fn(),
  trackGlossaryTerm: vi.fn(),
  trackTooltipView: vi.fn(),
  trackError: vi.fn(),
  bumpSessionEngagement: vi.fn(),
  flushSessionEngagement: vi.fn(),
  trackShare: vi.fn(),
  trackExport: vi.fn(),
  trackChatInteraction: vi.fn(),
}))

describe('App', () => {
  it('renders without crashing', () => {
    render(<App />)
    expect(screen.getByText('Mutual Fund Assessor')).toBeInTheDocument()
  })

  it('renders navigation links', () => {
    render(<App />)
    expect(screen.getByText('Dashboard')).toBeInTheDocument()
    expect(screen.getByText('Profile')).toBeInTheDocument()
    expect(screen.getAllByText('Portfolio').length).toBeGreaterThanOrEqual(1)
    expect(screen.getByText('Find & Compare')).toBeInTheDocument()
    expect(screen.getByText('Health Check')).toBeInTheDocument()
    expect(screen.getByText('AI Insights')).toBeInTheDocument()
    expect(screen.getByText('Learn')).toBeInTheDocument()
  })

  it('renders the app title in header', () => {
    render(<App />)
    expect(screen.getByText('Mutual Fund Assessor')).toBeInTheDocument()
  })
})
