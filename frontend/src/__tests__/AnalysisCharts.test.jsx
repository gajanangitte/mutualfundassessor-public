import { render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

vi.mock('recharts', () => ({
  ResponsiveContainer: ({ children }) => <div>{children}</div>,
  PieChart: ({ children }) => <div>{children}</div>,
  Pie: ({ children }) => <div>{children}</div>,
  Cell: () => null,
  BarChart: ({ children }) => <div>{children}</div>,
  Bar: () => null,
  XAxis: () => null,
  YAxis: () => null,
  CartesianGrid: () => null,
  Tooltip: () => null,
  ScatterChart: ({ children }) => <div>{children}</div>,
  Scatter: () => null,
  AreaChart: ({ children }) => <div>{children}</div>,
  Area: () => null,
}))

import { SectorPie } from '../components/analysis/AnalysisCharts'

describe('SectorPie', () => {
  it('does not treat unclassified portfolio coverage as sector concentration', () => {
    render(
      <SectorPie sectors={[
        { sector: 'Financial Services', percentage: 30 },
        { sector: 'Unclassified', percentage: 40 },
      ]} inferred />,
    )

    expect(screen.queryByText(/sector concentration above 30%/i)).not.toBeInTheDocument()
  })

  it('still warns when an actual sector exceeds 30 percent', () => {
    render(
      <SectorPie sectors={[
        { sector: 'Financial Services', percentage: 35 },
        { sector: 'Unclassified', percentage: 40 },
      ]} inferred />,
    )

    expect(screen.getByText(/sector concentration above 30%/i)).toBeInTheDocument()
  })
})
