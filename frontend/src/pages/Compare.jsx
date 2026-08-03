import { useState } from 'react'
import api from '../lib/api'
import { useToast } from '../lib/ToastContext'
import { SkeletonTable } from '../components/Skeleton'
import MarketDisclaimer from '../components/MarketDisclaimer'
import { trackCompare, bumpSessionEngagement } from '../lib/analytics'
import JargonTip from '../components/JargonTip'
import SEO from '../components/SEO'
import FundToolTabs from '../components/FundToolTabs'
import ScoringEngineNote from '../components/ScoringEngineNote'
import { areScoresComparable, getBestIdx, normalizeMaxDrawdown } from '../lib/compare'

export default function Compare() {
  const [searchQuery, setSearchQuery] = useState('')
  const [searchResults, setSearchResults] = useState([])
  const [selected, setSelected] = useState([])
  const [comparison, setComparison] = useState(null)
  const [loading, setLoading] = useState(false)
  const { error: showError } = useToast()

  const search = async (q) => {
    setSearchQuery(q)
    if (q.length < 2) return setSearchResults([])
    try {
      // Search live AMFI API for exhaustive fund list (not just cached)
      const res = await api.get('/funds/search-live', { params: { q } })
      setSearchResults(res.data ?? [])
    } catch { showError("Failed to search funds") }
  }

  const addFund = (fund) => {
    if (selected.length >= 5 || selected.find(f => f.scheme_code === fund.scheme_code)) return
    setSelected([...selected, fund])
    setSearchQuery('')
    setSearchResults([])
  }

  const removeFund = (code) => setSelected(selected.filter(f => f.scheme_code !== code))

  const compare = async () => {
    if (selected.length < 2) return
    setLoading(true)
    try {
      const res = await api.post('/funds/compare', { scheme_codes: selected.map(f => f.scheme_code) })
      setComparison(res.data)
      trackCompare(selected.map(f => f.scheme_name || f.scheme_code), selected.length)
      bumpSessionEngagement()
    } catch { showError("Comparison failed — try again") } finally { setLoading(false) }
  }

  const metrics = [
    ['Category', f => f.category, false],
    ['NAV', f => f.nav, false, true, 'nav'],
    ['Expense Ratio', f => f.expense_ratio, true, false, 'expense_ratio'],
    ['AUM (Cr)', f => f.aum_cr, false, true, 'aum'],
    ['1Y Return', f => f.returns?.['1Y'], true, true, 'cagr'],
    ['3Y Return', f => f.returns?.['3Y'], true, true, 'cagr'],
    ['5Y Return', f => f.returns?.['5Y'], true, true, 'cagr'],
    ['Sharpe Ratio', f => f.risk_metrics?.sharpe_ratio, true, true, 'sharpe'],
    ['Max Drawdown', f => normalizeMaxDrawdown(f.risk_metrics?.max_drawdown), true, true, 'max_drawdown'],
    ['ML Score', f => f.score?.overall, true, true, 'ml_score'],
    ['Verdict', f => f.score?.verdict, false],
    ['Fund Manager', f => f.fund_manager, false],
  ]

  return (
    <div className="max-w-6xl mx-auto p-4">
      <SEO path="/compare" />
      <h1 className="text-2xl font-bold mb-1" style={{ color: 'var(--text-primary)' }}>🔍 Find &amp; Compare Funds</h1>
      <p className="mb-4" style={{ color: 'var(--text-secondary)' }}>Select 2-5 funds to compare side by side.</p>

      <div className="mb-4"><FundToolTabs /></div>
      <ScoringEngineNote className="mb-4" />

      <div className="mb-4" role="combobox" aria-expanded={searchResults.length > 0} aria-haspopup="listbox">
        <input value={searchQuery} onChange={e => search(e.target.value)}
          placeholder="Search funds to compare..."
          aria-label="Search mutual funds to compare"
          onFocus={() => { if (searchQuery.trim().length >= 2 && searchResults.length === 0) search(searchQuery) }}
          onBlur={() => setTimeout(() => setSearchResults([]), 150)}
          onKeyDown={e => { if (e.key === 'Escape') setSearchResults([]) }}
          className="w-full p-3 border rounded-lg" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)', color: 'var(--text-primary)' }} />
        {searchResults.length > 0 && (
          <div className="border rounded-lg mt-1 max-h-48 overflow-y-auto" role="listbox" style={{ backgroundColor: 'var(--card-bg)' }}>
            {searchResults.slice(0, 8).map(f => (
              <div key={f.scheme_code} onClick={() => addFund(f)}
                role="option" tabIndex={0} aria-selected={false}
                onKeyDown={e => e.key === 'Enter' && addFund(f)}
                className="p-2 cursor-pointer text-sm transition-colors"
                style={{ borderBottom: '1px solid var(--border-primary)' }}
                onMouseEnter={e => e.currentTarget.style.backgroundColor = 'rgba(59,130,246,0.06)'}
                onMouseLeave={e => e.currentTarget.style.backgroundColor = 'transparent'}>
                {f.scheme_name}
              </div>
            ))}
          </div>
        )}
      </div>

      <div className="flex flex-wrap gap-2 mb-4">
        {selected.map(f => (
          <span key={f.scheme_code} className="px-3 py-1 rounded-full text-sm flex items-center gap-1" style={{ backgroundColor: 'rgba(59,130,246,0.1)', color: 'var(--text-primary)' }}>
            {f.scheme_name?.substring(0, 35)}…
            <button onClick={() => removeFund(f.scheme_code)} className="text-red-500 ml-1" aria-label={`Remove ${f.scheme_name}`}>×</button>
          </span>
        ))}
        {selected.length > 1 && (
          <button onClick={() => setSelected([])} className="text-sm underline" style={{ color: 'var(--text-error, #dc2626)' }}>
            Clear All
          </button>
        )}
      </div>

      {selected.length >= 2 && (
        <button onClick={compare} disabled={loading} aria-label="Compare selected funds"
          className="bg-blue-600 text-white px-6 py-2 rounded-lg hover:bg-blue-700 disabled:opacity-50 mb-4">
          {loading ? 'Comparing…' : 'Compare Funds'}
        </button>
      )}

      {loading && !comparison && <SkeletonTable rows={10} cols={4} />}

      {comparison?.funds && (
        <div className="overflow-x-auto overflow-y-visible rounded-lg border" style={{ borderColor: 'var(--border-primary)' }}>
          <table className="w-full text-sm border-collapse" role="table">
            <thead>
              <tr style={{ backgroundColor: 'var(--card-bg-hover)' }}>
                <th className="p-3 text-left sticky left-0 min-w-[120px] z-10" style={{ backgroundColor: 'var(--card-bg-hover)' }}>Metric</th>
                {comparison.funds.map(f => (
                  <th key={f.scheme_code} className="p-3 text-center text-xs" title={f.scheme_name}>
                    {f.scheme_name?.substring(0, 40)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {metrics.map(([label, getter, isNumeric, higherIsBetter, jargon]) => {
                const values = comparison.funds.map(getter)
                const bestIdx = isNumeric && (label !== 'ML Score' || areScoresComparable(comparison.funds))
                  ? getBestIdx(values, higherIsBetter)
                  : -1
                return (
                  <tr key={label} className="border-b">
                    <td className="p-3 font-medium sticky left-0 z-10" style={{ backgroundColor: 'var(--card-bg)' }}>
                      {jargon ? <JargonTip term={jargon} inline>{label}</JargonTip> : label}
                    </td>
                    {comparison.funds.map((f, idx) => {
                      const val = getter(f)
                      const display = val != null && !(typeof val === 'number' && isNaN(val))
                        ? (typeof val === 'number' ? (label.includes('Ratio') ? val.toFixed(2) : label === 'ML Score' ? val.toFixed(1) : label.includes('Return') || label === 'Max Drawdown' ? `${val.toFixed(2)}%` : label === 'NAV' ? `₹${val.toFixed(2)}` : label.includes('AUM') ? `₹${val.toLocaleString('en-IN')} Cr` : label.includes('Expense') ? `${val.toFixed(2)}%` : val) : val)
                        : 'N/A'
                      return (
                        <td key={f.scheme_code}
                          className={`p-3 text-center ${idx === bestIdx ? 'font-semibold' : ''}`}
                          style={idx === bestIdx ? { backgroundColor: 'rgba(22,163,74,0.1)', color: '#15803d' } : {}}>
                          {display} {idx === bestIdx && isNumeric && '🏆'}
                        </td>
                      )
                    })}
                  </tr>
                )
              })}
            </tbody>
          </table>
          {!areScoresComparable(comparison.funds) && (
            <p className="border-t px-4 py-3 text-xs" style={{ borderColor: 'var(--border-primary)', color: 'var(--text-secondary)' }}>
              ML scores use category-specific expectations, so no score winner is highlighted unless every fund has the same known category.
            </p>
          )}
        </div>
      )}
      <MarketDisclaimer compact />
    </div>
  )
}
