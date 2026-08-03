import { describe, it, expect } from 'vitest'
import { computeSip } from '../lib/sip'

describe('computeSip', () => {
  it('totals the exact amount invested for a level SIP', () => {
    const { totalInvested } = computeSip({ sip: 5000, ret: 12, years: 10, stepUp: 0 })
    // 5000 x 12 months x 10 years, no step-up
    expect(totalInvested).toBe(5000 * 12 * 10)
  })

  it('grows the corpus above the amount invested with positive returns', () => {
    const { totalInvested, corpusWithStep, wealthGained } = computeSip({ sip: 5000, ret: 12, years: 10, stepUp: 0 })
    expect(corpusWithStep).toBeGreaterThan(totalInvested)
    expect(wealthGained).toBe(corpusWithStep - totalInvested)
  })

  it('keeps corpus equal to invested when the return is zero', () => {
    const { totalInvested, corpusWithStep, wealthGained } = computeSip({ sip: 1000, ret: 0, years: 5, stepUp: 0 })
    expect(corpusWithStep).toBe(totalInvested)
    expect(wealthGained).toBe(0)
  })

  it('invests more (and ends larger) with a step-up than without', () => {
    const stepped = computeSip({ sip: 5000, ret: 12, years: 15, stepUp: 10 })
    const level = computeSip({ sip: 5000, ret: 12, years: 15, stepUp: 0 })
    expect(stepped.totalInvested).toBeGreaterThan(level.totalInvested)
    expect(stepped.corpusWithStep).toBeGreaterThan(level.corpusWithStep)
    // The no-step-up corpus is identical regardless of the step-up input
    expect(stepped.corpusNoStep).toBe(level.corpusWithStep)
  })

  it('returns one chart point per year', () => {
    const { chartData } = computeSip({ sip: 5000, ret: 12, years: 20, stepUp: 5 })
    expect(chartData).toHaveLength(20)
    expect(chartData[0].year).toBe(1)
    expect(chartData[19].year).toBe(20)
    // Corpus should be monotonically non-decreasing year over year
    for (let i = 1; i < chartData.length; i++) {
      expect(chartData[i].value).toBeGreaterThanOrEqual(chartData[i - 1].value)
    }
  })

  it('guards against blank or invalid inputs', () => {
    const { totalInvested, corpusWithStep } = computeSip({ sip: '', ret: '', years: '', stepUp: '' })
    expect(totalInvested).toBe(0)
    expect(corpusWithStep).toBe(0)
  })

  it('computes a lumpsum corpus from the total invested amount', () => {
    const { totalInvested, lumpsumCorpus } = computeSip({ sip: 10000, ret: 12, years: 10, stepUp: 0 })
    const expected = Math.round(totalInvested * Math.pow(1.12, 10))
    expect(lumpsumCorpus).toBe(expected)
  })
})
