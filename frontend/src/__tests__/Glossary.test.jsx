import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it, vi } from 'vitest'

vi.mock('react-helmet-async', () => ({
  Helmet: () => null,
  HelmetProvider: ({ children }) => children,
}))

vi.mock('../lib/analytics', () => ({
  trackGlossaryTerm: vi.fn(),
  bumpSessionEngagement: vi.fn(),
  trackPageView: vi.fn(),
  startPageTimer: vi.fn(),
  endPageTimer: vi.fn(),
  initScrollTracking: vi.fn(),
  flushScrollDepth: vi.fn(),
}))

vi.mock('recharts', () => ({
  BarChart: ({ children }) => <div>{children}</div>,
  Bar: () => null,
  LineChart: ({ children }) => <div>{children}</div>,
  Line: () => null,
  XAxis: () => null,
  YAxis: () => null,
  CartesianGrid: () => null,
  ResponsiveContainer: ({ children }) => <div>{children}</div>,
  Cell: () => null,
}))

import Glossary from '../pages/Glossary'

function renderGlossary() {
  return render(
    <MemoryRouter>
      <Glossary />
    </MemoryRouter>
  )
}

describe('Glossary', () => {
  it('renders the page heading', () => {
    renderGlossary()
    expect(screen.getByText('Learn')).toBeInTheDocument()
  })

  it('renders all glossary categories', () => {
    renderGlossary()
    expect(screen.getByText(/Basic Terms/)).toBeInTheDocument()
    expect(screen.getByText(/Returns — How to/)).toBeInTheDocument()
    expect(screen.getByText(/Risk Metrics/)).toBeInTheDocument()
    expect(screen.getByText(/Fund Manager — Who/)).toBeInTheDocument()
    expect(screen.getByText(/Costs — The Silent/)).toBeInTheDocument()
    expect(screen.getByText(/Portfolio — The Big/)).toBeInTheDocument()
    expect(screen.getByText(/Tax — Keep/)).toBeInTheDocument()
    expect(screen.getByText(/Goal-Based/)).toBeInTheDocument()
  })

  it('renders the search input', () => {
    renderGlossary()
    expect(screen.getByPlaceholderText('Search terms…')).toBeInTheDocument()
  })

  it('filters terms by search query', async () => {
    const user = userEvent.setup()
    renderGlossary()
    await user.type(screen.getByPlaceholderText('Search terms…'), 'NAV')
    expect(screen.getByText(/NAV \(Net Asset Value\)/)).toBeInTheDocument()
  })

  it('shows "no results" for unknown search', async () => {
    const user = userEvent.setup()
    renderGlossary()
    await user.type(screen.getByPlaceholderText('Search terms…'), 'xyznonexistent')
    expect(screen.getByText('No terms match your search.')).toBeInTheDocument()
  })

  it('shows terms within expanded categories', () => {
    renderGlossary()
    expect(screen.getByText('SIP (Systematic Investment Plan)')).toBeInTheDocument()
    expect(screen.getByText('CAGR (Compound Annual Growth Rate)')).toBeInTheDocument()
    expect(screen.getByText('Sharpe Ratio')).toBeInTheDocument()
  })
})
