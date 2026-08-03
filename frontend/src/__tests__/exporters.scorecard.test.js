import { describe, it, expect } from 'vitest'
import { fundScorecardModel, verdictColor, VERDICT_COLORS } from '../lib/exporters'

describe('verdictColor', () => {
  it('maps known verdicts to the Explorer palette', () => {
    expect(verdictColor('Excellent')).toBe(VERDICT_COLORS.Excellent)
    expect(verdictColor('Good')).toBe('#047857')
    expect(verdictColor('Average')).toBe('#a16207')
    expect(verdictColor('Below Average')).toBe('#c2410c')
    expect(verdictColor('Insufficient Data')).toBe('#6b7280')
  })

  it('falls back to red for unknown or poor verdicts', () => {
    expect(verdictColor('Poor')).toBe('#b91c1c')
    expect(verdictColor(undefined)).toBe('#b91c1c')
  })
})

describe('fundScorecardModel', () => {
  const fund = {
    scheme_name: 'Parag Parikh Flexi Cap Fund - Direct Growth',
    scheme_code: 122639,
    category: 'Flexi Cap',
    sub_category: 'Equity',
    return_1y: 18.42,
    return_3y: 21.1,
    return_5y: 24.9,
    expense_ratio: 0.63,
    aum_cr: 128966,
    max_drawdown: -31.2,
  }
  const rating = { overall_score: 8.14, verdict: 'Excellent' }

  it('formats score, verdict, name, and category', () => {
    const m = fundScorecardModel(fund, rating)
    expect(m.scoreText).toBe('8.1')
    expect(m.hasScore).toBe(true)
    expect(m.verdict).toBe('Excellent')
    expect(m.verdictColor).toBe('#15803d')
    expect(m.name).toContain('Parag Parikh')
    expect(m.category).toBe('Flexi Cap · Equity')
  })

  it('signs returns and formats the metric grid', () => {
    const m = fundScorecardModel(fund, rating)
    const byLabel = Object.fromEntries(m.metrics.map((x) => [x.label, x]))
    expect(byLabel['1Y Return'].value).toBe('+18.4%')
    expect(byLabel['1Y Return'].tone).toBe('pos')
    expect(byLabel['3Y Return (p.a.)'].value).toBe('+21.1%')
    expect(byLabel['Expense Ratio'].value).toBe('0.63%')
    expect(byLabel['AUM'].value).toContain('₹')
    expect(byLabel['AUM'].value).toContain('Cr')
    expect(byLabel['Max Loss (drawdown)'].value).toBe('-31.2%')
    expect(byLabel['Max Loss (drawdown)'].tone).toBe('neg')
  })

  it('marks negative returns with a neg tone', () => {
    const m = fundScorecardModel({ ...fund, return_1y: -5.3 }, rating)
    const r1 = m.metrics.find((x) => x.label === '1Y Return')
    expect(r1.value).toBe('-5.3%')
    expect(r1.tone).toBe('neg')
  })

  it('never fabricates a score for Insufficient Data', () => {
    const m = fundScorecardModel(fund, { verdict: 'Insufficient Data', overall_score: null })
    expect(m.scoreText).toBe('—')
    expect(m.hasScore).toBe(false)
    expect(m.verdictColor).toBe('#6b7280')
  })

  it('handles a missing rating and missing metrics gracefully', () => {
    const m = fundScorecardModel({ scheme_name: 'X Fund' }, {})
    expect(m.name).toBe('X Fund')
    expect(m.hasScore).toBe(false)
    expect(m.verdict).toBe('Not yet rated')
    const r1 = m.metrics.find((x) => x.label === '1Y Return')
    expect(r1.value).toBe('—')
    expect(r1.tone).toBe('neutral')
    const aum = m.metrics.find((x) => x.label === 'AUM')
    expect(aum.value).toBe('—')
  })

  it('defaults the name when none is supplied', () => {
    const m = fundScorecardModel({}, {})
    expect(m.name).toBe('Mutual Fund')
    expect(m.category).toBe('')
  })
})
