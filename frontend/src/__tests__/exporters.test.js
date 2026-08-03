import { describe, it, expect, vi, beforeEach } from 'vitest'
import {
  csvCell, buildCSV, holdingsToCSV, portfolioSummary,
  downloadText, exportHoldingsCSV, exportTableCSV, portfolioReportHTML,
} from '../lib/exporters'

const HOLDINGS = [
  { scheme_code: '122639', scheme_name: 'Parag Parikh Flexi Cap', category: 'Flexi Cap', units: 100, invested_amount: 50000, current_nav: 90, current_value: 9000, is_sip: false, purchase_nav: 60, purchase_date: '2024-01-15T00:00:00' },
  { scheme_code: '120503', scheme_name: 'HDFC Mid-Cap, Direct', category: 'Mid Cap', units: 50, invested_amount: 40000, current_value: 55000, is_sip: true, sip_amount: 5000 },
]

describe('csvCell', () => {
  it('passes through plain values', () => {
    expect(csvCell('hello')).toBe('hello')
    expect(csvCell(42)).toBe('42')
  })
  it('returns empty for null/undefined', () => {
    expect(csvCell(null)).toBe('')
    expect(csvCell(undefined)).toBe('')
  })
  it('quotes values containing commas, quotes, or newlines', () => {
    expect(csvCell('HDFC Mid-Cap, Direct')).toBe('"HDFC Mid-Cap, Direct"')
    expect(csvCell('a"b')).toBe('"a""b"')
    expect(csvCell('line1\nline2')).toBe('"line1\nline2"')
  })
})

describe('buildCSV', () => {
  it('builds a CSV with header and rows', () => {
    const csv = buildCSV(['A', 'B'], [[1, 2], [3, 4]])
    expect(csv).toBe('A,B\r\n1,2\r\n3,4')
  })
  it('escapes cells with commas', () => {
    const csv = buildCSV(['Name'], [['a,b']])
    expect(csv).toBe('Name\r\n"a,b"')
  })
})

describe('holdingsToCSV', () => {
  it('includes a header row with expected columns', () => {
    const csv = holdingsToCSV(HOLDINGS)
    const header = csv.split('\r\n')[0]
    expect(header).toContain('Scheme Code')
    expect(header).toContain('Invested Amount')
    expect(header).toContain('Gain %')
  })
  it('produces one row per holding plus header', () => {
    const lines = holdingsToCSV(HOLDINGS).split('\r\n')
    expect(lines.length).toBe(3)
  })
  it('computes gain from current_value when present', () => {
    const csv = holdingsToCSV([HOLDINGS[1]])
    // invested 40000, current 55000 -> gain 15000, 37.5%
    expect(csv).toContain('15000')
    expect(csv).toContain('37.5')
  })
  it('computes current value from nav*units when current_value absent', () => {
    const csv = holdingsToCSV([{ scheme_code: 'X', scheme_name: 'Y', units: 10, invested_amount: 800, current_nav: 100 }])
    // current value = 100*10 = 1000, gain = 200
    expect(csv).toContain('1000')
    expect(csv).toContain('200')
  })
  it('escapes a fund name containing a comma', () => {
    const csv = holdingsToCSV([HOLDINGS[1]])
    expect(csv).toContain('"HDFC Mid-Cap, Direct"')
  })
  it('marks SIP vs Lumpsum', () => {
    const csv = holdingsToCSV(HOLDINGS)
    expect(csv).toContain('Lumpsum')
    expect(csv).toContain('SIP')
  })
  it('handles empty holdings gracefully', () => {
    const csv = holdingsToCSV([])
    expect(csv.split('\r\n').length).toBe(1)  // header only
  })
})

describe('portfolioSummary', () => {
  it('sums invested and current values', () => {
    const s = portfolioSummary(HOLDINGS)
    expect(s.fundCount).toBe(2)
    expect(s.totalInvested).toBe(90000)
    expect(s.totalCurrent).toBe(64000)   // 9000 + 55000
    expect(s.gain).toBe(-26000)
    expect(s.gainPct).toBeCloseTo(-28.89, 1)
  })
  it('falls back to invested when no NAV/value', () => {
    const s = portfolioSummary([{ invested_amount: 1000 }])
    expect(s.totalCurrent).toBe(1000)
    expect(s.gain).toBe(0)
  })
  it('handles empty portfolio', () => {
    const s = portfolioSummary([])
    expect(s).toMatchObject({ fundCount: 0, totalInvested: 0, gainPct: 0 })
  })
})

describe('portfolioReportHTML', () => {
  it('includes summary cards and a holdings table', () => {
    const html = portfolioReportHTML(HOLDINGS)
    expect(html).toContain('Total Invested')
    expect(html).toContain('Holdings (2)')
    expect(html).toContain('Parag Parikh Flexi Cap')
  })
})

describe('download side-effects (jsdom)', () => {
  let clickSpy
  beforeEach(() => {
    clickSpy = vi.fn()
    // jsdom lacks these — stub them
    global.URL.createObjectURL = vi.fn(() => 'blob:mock')
    global.URL.revokeObjectURL = vi.fn()
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(clickSpy)
  })

  it('downloadText triggers an anchor click with a download attribute', () => {
    downloadText('test.csv', 'a,b\n1,2')
    expect(clickSpy).toHaveBeenCalledTimes(1)
    expect(global.URL.createObjectURL).toHaveBeenCalled()
  })

  it('exportHoldingsCSV returns the CSV and triggers a download', () => {
    const csv = exportHoldingsCSV(HOLDINGS)
    expect(csv).toContain('Scheme Code')
    expect(clickSpy).toHaveBeenCalledTimes(1)
  })

  it('exportTableCSV builds and downloads a generic table', () => {
    const csv = exportTableCSV('x.csv', ['H1', 'H2'], [['a', 'b']])
    expect(csv).toBe('H1,H2\r\na,b')
    expect(clickSpy).toHaveBeenCalledTimes(1)
  })
})
