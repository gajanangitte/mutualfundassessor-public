import { useState } from 'react'
import api from '../lib/api'
import SEO from '../components/SEO'
import SEBIDisclaimer from '../components/SEBIDisclaimer'
import ScoringEngineNote from '../components/ScoringEngineNote'
import FundLink from '../components/FundLink'
import MarketDisclaimer from '../components/MarketDisclaimer'

// Unified category metadata: icon, label, description, color
const CATEGORY_META = {
  large_cap:          { icon: '🏢', label: 'Large Cap', desc: 'Top 100 companies by market cap. Stable blue-chips like Reliance, TCS, HDFC Bank. Lower risk, steady growth.', accent: '#3b82f6', rgb: '59,130,246' },
  mid_cap:            { icon: '📈', label: 'Mid Cap', desc: 'Companies ranked 101–250. Higher growth potential than large caps but more volatile. Sweet spot of risk-reward.', accent: '#8b5cf6', rgb: '139,92,246' },
  small_cap:          { icon: '🚀', label: 'Small Cap', desc: 'Companies ranked 251+. Highest growth potential but most volatile. Can double or halve in a year.', accent: '#f97316', rgb: '249,115,22' },
  flexi_cap:          { icon: '🔀', label: 'Flexi Cap', desc: 'Fund manager picks freely across large, mid, and small caps. No minimum allocation rules. Maximum flexibility.', accent: '#06b6d4', rgb: '6,182,212' },
  multi_cap:          { icon: '🎯', label: 'Multi Cap', desc: 'SEBI mandates minimum 25% each in large, mid, and small caps. Guaranteed diversification across market segments.', accent: '#14b8a6', rgb: '20,184,166' },
  large_mid_cap:      { icon: '⚡', label: 'Large & Mid Cap', desc: 'Minimum 35% each in large and mid caps. Balanced exposure to stability and growth.', accent: '#6366f1', rgb: '99,102,241' },
  elss:               { icon: '🧾', label: 'ELSS (Tax Saver)', desc: 'Save up to ₹46,800/yr in tax under Section 80C. 3-year lock-in — shortest among tax-saving options.', accent: '#10b981', rgb: '16,185,129' },
  value:              { icon: '💎', label: 'Value / Contra', desc: 'Buy undervalued stocks others overlook. Contrarian bets that pay off over long cycles. Needs patience.', accent: '#a855f7', rgb: '168,85,247' },
  dividend_yield:     { icon: '💸', label: 'Dividend Yield', desc: 'Invest in high-dividend stocks for regular income. Lower growth but steady cash flows.', accent: '#d946ef', rgb: '217,70,239' },
  focused:            { icon: '🔬', label: 'Focused', desc: 'Maximum 30 stocks. High-conviction bets by the fund manager. Concentrated = higher risk but potential for alpha.', accent: '#0ea5e9', rgb: '14,165,233' },
  sectoral:           { icon: '🏭', label: 'Sectoral / Thematic', desc: 'Bet on specific sectors (IT, pharma, infra) or themes (ESG, digital, consumption). Cyclical — timing matters.', accent: '#ec4899', rgb: '236,72,153' },
  index_broad:        { icon: '📈', label: 'Broad Equity Index', desc: 'Broad benchmarks such as Nifty 50, Sensex, Nifty Next 50, and Nifty 100/200/500. Diversification and volatility vary by index; compare methodology, tracking error, and cost.', accent: '#3b82f6', rgb: '59,130,246' },
  index:              { icon: '📊', label: 'Thematic / Sectoral Index', desc: 'Passively track specific sectors (pharma, auto, IT), factors (momentum, value), or market segments (midcap, smallcap).', accent: '#6366f1', rgb: '99,102,241' },
  international:      { icon: '🌍', label: 'International', desc: 'Invest in US (S&P 500, NASDAQ), global, or emerging markets. Rupee depreciation = bonus returns.', accent: '#22c55e', rgb: '34,197,94' },
  gold:               { icon: '✨', label: 'Gold', desc: 'Digital gold exposure via ETFs/FoFs. Safe haven during market crashes. No storage hassles, no making charges.', accent: '#eab308', rgb: '234,179,8' },
  silver:             { icon: '🪙', label: 'Silver', desc: 'Silver has both industrial demand (electronics, solar) and investment appeal. More volatile than gold but higher upside.', accent: '#94a3b8', rgb: '148,163,184' },
  commodity:          { icon: '🛢️', label: 'Commodity', desc: 'Exposure to commodities like oil, metals, agriculture. Hedge against inflation.', accent: '#78716c', rgb: '120,113,108' },
  multi_asset:        { icon: '🎨', label: 'Multi Asset', desc: 'Auto-diversified across equity + debt + gold in one fund. Minimum 10% in each asset class. All-weather portfolio.', accent: '#14b8a6', rgb: '20,184,166' },
  aggressive_hybrid:  { icon: '🔥', label: 'Aggressive Hybrid', desc: '65–80% equity + 20–35% debt. Best of both worlds — equity growth with debt cushion. Lower tax than pure debt.', accent: '#ef4444', rgb: '239,68,68' },
  balanced_advantage: { icon: '⚖️', label: 'Balanced Advantage', desc: 'Dynamically shifts between equity and debt based on market valuation. Auto-pilots your asset allocation.', accent: '#8b5cf6', rgb: '139,92,246' },
  arbitrage:          { icon: '🔄', label: 'Arbitrage', desc: 'Profits from price differences between cash and futures markets. Near-zero risk, returns slightly above FD. Taxed as equity.', accent: '#06b6d4', rgb: '6,182,212' },
  equity_savings:     { icon: '💰', label: 'Equity Savings', desc: 'Mix of equity, arbitrage, and debt. Conservative option with equity taxation benefits. Good for retirees.', accent: '#f59e0b', rgb: '245,158,11' },
  conservative_hybrid:{ icon: '🛡️', label: 'Conservative Hybrid', desc: '75–90% debt + 10–25% equity. For risk-averse investors wanting slightly better returns than FDs.', accent: '#64748b', rgb: '100,116,139' },
  debt_liquid:        { icon: '💧', label: 'Liquid / Money Market', desc: 'Short-horizon debt funds spanning overnight, liquid, and money-market portfolios. Liquidity, duration, credit risk, and exit loads vary by fund.', accent: '#3b82f6', rgb: '59,130,246' },
  debt_short:         { icon: '📄', label: 'Short Duration Debt', desc: 'Invest for 1–3 years. Low risk, predictable returns. Alternative to bank FDs with better post-tax returns.', accent: '#6366f1', rgb: '99,102,241' },
  debt_medium:        { icon: '📆', label: 'Medium Duration Debt', desc: 'Typically targets a 3–7 year duration. More sensitive to interest-rate changes than short-duration funds.', accent: '#7c3aed', rgb: '124,58,237' },
  debt_long:          { icon: '🗓️', label: 'Long Duration Debt', desc: 'High interest-rate sensitivity and potentially large price swings. Best suited to a clear long-term rate view.', accent: '#9333ea', rgb: '147,51,234' },
  debt_floater:       { icon: '🌊', label: 'Floater Funds', desc: 'Hold floating-rate debt whose coupons reset with market rates. Useful when rates are elevated or rising.', accent: '#0891b2', rgb: '8,145,178' },
  debt_target_maturity:{ icon: '🎯', label: 'Target Maturity Debt', desc: 'Debt index funds with a stated maturity year. Duration falls over time when held toward maturity.', accent: '#0d9488', rgb: '13,148,136' },
  debt_corporate:     { icon: '🏦', label: 'Corporate / PSU Bond', desc: 'Lend to top-rated corporates and PSU banks. Slightly higher returns than government bonds. High credit quality.', accent: '#0ea5e9', rgb: '14,165,233' },
  debt_gilt:          { icon: '🏛️', label: 'Gilt (Govt. Bond)', desc: 'Government securities — zero credit risk. Returns depend on interest rate cycles. Best when rates are falling.', accent: '#8b5cf6', rgb: '139,92,246' },
  debt_dynamic:       { icon: '🔮', label: 'Dynamic Bond', desc: 'Fund manager actively shifts between short and long-term bonds based on interest rate outlook. Requires skill.', accent: '#a855f7', rgb: '168,85,247' },
  debt_credit:        { icon: '⚠️', label: 'Credit Risk', desc: 'Invests in lower-rated bonds for higher yields. Higher risk — defaults can cause permanent loss. Only for experts.', accent: '#ef4444', rgb: '239,68,68' },
  retirement:         { icon: '🏖️', label: 'Retirement / Children', desc: 'Goal-specific funds with 5-year lock-in. Designed for long-term wealth building for retirement or children\'s future.', accent: '#f97316', rgb: '249,115,22' },
}
const FALLBACK_META = { icon: '📋', label: 'Other', desc: '', accent: '#6366f1', rgb: '99,102,241' }
const getCatMeta = (key) => CATEGORY_META[key] || FALLBACK_META
const formatCat = (key) => getCatMeta(key).label
const catIcon = (key) => getCatMeta(key).icon
const getCatColor = (key) => ({ accent: getCatMeta(key).accent, rgb: getCatMeta(key).rgb })

export default function TopFunds() {
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)
  const [selectedCat, setSelectedCat] = useState(null)
  const [loadingStep, setLoadingStep] = useState(0)

  const LOADING_STEPS = [
    { icon: '📡', text: 'Connecting to MFAPI...', detail: 'Fetching fund data from the Indian mutual fund database' },
    { icon: '📊', text: 'Loading fund universe...', detail: 'Gathering the current ranked AMFI fund universe' },
    { icon: '🔍', text: 'Discovering hidden gems...', detail: 'Scanning lesser-known funds for high performers' },
    { icon: '⚙️', text: 'Running peer-aware scoring...', detail: 'Comparing returns, risk, consistency, cost & coverage within peer groups' },
    { icon: '📈', text: 'Calculating returns...', detail: 'Computing 1Y and 3Y CAGR from NAV history' },
    { icon: '⚡', text: 'Ranking & sorting...', detail: 'Selecting top performers per category' },
    { icon: '🏆', text: 'Almost there...', detail: 'Finalizing results — hang tight!' },
  ]

  const fetchTopFunds = async () => {
    setLoading(true)
    setError(null)
    setLoadingStep(0)
    const stepTimer = setInterval(() => {
      setLoadingStep(prev => prev < LOADING_STEPS.length - 1 ? prev + 1 : prev)
    }, 2000)
    try {
      const res = await api.get('/funds/top-funds?top=10')
      setData(res.data.top_picks || {})
    } catch {
      setError('Unable to load top funds. Please try again later.')
    } finally {
      clearInterval(stepTimer)
      setLoading(false)
    }
  }

  const categories = data ? Object.entries(data).filter(([, funds]) => funds?.length > 0) : []
  const activeCat = selectedCat && data?.[selectedCat]?.length > 0 ? selectedCat : (categories.length > 0 ? categories[0][0] : null)
  const activeFunds = activeCat && data ? (data[activeCat] || []) : []

  const tierStyle = (tier) => {
    if (tier === 'Top Tier') return { backgroundColor: 'rgba(22,163,74,0.12)', color: '#15803d', borderColor: 'rgba(22,163,74,0.3)' }
    if (tier === 'Above Peers') return { backgroundColor: 'rgba(59,130,246,0.12)', color: '#1d4ed8', borderColor: 'rgba(59,130,246,0.3)' }
    if (tier === 'Around Average') return { backgroundColor: 'rgba(234,179,8,0.12)', color: '#a16207', borderColor: 'rgba(234,179,8,0.3)' }
    if (tier === 'Limited Peer Set') return { backgroundColor: 'var(--page-bg)', color: 'var(--text-secondary)', borderColor: 'var(--border-primary)' }
    return { backgroundColor: 'rgba(220,38,38,0.12)', color: '#b91c1c', borderColor: 'rgba(220,38,38,0.3)' }
  }

  const qualitySignal = {
    'Strong Buy': 'Highest score band',
    Buy: 'Positive score band',
    Hold: 'Neutral score band',
  }

  const scoreBar = (label, score, unavailable = false) => {
    if (unavailable || score == null) {
      return (
        <div className="flex items-center gap-2">
          <span className="text-xs font-semibold w-24 shrink-0" style={{ color: 'var(--text-secondary)' }}>{label}</span>
          <div className="h-2.5 flex-1 rounded-full" style={{ backgroundColor: 'var(--border-primary)' }} />
          <span className="text-xs font-semibold w-20 text-right" style={{ color: 'var(--text-muted)' }}>Unavailable</span>
        </div>
      )
    }
    const pct = Math.min((score / 10) * 100, 100)
    const color = score >= 7 ? 'bg-green-500' : score >= 5 ? 'bg-amber-500' : 'bg-red-500'
    const txtStyle = score >= 7 ? { color: '#15803d' } : score >= 5 ? { color: '#92400e' } : { color: '#b91c1c' }
    return (
      <div className="flex items-center gap-2">
        <span className="text-xs font-semibold w-24 shrink-0" style={{ color: 'var(--text-secondary)' }}>{label}</span>
        <div className="h-2.5 flex-1 rounded-full overflow-hidden" style={{ backgroundColor: 'var(--border-primary)' }}>
          <div className={`h-full rounded-full ${color} transition-all`} style={{ width: `${pct}%` }} />
        </div>
        <span className="text-sm font-extrabold w-8 text-right" style={txtStyle}>{Number(score).toFixed(1)}</span>
      </div>
    )
  }

  const rankBadge = (rank) => {
    if (rank === 1) return { style: { backgroundColor: 'rgba(245,158,11,0.12)', borderColor: 'rgba(245,158,11,0.3)', color: '#92400e' }, icon: '🥇' }
    if (rank === 2) return { style: { backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)', color: 'var(--text-secondary)' }, icon: '🥈' }
    if (rank === 3) return { style: { backgroundColor: 'rgba(249,115,22,0.1)', borderColor: 'rgba(249,115,22,0.25)', color: '#c2410c' }, icon: '🥉' }
    return { style: { backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)', color: 'var(--text-secondary)' }, icon: `#${rank}` }
  }

  return (
    <div className="space-y-6">
      <SEO path="/top-funds" />
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-3xl font-bold" style={{ color: 'var(--text-primary)' }}>🏆 Top Fund Picks</h1>
          <p className="mt-1" style={{ color: 'var(--text-secondary)' }}>Category-relative rankings with peer tier, factor scores, warnings, and data confidence.</p>
        </div>
        <div className="flex items-center gap-2">
          <button onClick={fetchTopFunds} disabled={loading}
            className="rounded-lg bg-indigo-600 px-5 py-2.5 text-sm font-semibold text-white shadow hover:bg-indigo-700 disabled:opacity-50">
            {loading ? 'Loading…' : data ? 'Refresh' : 'Load Top Funds'}
          </button>
        </div>
      </div>

      <MarketDisclaimer />
      <ScoringEngineNote />

      {loading && (
        <div className="rounded-2xl border-2 p-8 shadow-lg"
          style={{ borderColor: 'rgba(99,102,241,0.3)', background: 'linear-gradient(135deg, rgba(99,102,241,0.15) 0%, var(--card-bg) 40%, rgba(168,85,247,0.12) 100%)' }}>
          {/* Header */}
          <div className="flex items-center gap-4 mb-6">
            <div className="relative">
              <div className="h-14 w-14 rounded-full border-[3px] animate-spin" style={{ borderColor: 'rgba(99,102,241,0.25)', borderTopColor: '#6366f1' }} />
              <span className="absolute inset-0 flex items-center justify-center text-2xl">{LOADING_STEPS[loadingStep].icon}</span>
            </div>
            <div>
              <h3 className="text-xl font-extrabold" style={{ color: 'var(--text-primary)' }}>Scoring the fund universe</h3>
              <p className="text-sm mt-0.5" style={{ color: 'var(--text-secondary)' }}>First load takes 1–2 min · Cached after that</p>
            </div>
            <span className="ml-auto text-lg font-black" style={{ color: '#6366f1' }}>{Math.min(Math.round(((loadingStep + 1) / LOADING_STEPS.length) * 100), 99)}%</span>
          </div>

          {/* Progress bar */}
          <div className="h-3 w-full rounded-full mb-6 overflow-hidden shadow-inner" style={{ backgroundColor: 'var(--border-primary)' }}>
            <div className="h-full rounded-full bg-gradient-to-r from-indigo-500 to-purple-500 transition-all duration-1000 ease-out"
                 style={{ width: `${Math.min(((loadingStep + 1) / LOADING_STEPS.length) * 100, 99)}%` }} />
          </div>

          {/* Current step */}
          <div className="rounded-xl border p-4 mb-4" style={{ backgroundColor: 'var(--page-bg)', borderColor: 'var(--border-primary)' }}>
            <p className="text-base font-bold flex items-center gap-2" style={{ color: 'var(--text-primary)' }}>
              <span className="text-xl">{LOADING_STEPS[loadingStep].icon}</span>
              {LOADING_STEPS[loadingStep].text}
            </p>
            <p className="text-sm mt-1 ml-8" style={{ color: 'var(--text-secondary)' }}>{LOADING_STEPS[loadingStep].detail}</p>
          </div>

          {/* Completed steps */}
          {loadingStep > 0 && (
            <div className="space-y-1.5 border-t pt-3" style={{ borderColor: 'var(--border-primary)' }}>
              {LOADING_STEPS.slice(0, loadingStep).map((s, i) => (
                <div key={i} className="flex items-center gap-2 text-sm font-medium" style={{ color: '#15803d' }}>
                  <span>✅</span> {s.text.replace('...', '')}
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {error && <div className="rounded-lg border p-4 text-sm" style={{ borderColor: 'rgba(220,38,38,0.25)', backgroundColor: 'var(--page-bg)', color: '#b91c1c' }}>{error}</div>}

      {data && !loading && categories.length > 0 && (
        <div className="flex gap-6">
          {/* Category sidebar */}
          <div className="hidden lg:block w-64 shrink-0">
            <div className="sticky top-0 space-y-1 max-h-[calc(100vh-12rem)] overflow-y-auto pr-2">
              <p className="text-xs font-bold uppercase tracking-wider mb-2 px-2" style={{ color: 'var(--text-secondary)' }}>Categories</p>
              {categories.map(([cat, funds]) => {
                const cc = getCatColor(cat)
                const meta = getCatMeta(cat)
                return (
                <button key={cat} onClick={() => setSelectedCat(cat)}
                  title={meta.desc}
                  className={`w-full flex items-center gap-2.5 rounded-xl px-3 py-2.5 text-left transition-all border-l-4 border ${
                    cat === activeCat ? 'shadow-md' : ''
                  }`}
                  style={cat === activeCat
                    ? { backgroundColor: `rgba(${cc.rgb},0.12)`, borderColor: 'var(--border-primary)', borderLeftColor: cc.accent }
                    : { backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)', borderLeftColor: 'transparent' }}
                  onMouseEnter={e => { if (cat !== activeCat) { e.currentTarget.style.borderLeftColor = cc.accent; e.currentTarget.style.backgroundColor = `rgba(${cc.rgb},0.06)` } }}
                  onMouseLeave={e => { if (cat !== activeCat) { e.currentTarget.style.borderLeftColor = 'transparent'; e.currentTarget.style.backgroundColor = 'var(--card-bg)' } }}>
                  <span className="text-lg">{catIcon(cat)}</span>
                  <div className="min-w-0 flex-1">
                    <p className="text-sm font-bold truncate"
                      style={{ color: cat === activeCat ? cc.accent : 'var(--text-primary)' }}>{formatCat(cat)}</p>
                    <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>{funds.length} picks</p>
                  </div>
                </button>
                )
              })}
            </div>
          </div>

          {/* Main content */}
          <div className="flex-1 min-w-0">
            {/* Mobile category selector */}
            <div className="lg:hidden mb-4">
              <select value={activeCat || ''} onChange={e => setSelectedCat(e.target.value)}
                className="w-full rounded-xl border-2 px-4 py-3 text-sm font-bold"
                style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)', color: 'var(--text-primary)' }}>
                {categories.map(([cat, funds]) => (
                  <option key={cat} value={cat}>{catIcon(cat)} {formatCat(cat)} ({funds.length} picks)</option>
                ))}
              </select>
            </div>

            {/* Active category header */}
            {(() => { const cc = getCatColor(activeCat); const meta = getCatMeta(activeCat); return (
            <div className="mb-4 rounded-xl border-l-4 px-5 py-4"
              style={{ borderLeftColor: cc.accent, background: `linear-gradient(to right, rgba(${cc.rgb},0.1), var(--card-bg))`, borderColor: 'var(--border-primary)', borderStyle: 'solid', borderWidth: '1px 1px 1px 4px' }}>
              <div className="flex items-center gap-3">
                <span className="text-3xl">{meta.icon}</span>
                <div>
                  <h2 className="text-2xl font-extrabold" style={{ color: cc.accent }}>{meta.label}</h2>
                  <p className="text-sm" style={{ color: 'var(--text-secondary)' }}>{activeFunds.length} funds ranked by score, peer position, and data confidence</p>
                </div>
              </div>
              {meta.desc && (
                <p className="mt-2 text-sm leading-relaxed" style={{ color: 'var(--text-primary)' }}>
                  {meta.desc}
                </p>
              )}
              <p className="mt-2 text-xs flex items-center gap-1" style={{ color: cc.accent }}>
                💡 Click any fund name to deep-dive — AI analysis, risk metrics, charts & more
              </p>
            </div>
            )})()}

            {/* Score context note */}
            <p className="text-xs mb-3 px-1" style={{ color: 'var(--text-muted)' }}>
              💡 Peer tiers compare funds <b>within this category only</b>. Missing inputs are marked unavailable and reduce confidence instead of being presented as evidence.
            </p>

            {/* Fund cards */}
            <div className="space-y-4">
              {activeFunds.map((f, i) => {
                const rb = rankBadge(f.peer_rank || i + 1)
                const cc = getCatColor(activeCat)
                const missing = new Set(f.missing_factors || [])
                return (
                  <div key={f.scheme_code || i} className="rounded-2xl border-2 shadow-sm overflow-hidden transition-all hover:shadow-lg"
                    style={{
                      backgroundColor: 'var(--card-bg)',
                      borderColor: i === 0 ? cc.accent : 'var(--border-primary)',
                      borderLeftWidth: '4px',
                      borderLeftColor: i < 3 ? cc.accent : 'var(--border-primary)',
                    }}>
                    <div className="p-5">
                      {/* Header row */}
                      <div className="flex items-center gap-3 mb-4">
                        <span className="text-lg font-black w-10 h-10 flex items-center justify-center rounded-xl border-2"
                          style={rb.style}>
                          {rb.icon}
                        </span>
                        <div className="flex-1 min-w-0">
                          <FundLink name={f.scheme_name} schemeCode={f.scheme_code}
                            className="text-base font-bold block leading-snug" style={{ color: 'var(--text-primary)' }} />
                        </div>
                        <span className="rounded-full border px-3 py-1 text-xs font-bold shrink-0"
                          style={tierStyle(f.peer_tier)}>
                          {f.peer_tier || 'Peer rank unavailable'}
                        </span>
                        {f.is_hidden_gem && (
                          <span className="rounded-full bg-gradient-to-r from-purple-500 to-pink-500 px-2.5 py-1 text-[10px] font-bold text-white shrink-0 shadow-sm" title="Discovered dynamically — a high-scoring fund outside the usual popular picks">💎 Hidden Gem</span>
                        )}
                      </div>

                      {/* Stats row */}
                      <div className="flex items-center gap-4 mb-4 flex-wrap">
                        <div className="flex items-center gap-1.5 rounded-xl px-3 py-1.5 border cursor-help"
                          style={{ background: `linear-gradient(135deg, rgba(${cc.rgb},0.15), rgba(${cc.rgb},0.05))`, borderColor: `rgba(${cc.rgb},0.3)` }}
                          title="Score ranks this fund against others in the same category. Comparing scores across different categories (e.g. debt vs equity) is not meaningful.">
                          <span className="text-xs font-bold" style={{ color: 'var(--text-primary)' }}>Score</span>
                          <span className="text-lg font-black" style={{ color: cc.accent }}>{Number(f.composite_score).toFixed(1)}</span>
                          <span className="text-xs font-bold" style={{ color: 'var(--text-secondary)' }}>/10</span>
                        </div>
                        {f.peer_rank && f.peer_count && (
                          <span className="rounded-xl border px-3 py-1.5 text-xs font-bold" style={{ borderColor: 'var(--border-primary)', color: 'var(--text-primary)' }}>
                            #{f.peer_rank} of {f.peer_count} peers
                          </span>
                        )}
                        <span className="rounded-xl border px-3 py-1.5 text-xs font-bold" style={{ borderColor: 'var(--border-primary)', color: 'var(--text-secondary)' }}>
                          {f.data_confidence || 'Low'} confidence · {f.data_coverage ?? 0}% coverage
                        </span>
                        <span className="text-xs font-semibold" style={{ color: 'var(--text-secondary)' }}>
                          {qualitySignal[f.verdict] || f.verdict}
                        </span>
                        {f.return_1y_pct != null && (
                          <div className="rounded-xl px-3 py-1.5 text-sm font-bold border"
                            style={{
                              backgroundColor: f.return_1y_pct >= 0 ? 'rgba(22,163,74,0.1)' : 'rgba(220,38,38,0.1)',
                              borderColor: f.return_1y_pct >= 0 ? 'rgba(22,163,74,0.25)' : 'rgba(220,38,38,0.25)',
                              color: f.return_1y_pct >= 0 ? '#15803d' : '#b91c1c'
                            }}>
                            1Y: {f.return_1y_pct >= 0 ? '↑' : '↓'}{Math.abs(f.return_1y_pct).toFixed(1)}%
                          </div>
                        )}
                        {f.return_3y_pct != null && (
                          <div className="rounded-xl px-3 py-1.5 text-sm font-bold border"
                            style={{
                              backgroundColor: f.return_3y_pct >= 0 ? 'rgba(22,163,74,0.1)' : 'rgba(220,38,38,0.1)',
                              borderColor: f.return_3y_pct >= 0 ? 'rgba(22,163,74,0.25)' : 'rgba(220,38,38,0.25)',
                              color: f.return_3y_pct >= 0 ? '#15803d' : '#b91c1c'
                            }}>
                            3Y: {f.return_3y_pct >= 0 ? '↑' : '↓'}{Math.abs(f.return_3y_pct).toFixed(1)}%
                          </div>
                        )}
                        {f.return_5y_pct != null && (
                          <div className="rounded-xl px-3 py-1.5 text-sm font-bold border"
                            style={{
                              backgroundColor: f.return_5y_pct >= 0 ? 'rgba(22,163,74,0.1)' : 'rgba(220,38,38,0.1)',
                              borderColor: f.return_5y_pct >= 0 ? 'rgba(22,163,74,0.25)' : 'rgba(220,38,38,0.25)',
                              color: f.return_5y_pct >= 0 ? '#15803d' : '#b91c1c'
                            }}>
                            5Y: {f.return_5y_pct >= 0 ? '↑' : '↓'}{Math.abs(f.return_5y_pct).toFixed(1)}%
                          </div>
                        )}
                      </div>

                      {/* Score breakdown */}
                      <div className="space-y-2">
                        {scoreBar('Returns', f.scores?.returns, missing.has('returns'))}
                        {scoreBar('Risk-adjusted', f.scores?.risk_adjusted, missing.has('risk_adjusted'))}
                        {scoreBar('Downside', f.scores?.downside, missing.has('downside'))}
                        {scoreBar('Cost', f.scores?.cost, missing.has('cost'))}
                        {scoreBar('Diversification', f.scores?.concentration, missing.has('concentration'))}
                        {scoreBar('Consistency', f.scores?.consistency, missing.has('consistency'))}
                      </div>
                      {f.flags?.length > 0 && (
                        <div className="mt-4 rounded-xl border px-3 py-2.5" style={{ borderColor: 'rgba(245,158,11,0.3)', backgroundColor: 'rgba(245,158,11,0.08)' }}>
                          <p className="text-xs font-bold mb-1" style={{ color: '#92400e' }}>Watch-outs</p>
                          <ul className="space-y-1 text-xs" style={{ color: 'var(--text-secondary)' }}>
                            {f.flags.slice(0, 3).map(flag => <li key={flag}>• {flag}</li>)}
                            {f.flags.length > 3 && <li>• {f.flags.length - 3} more on the fund detail page</li>}
                          </ul>
                        </div>
                      )}
                    </div>
                  </div>
                )
              })}
            </div>
          </div>
        </div>
      )}

      {data && !loading && categories.length === 0 && (
        <div className="rounded-2xl border py-16 text-center shadow-sm" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
          <p className="text-4xl">📭</p>
          <p className="mt-4 text-lg font-semibold" style={{ color: 'var(--text-secondary)' }}>No fund data available</p>
          <p className="mt-1 text-sm" style={{ color: 'var(--text-secondary)' }}>Try again shortly. The ranked fund universe may still be loading.</p>
        </div>
      )}

      <p className="text-xs leading-relaxed rounded-lg border px-4 py-3"
        style={{ color: 'var(--text-primary)', backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
        ⚠️ Past performance doesn't guarantee future returns. Fund quality scores use historical data and should be only one input in your decision-making.
      </p>

      <SEBIDisclaimer compact />
    </div>
  )
}
