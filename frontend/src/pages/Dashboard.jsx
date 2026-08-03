import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import SEO from '../components/SEO'
import {
  FiUser,
  FiPlusCircle,
  FiActivity,
  FiCpu,
  FiArrowRight,
  FiBookOpen,
} from 'react-icons/fi'
import api, { authenticatedFetch } from '../lib/api'
import { auth } from '../lib/firebase'
import { trackFeatureUse } from '../lib/analytics'
import Tooltip from '../components/Tooltip'
import JargonTip from '../components/JargonTip'
import { LineChart, Line, ResponsiveContainer, Tooltip as RechartsTooltip, YAxis } from 'recharts'

const quickActions = [
  { label: 'Set Up Profile', icon: FiUser, path: '/profile', hint: 'Tell us your salary, goals & risk comfort' },
  { label: 'Add Funds', icon: FiPlusCircle, path: '/portfolio', hint: 'Import or add your mutual fund holdings' },
  { label: 'Analyze Portfolio', icon: FiActivity, path: '/analysis', hint: 'Get AI & ML-powered scores, risk analysis & forecasts' },
  { label: 'AI Insights', icon: FiCpu, path: '/suggestions', hint: 'Personalized rebalancing & fund picks' },
  { label: 'Learn', icon: FiBookOpen, path: '/glossary', hint: 'MF basics, categories & financial terms explained' },
]

const STEPS = [
  { num: 1, label: 'Set Up Profile', desc: 'Enter your salary, monthly investment budget, risk comfort level, and financial goals.', path: '/profile', icon: '👤' },
  { num: 2, label: 'Add Your Holdings', desc: 'Import from Groww/Zerodha/Kuvera or manually add your mutual fund investments.', path: '/portfolio', icon: '📂' },
  { num: 3, label: 'Health Check', desc: 'Our engine scores each fund on returns, risk & consistency. See forecasts and anomalies.', path: '/analysis', icon: '📊' },
  { num: 4, label: 'AI Insights', desc: 'Personalized rebalancing, SIP optimization, and top fund picks across 28 categories.', path: '/suggestions', icon: '🤖' },
]

import { formatINR } from '../lib/format'

export default function Dashboard() {
  const navigate = useNavigate()
  const [profile, setProfile] = useState(null)
  const [holdings, setHoldings] = useState([])
  const [watchlist, setWatchlist] = useState([])
  const [snapshots, setSnapshots] = useState([])
  const [returnSummary, setReturnSummary] = useState(null)
  const [loading, setLoading] = useState(true)
  const [valuation, setValuation] = useState(null)
  const [freshness, setFreshness] = useState(null)
  const [quizAnswers, setQuizAnswers] = useState({ age: 30, risk_appetite: "moderate", monthly_sip: 5000, horizon_years: 10, goal: "wealth" })
  const [starterPortfolio, setStarterPortfolio] = useState(null)
  const [parkingDismissed, setParkingDismissed] = useState(() => localStorage.getItem('dismiss_parking_card') === '1')

  const API = (import.meta.env.VITE_API_BASE_URL || "/api").replace(/\/api\/?$/, "")
  const getStarterPortfolio = async () => {
    try {
      const token = localStorage.getItem("token") || ""
      const guestId = localStorage.getItem("guestId") || ""
      const res = await authenticatedFetch(`${API}/api/analysis/starter-portfolio`, {
        method: "POST", headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}`, "X-Guest-ID": guestId },
        body: JSON.stringify(quizAnswers),
      })
      if (res.ok) setStarterPortfolio(await res.json())
    } catch {
      setStarterPortfolio(null)
    }
  }

  useEffect(() => {
    async function load() {
      try {
        const [profRes, holdRes] = await Promise.allSettled([
          api.get('/user/profile'),
          api.get('/portfolio/holdings'),
        ])
        if (profRes.status === 'fulfilled') setProfile(profRes.value.data)
        if (holdRes.status === 'fulfilled') {
          const data = holdRes.value.data
          setHoldings(Array.isArray(data) ? data : data?.funds ?? [])
        }
      } catch {
        // leave as defaults
      } finally {
        setLoading(false)
      }
    }
    load()
    // Market valuation (F21) — public, always fetch
    api.get('/analysis/market-valuation').then(res => setValuation(res.data)).catch(e => console.warn('Market valuation load failed:', e?.message))
    // Data freshness indicator — public, always fetch
    api.get('/funds/data-freshness').then(res => setFreshness(res.data)).catch(e => console.warn('Data freshness load failed:', e?.message))
    // Auth-dependent: only fetch if user has a token or guest ID
    const hasAuth = auth?.currentUser || localStorage.getItem('guestId')
    if (hasAuth) {
      api.get('/watchlist').then(res => setWatchlist(Array.isArray(res.data) ? res.data : res.data?.items || [])).catch(() => {})
      api.get('/portfolio/snapshots?days=365').then(res => setSnapshots(Array.isArray(res.data) ? res.data : res.data?.snapshots || [])).catch(() => {})
      api.get('/user/return-summary').then(res => setReturnSummary(res.data)).catch(() => {})
    }
  }, [])

  useEffect(() => {
    if (!returnSummary) return
    trackFeatureUse('return_summary_view', {
      has_previous_visit: Boolean(returnSummary.previous_visit),
      analysis_stale: Boolean(returnSummary.analysis_is_stale),
      sip_due_count: returnSummary.sips_due_within_7_days || 0,
      watchlist_alert_count: returnSummary.triggered_watchlist_count || 0,
    })
  }, [returnSummary])

  const hasProfile = profile && profile.monthly_salary > 0
  const hasFunds = holdings.length > 0

  // Determine which step user is on
  const currentStep = !hasProfile ? 1 : !hasFunds ? 2 : 3

  // Compute portfolio totals from holdings array
  const totalInvested = holdings.reduce((s, h) => s + (h.invested_amount ?? 0), 0)
  const valuedHoldings = holdings.filter((h) => h.current_value != null)
  const unvaluedCount = holdings.length - valuedHoldings.length
  const totalCurrent = holdings.reduce((s, h) => s + (h.current_value ?? h.invested_amount ?? 0), 0)
  const valuedInvested = valuedHoldings.reduce((s, h) => s + (h.invested_amount ?? 0), 0)
  const valuedCurrent = valuedHoldings.reduce((s, h) => s + h.current_value, 0)
  const totalGain = valuedHoldings.length > 0 ? valuedCurrent - valuedInvested : null
  const totalGainPct = (totalGain != null && valuedInvested > 0) ? (totalGain / valuedInvested) * 100 : null
  const numFunds = holdings.length
  const numSIPs = holdings.filter(h => h.is_sip).length
  const portfolioChange = returnSummary?.portfolio_change
  const nextSip = returnSummary?.upcoming_sips?.[0]
  const lastPortfolioAnalysis = returnSummary?.latest_analysis?.portfolio
  const officialNavDate = freshness?.official_feed?.latest_nav_date
  const pendingNavCount = (freshness?.nav_coverage?.stale ?? 0)
    + (freshness?.nav_coverage?.same_date_nav_mismatch ?? 0)
    + (freshness?.nav_coverage?.missing_nav ?? 0)
  const aheadNavCount = freshness?.nav_coverage?.ahead_of_feed ?? 0
  const fundCount = freshness?.total_funds
  const formattedOfficialNavDate = officialNavDate
    ? new Date(`${officialNavDate}T00:00:00`).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })
    : null

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <SEO path="/" />

      {/* Compact header */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="text-xl sm:text-2xl font-bold" style={{ color: 'var(--text-primary)' }}>
          {hasFunds ? '📊 Your Portfolio' : hasProfile ? '👋 Almost There!' : '🚀 Welcome'}
        </h1>
        {freshness && (
          <span className="text-xs px-2.5 py-1 rounded-full" style={{
            background: 'var(--bg-secondary)',
            color: 'var(--text-secondary)',
            border: '1px solid var(--border-primary)',
          }}>
            <span className={`inline-block w-1.5 h-1.5 rounded-full mr-1 ${
              freshness.status === 'fresh' ? 'bg-green-500' : freshness.status === 'ahead' ? 'bg-blue-500' : 'bg-yellow-500'
            }`} />
            {freshness.status === 'fresh'
              ? `📊 NAVs synced with AMFI${formattedOfficialNavDate ? ` through ${formattedOfficialNavDate}` : ''}`
              : freshness.status === 'stale'
                ? `⏳ ${pendingNavCount.toLocaleString('en-IN')} NAVs awaiting AMFI sync`
                : freshness.status === 'ahead'
                  ? `📊 ${aheadNavCount.toLocaleString('en-IN')} NAVs are newer than the current AMFI feed`
                  : '⏳ Official NAV sync status unavailable'}
            {fundCount ? ` • ${fundCount.toLocaleString('en-IN')} funds` : ''}
          </span>
        )}
      </div>

      {/* Market Valuation strip */}
      {valuation && (
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 rounded-xl px-4 py-3 text-sm border" style={{
          backgroundColor: valuation.available === false ? 'var(--card-bg)' : valuation.zone === 'Expensive' ? 'rgba(239,68,68,0.08)' : valuation.zone === 'Attractive' ? 'rgba(34,197,94,0.08)' : 'rgba(59,130,246,0.08)',
          borderColor: valuation.available === false ? 'var(--border-primary)' : valuation.zone === 'Expensive' ? 'rgba(239,68,68,0.2)' : valuation.zone === 'Attractive' ? 'rgba(34,197,94,0.2)' : 'rgba(59,130,246,0.2)',
        }}>
          <span className={`font-bold shrink-0 ${valuation.available === false ? '' : valuation.zone === 'Expensive' ? 'text-red-600' : valuation.zone === 'Attractive' ? 'text-green-600' : 'text-blue-400'}`}
            style={valuation.available === false ? { color: 'var(--text-secondary)' } : undefined}>
            {valuation.available === false ? '⚪ Market valuation unavailable' : `${valuation.zone === 'Attractive' ? '🟢' : valuation.zone === 'Expensive' ? '🔴' : '🟡'} Market: ${valuation.zone}`}
          </span>
          {valuation.current_pe != null && <span className="font-mono font-semibold shrink-0" style={{ color: 'var(--text-primary)' }}>PE {valuation.current_pe}</span>}
          <span className="text-xs w-full sm:w-auto sm:flex-1" style={{ color: 'var(--text-secondary)' }}>{valuation.advice}</span>
        </div>
      )}

      {loading && (
        <div className="mt-6 space-y-6 animate-pulse">
          <span className="sr-only">Loading…</span>
          {/* Skeleton hero stats */}
          <div className="rounded-2xl border-2 overflow-hidden" style={{ borderColor: 'var(--border-primary)', backgroundColor: 'var(--card-bg)' }}>
            <div className="px-6 py-4" style={{ background: 'linear-gradient(135deg, rgba(99,102,241,0.08) 0%, rgba(99,102,241,0.03) 100%)' }}>
              <div className="skeleton h-5 w-40" />
            </div>
            <div className="p-6 pt-3">
              <div className="grid gap-3 grid-cols-1 sm:grid-cols-2 lg:grid-cols-4">
                {[...Array(4)].map((_, i) => (
                  <div key={i} className="rounded-xl p-4" style={{ backgroundColor: 'var(--page-bg)' }}>
                    <div className="flex items-center gap-2 mb-3">
                      <div className="skeleton h-5 w-5 rounded-full" />
                      <div className="skeleton h-3 w-20" />
                    </div>
                    <div className="skeleton h-7 w-28 mb-1" />
                    <div className="skeleton h-3 w-16 mt-2" />
                  </div>
                ))}
              </div>
            </div>
          </div>
          {/* Skeleton action cards */}
          <div className="grid gap-4 grid-cols-1 sm:grid-cols-2 lg:grid-cols-3">
            {[...Array(3)].map((_, i) => (
              <div key={i} className="rounded-xl border p-5" style={{ borderColor: 'var(--border-primary)', backgroundColor: 'var(--card-bg)' }}>
                <div className="skeleton h-5 w-32 mb-3" />
                <div className="skeleton h-3 w-full mb-2" />
                <div className="skeleton h-3 w-3/4" />
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Portfolio Overview — Hero Stats */}
      {!loading && hasFunds && (
        <div className="rounded-2xl border-2 shadow-xl overflow-hidden relative" style={{ borderColor: 'rgba(99,102,241,0.3)', backgroundColor: 'var(--card-bg)' }}>
          {/* Subtle bg decoration */}
          <div className="absolute -top-8 -right-8 text-8xl opacity-[0.04] select-none pointer-events-none">📊</div>
          {/* Hero header */}
          <div className="px-6 py-4 relative overflow-hidden" style={{ background: 'linear-gradient(135deg, rgba(79,70,229,0.1) 0%, rgba(99,102,241,0.05) 100%)' }}>
            <h2 className="text-lg font-bold flex items-center gap-2" style={{ color: 'var(--text-primary)' }}>
              📊 Portfolio Overview
            </h2>
          </div>
          <div className="p-6 pt-3">
          <div className="grid gap-3 grid-cols-1 sm:grid-cols-2 lg:grid-cols-4">
            {/* Total Invested */}
            <div className="rounded-xl p-4 transition-all duration-200 hover:shadow-md hover:scale-[1.02]" style={{ backgroundColor: 'var(--page-bg)', boxShadow: 'inset 0 0 0 1px rgba(0,0,0,0.04)' }}>
              <div className="flex items-center gap-1.5 mb-2">
                <span className="text-lg">💰</span>
                <p className="text-sm font-semibold" style={{ color: 'var(--text-secondary)' }}>Total Invested</p>
                <Tooltip text="The total amount you have put into all your mutual funds" />
              </div>
              <p className="text-lg sm:text-2xl font-black tabular-nums truncate" style={{ color: 'var(--text-primary)' }}>{formatINR(totalInvested)}</p>
            </div>

            {/* Current Value */}
            <div className="rounded-xl p-4 transition-all duration-200 hover:shadow-md hover:scale-[1.02]" style={{ backgroundColor: 'var(--page-bg)', boxShadow: 'inset 0 0 0 1px rgba(0,0,0,0.04)' }}>
              <div className="flex items-center gap-1.5 mb-2">
                <span className="text-lg">📈</span>
                <p className="text-sm font-semibold" style={{ color: 'var(--text-secondary)' }}>Current Value</p>
                <Tooltip text="What all your mutual fund holdings are worth today at current NAV" />
              </div>
              <p className="text-lg sm:text-2xl font-black tabular-nums truncate" style={{ color: 'var(--text-primary)' }}>{formatINR(totalCurrent)}</p>
              {totalGain != null && (
                <p className={`text-sm font-bold mt-1 ${totalGain >= 0 ? 'text-green-600' : 'text-red-600'}`}>
                  {totalGain >= 0 ? '↑' : '↓'} {formatINR(Math.abs(totalGain))} ({totalGainPct >= 0 ? '+' : ''}{totalGainPct.toFixed(2)}%)
                </p>
              )}
              {unvaluedCount > 0 && (
                <p className="text-xs mt-1" style={{ color: 'var(--text-secondary)' }}>
                  {totalGain == null ? 'Live NAV not available yet' : `Gain shown across ${valuedHoldings.length} of ${holdings.length} funds with live NAV`}
                </p>
              )}
            </div>

            {/* Number of Funds */}
            <div className="rounded-xl p-4 transition-all duration-200 hover:shadow-md hover:scale-[1.02]" style={{ backgroundColor: 'var(--page-bg)', boxShadow: 'inset 0 0 0 1px rgba(0,0,0,0.04)' }}>
              <div className="flex items-center gap-1.5 mb-2">
                <span className="text-lg">📂</span>
                <p className="text-sm font-semibold" style={{ color: 'var(--text-secondary)' }}>Funds Held</p>
                <Tooltip text="How many different mutual fund schemes you currently hold" />
              </div>
              <p className="text-lg sm:text-2xl font-black tabular-nums truncate" style={{ color: 'var(--text-primary)' }}>{numFunds}</p>
              {numSIPs > 0 && (
                <p className="text-sm font-semibold text-indigo-400 mt-1">{numSIPs} active <JargonTip term="sip" inline>SIP</JargonTip>{numSIPs > 1 ? 's' : ''}</p>
              )}
            </div>

            {/* Goals / Profile */}
            <div className="rounded-xl p-4 transition-all duration-200 hover:shadow-md hover:scale-[1.02]" style={{ backgroundColor: 'var(--page-bg)', boxShadow: 'inset 0 0 0 1px rgba(0,0,0,0.04)' }}>
              <div className="flex items-center gap-1.5 mb-2">
                <span className="text-lg">🎯</span>
                <p className="text-sm font-semibold" style={{ color: 'var(--text-secondary)' }}>Financial Goals</p>
                <Tooltip text="Goals like retirement, house purchase, education, etc." />
              </div>
              <p className="text-2xl font-black" style={{ color: 'var(--text-primary)' }}>{profile?.goals?.length ?? 0}</p>
              {hasProfile && profile.monthly_salary && (
                <p className="text-sm font-semibold mt-1" style={{ color: 'var(--text-secondary)' }}>Salary: {formatINR(profile.monthly_salary)}</p>
              )}
            </div>
          </div>

          {/* Portfolio Value Trend */}
          {snapshots.length > 2 && (
            <div className="mt-4 rounded-xl border p-4" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'rgba(99,102,241,0.25)' }}>
              <p className="text-xs font-semibold mb-2" style={{ color: 'var(--text-secondary)' }}>📈 Portfolio Value Trend</p>
              <ResponsiveContainer width="100%" height={100}>
                <LineChart data={snapshots.slice(-90).map(s => ({
                  date: s.date || s.snapshot_date,
                  value: s.total_current_value || s.total_invested,
                }))}>
                  <YAxis hide domain={['auto', 'auto']} />
                  <RechartsTooltip
                    formatter={v => [`₹${Number(v).toLocaleString('en-IN')}`, 'Value']}
                    labelFormatter={d => new Date(d).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })}
                    contentStyle={{ fontSize: 11, borderRadius: 8, border: '1px solid #e5e7eb' }}
                  />
                  <Line type="monotone" dataKey="value" stroke="#6366f1" strokeWidth={2} dot={false} />
                </LineChart>
              </ResponsiveContainer>
            </div>
          )}
          </div>
        </div>
      )}

      {/* Profile-only stats (no holdings yet) */}
      {!loading && hasProfile && !hasFunds && (
        <div className="rounded-2xl border p-6 shadow-sm" style={{ borderColor: 'rgba(245,158,11,0.3)', background: 'linear-gradient(to bottom right, rgba(245,158,11,0.08), rgba(234,179,8,0.06))' }}>
          <div className="flex items-center gap-3 mb-3">
            <span className="text-2xl">👤</span>
            <div>
              <p className="text-lg font-bold" style={{ color: 'var(--text-primary)' }}>Profile Set Up ✅</p>
              <p className="text-sm" style={{ color: 'var(--text-secondary)' }}>Now add your mutual fund holdings to see portfolio stats here.</p>
            </div>
          </div>
          <div className="grid gap-3 sm:grid-cols-3">
            {profile.monthly_salary != null && (
              <div className="rounded-xl border px-4 py-3 text-center" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
                <p className="text-xs font-semibold uppercase" style={{ color: 'var(--text-secondary)' }}>Monthly Salary</p>
                <p className="text-xl font-bold mt-0.5" style={{ color: 'var(--text-primary)' }}>{formatINR(profile.monthly_salary)}</p>
              </div>
            )}
            {profile.monthly_commitment != null && (
              <div className="rounded-xl border px-4 py-3 text-center" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
                <p className="text-xs font-semibold uppercase" style={{ color: 'var(--text-secondary)' }}>SIP Budget</p>
                <p className="text-xl font-bold mt-0.5" style={{ color: 'var(--text-primary)' }}>{formatINR(profile.monthly_commitment)}</p>
              </div>
            )}
            {profile.goals?.length > 0 && (
              <div className="rounded-xl border px-4 py-3 text-center" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
                <p className="text-xs font-semibold uppercase" style={{ color: 'var(--text-secondary)' }}>Goals Set</p>
                <p className="text-xl font-bold mt-0.5" style={{ color: 'var(--text-primary)' }}>{profile.goals.length}</p>
              </div>
            )}
          </div>
        </div>
      )}

      {/* Returning-user value summary */}
      {!loading && hasFunds && returnSummary && (
        <section
          className="rounded-2xl border-2 p-5 shadow-md"
          style={{
            background: 'linear-gradient(135deg, rgba(79,70,229,0.08), rgba(14,165,233,0.05))',
            borderColor: 'rgba(99,102,241,0.28)',
          }}
        >
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <h2 className="text-lg font-bold" style={{ color: 'var(--text-primary)' }}>
                {returnSummary.previous_visit ? '✨ Since your last visit' : '✨ Your monitoring hub is ready'}
              </h2>
              <p className="text-xs mt-0.5" style={{ color: 'var(--text-secondary)' }}>
                Portfolio movement, upcoming SIPs, alerts, and analysis freshness in one place.
              </p>
            </div>
            <button
              type="button"
              onClick={() => {
                trackFeatureUse('return_summary_cta', {
                  analysis_stale: Boolean(returnSummary.analysis_is_stale),
                })
                navigate('/analysis')
              }}
              className="rounded-lg px-4 py-2 text-sm font-semibold text-white shadow-sm transition-transform hover:scale-[1.02] active:scale-[0.98]"
              style={{ backgroundColor: '#4f46e5' }}
            >
              {returnSummary.analysis_is_stale ? 'Run fresh health check →' : 'View health check →'}
            </button>
          </div>

          <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <div className="rounded-xl border p-3" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
              <p className="text-xs font-semibold" style={{ color: 'var(--text-secondary)' }}>Portfolio movement</p>
              {portfolioChange ? (
                <>
                  <p className={`mt-1 text-lg font-black ${portfolioChange.amount >= 0 ? 'text-green-600' : 'text-red-600'}`}>
                    {portfolioChange.amount >= 0 ? '↑' : '↓'} {formatINR(Math.abs(portfolioChange.amount))}
                  </p>
                  <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>
                    {portfolioChange.pct >= 0 ? '+' : ''}{portfolioChange.pct.toFixed(2)}% since your previous visit
                  </p>
                </>
              ) : (
                <p className="mt-1 text-sm font-semibold" style={{ color: 'var(--text-primary)' }}>Tracking daily changes</p>
              )}
            </div>

            <div className="rounded-xl border p-3" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
              <p className="text-xs font-semibold" style={{ color: 'var(--text-secondary)' }}>Upcoming SIPs</p>
              {nextSip ? (
                <>
                  <p className="mt-1 text-lg font-black" style={{ color: 'var(--text-primary)' }}>
                    {returnSummary.sips_due_within_7_days} due this week
                  </p>
                  <p className="text-xs truncate" title={nextSip.scheme_name} style={{ color: 'var(--text-secondary)' }}>
                    Next: {nextSip.days_until === 0 ? 'today' : nextSip.days_until === 1 ? 'tomorrow' : `in ${nextSip.days_until} days`}
                    {nextSip.amount ? ` · ${formatINR(nextSip.amount)}` : ''}
                  </p>
                </>
              ) : (
                <p className="mt-1 text-sm font-semibold" style={{ color: 'var(--text-primary)' }}>No active SIP schedule</p>
              )}
            </div>

            <div className="rounded-xl border p-3" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
              <p className="text-xs font-semibold" style={{ color: 'var(--text-secondary)' }}>Watchlist alerts</p>
              <p className={`mt-1 text-lg font-black ${returnSummary.triggered_watchlist_count > 0 ? 'text-amber-500' : ''}`} style={returnSummary.triggered_watchlist_count > 0 ? {} : { color: 'var(--text-primary)' }}>
                {returnSummary.triggered_watchlist_count > 0
                  ? `${returnSummary.triggered_watchlist_count} triggered`
                  : 'All quiet'}
              </p>
              <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>
                {returnSummary.triggered_watchlist_count > 0 ? 'Review price targets before acting.' : 'No target NAV has been crossed.'}
              </p>
            </div>

            <div className="rounded-xl border p-3" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
              <p className="text-xs font-semibold" style={{ color: 'var(--text-secondary)' }}>Last health check</p>
              <p className={`mt-1 text-lg font-black ${returnSummary.analysis_is_stale ? 'text-amber-500' : 'text-green-600'}`}>
                {lastPortfolioAnalysis
                  ? lastPortfolioAnalysis.age_days === 0 ? 'Today' : `${lastPortfolioAnalysis.age_days}d ago`
                  : 'Not run yet'}
              </p>
              <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>
                {returnSummary.analysis_is_stale ? 'Refresh after portfolio or market changes.' : 'Your analysis is current.'}
              </p>
            </div>
          </div>
        </section>
      )}

      {/* Watchlist Widget */}
      {!loading && watchlist.length > 0 && (
        <div className="rounded-2xl border p-4 shadow-sm" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
          <div className="flex items-center justify-between mb-3">
            <h2 className="text-base font-bold" style={{ color: 'var(--text-primary)' }}>⭐ Watchlist</h2>
            <span className="text-xs px-2 py-0.5 rounded-full font-medium" style={{ backgroundColor: 'rgba(99,102,241,0.12)', color: 'var(--accent)' }}>{watchlist.length} fund{watchlist.length !== 1 ? 's' : ''}</span>
          </div>
          <div className="space-y-2">
            {watchlist.slice(0, 5).map(w => (
              <button
                key={w.scheme_code}
                onClick={() => navigate(`/fund/${w.scheme_code}`)}
                className="w-full flex items-center justify-between rounded-lg px-3 py-2.5 text-left transition-colors hover:opacity-80"
                style={{ backgroundColor: 'var(--page-bg)' }}
              >
                <div className="min-w-0 flex-1 mr-3">
                  <p className="text-sm font-medium truncate" style={{ color: 'var(--text-primary)' }}>{w.scheme_name}</p>
                  <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>{w.category || 'Mutual Fund'}</p>
                </div>
                <div className="text-right shrink-0">
                  <p className="text-sm font-bold" style={{ color: 'var(--text-primary)' }}>₹{w.current_nav != null ? Number(w.current_nav).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 }) : '—'}</p>
                  <p className={`text-xs font-medium ${w.nav_change_pct >= 0 ? 'text-green-600' : 'text-red-600'}`}>
                    {w.nav_change_pct >= 0 ? '▲' : '▼'} {Math.abs(w.nav_change_pct || 0).toFixed(1)}%
                  </p>
                </div>
                {w.is_triggered && (
                  <span className="ml-2 shrink-0 text-amber-500" title="Alert triggered!">🔔</span>
                )}
              </button>
            ))}
          </div>
          {watchlist.length > 5 && (
            <button onClick={() => navigate('/explorer')} className="mt-2 text-xs text-indigo-400 font-medium hover:underline">
              View all {watchlist.length} watched funds →
            </button>
          )}
        </div>
      )}

      {/* Getting Started — compact stepper for mobile */}
      {!loading && currentStep <= 2 && (
        <div className="rounded-2xl border-2 shadow-lg overflow-hidden" style={{ borderColor: 'rgba(99,102,241,0.2)', backgroundColor: 'var(--card-bg)' }}>
          <div className="px-4 py-3 flex items-center justify-between" style={{ background: 'linear-gradient(135deg, rgba(79,70,229,0.08) 0%, rgba(168,85,247,0.04) 100%)' }}>
            <h2 className="text-base font-bold" style={{ color: 'var(--text-primary)' }}>🚀 Getting Started</h2>
            <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>
              💡 New to MF? Try{' '}
              <button onClick={() => navigate('/glossary')} className="font-semibold underline text-indigo-400 cursor-pointer">Learn</button>
              {' '}first
            </p>
          </div>
          <div className="p-4 pt-2 space-y-2">
            {STEPS.map((s) => {
              const done = s.num < currentStep
              const active = s.num === currentStep
              return (
                <button
                  key={s.num}
                  onClick={() => navigate(s.path)}
                  className={`w-full flex items-center gap-3 rounded-xl px-4 py-3 text-left transition-all hover:opacity-100 ${
                    done ? 'opacity-60' :
                    active ? 'ring-2 ring-indigo-400 shadow-sm' :
                    'opacity-80 hover:shadow-sm'
                  }`}
                  style={{ backgroundColor: 'var(--page-bg)' }}
                >
                  <span className="text-lg shrink-0">{done ? '✅' : s.icon}</span>
                  <div className="min-w-0 flex-1">
                    <span className={`text-sm font-bold ${done ? 'text-green-600 line-through' : active ? 'text-indigo-500' : ''}`} style={!done && !active ? { color: 'var(--text-secondary)' } : {}}>
                      {s.label}
                    </span>
                    <p className="text-xs mt-0.5 leading-snug" style={{ color: 'var(--text-secondary)' }}>{s.desc}</p>
                  </div>
                  {!done && <FiArrowRight className={active ? 'text-indigo-500' : ''} style={!active ? { color: 'var(--text-secondary)' } : {}} size={16} />}
                </button>
              )
            })}
          </div>

          {/* Starter Portfolio Quiz — compact collapsed */}
          <details className="mt-2 rounded-xl border-2 px-4 py-3 shadow-sm" style={{ borderColor: 'rgba(99,102,241,0.15)', backgroundColor: 'var(--card-bg)' }}>
            <summary className="text-sm font-semibold cursor-pointer" style={{ color: 'var(--text-primary)' }}>🎯 Get Starter Portfolio</summary>
            <div className="mt-3 space-y-3">
              <div className="grid grid-cols-2 lg:grid-cols-5 gap-3">
                <div><label className="text-xs mb-1 block" style={{ color: 'var(--text-secondary)' }}>Your Age</label>
                  <input type="number" aria-label="Your Age" value={quizAnswers.age} onChange={e => setQuizAnswers({...quizAnswers, age: +e.target.value})}
                    className="w-full p-2 border rounded-lg text-sm" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)', color: 'var(--text-primary)' }} /></div>
                <div><label className="text-xs mb-1 block" style={{ color: 'var(--text-secondary)' }}>Risk Appetite</label>
                  <select aria-label="Risk Appetite" value={quizAnswers.risk_appetite} onChange={e => setQuizAnswers({...quizAnswers, risk_appetite: e.target.value})}
                    className="w-full p-2 border rounded-lg text-sm" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)', color: 'var(--text-primary)' }}>
                    <option value="conservative">Conservative</option><option value="moderate">Moderate</option><option value="aggressive">Aggressive</option>
                  </select></div>
                <div><label className="text-xs mb-1 block" style={{ color: 'var(--text-secondary)' }}>Monthly SIP (₹)</label>
                  <input type="number" aria-label="Monthly SIP Amount" value={quizAnswers.monthly_sip} onChange={e => setQuizAnswers({...quizAnswers, monthly_sip: +e.target.value})}
                    className="w-full p-2 border rounded-lg text-sm" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)', color: 'var(--text-primary)' }} /></div>
                <div><label className="text-xs mb-1 block" style={{ color: 'var(--text-secondary)' }}>Horizon (Years)</label>
                  <input type="number" aria-label="Investment Horizon Years" value={quizAnswers.horizon_years} onChange={e => setQuizAnswers({...quizAnswers, horizon_years: +e.target.value})}
                    className="w-full p-2 border rounded-lg text-sm" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)', color: 'var(--text-primary)' }} /></div>
                <div><label className="text-xs mb-1 block" style={{ color: 'var(--text-secondary)' }}>Primary Goal</label>
                  <select aria-label="Primary Goal" value={quizAnswers.goal} onChange={e => setQuizAnswers({...quizAnswers, goal: e.target.value})}
                    className="w-full p-2 border rounded-lg text-sm" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)', color: 'var(--text-primary)' }}>
                    <option value="wealth">Wealth Building</option><option value="retirement">Retirement</option><option value="tax_saving">Tax Saving</option><option value="emergency">Emergency Fund</option>
                  </select></div>
              </div>
              <button onClick={getStarterPortfolio} className="bg-blue-600 text-white px-6 py-2 rounded-lg hover:bg-blue-700 disabled:opacity-50" disabled={!quizAnswers.age || !quizAnswers.monthly_sip}>Get My Portfolio →</button>
              {starterPortfolio && (
                <div className="mt-4">
                  <h3 className="font-semibold mb-2" style={{ color: 'var(--text-primary)' }}>Recommended {starterPortfolio.risk_profile} Portfolio:</h3>
                  <div className="space-y-2">
                    {starterPortfolio.portfolio?.map((p, i) => (
                      <div key={i} className="flex justify-between items-center p-2 rounded" style={{ backgroundColor: 'var(--card-bg)' }}>
                        <span className="text-sm" style={{ color: 'var(--text-primary)' }}><b>{p.allocation}%</b> — {p.category}</span>
                        <span className="text-xs" style={{ color: 'var(--text-secondary)' }}>{p.example} · ₹{p.monthly_sip}/mo</span>
                      </div>
                    ))}
                  </div>
                  <p className="text-xs mt-2" style={{ color: 'var(--text-secondary)' }}>💡 {starterPortfolio.note}</p>
                </div>
              )}
            </div>
          </details>
        </div>
      )}

      {/* Smart Money Parking Card */}
      {!loading && !parkingDismissed && (
        <div className="rounded-2xl border-2 shadow-md overflow-hidden" style={{ borderImage: 'linear-gradient(135deg, #10b981, #14b8a6) 1', backgroundColor: 'var(--card-bg)' }}>
          <div className="px-4 py-3 flex items-center justify-between" style={{ background: 'linear-gradient(135deg, rgba(16,185,129,0.08) 0%, rgba(20,184,166,0.04) 100%)' }}>
            <h2 className="text-base font-bold" style={{ color: 'var(--text-primary)' }}>💰 Park Idle Cash Smartly</h2>
            <button
              onClick={() => { setParkingDismissed(true); localStorage.setItem('dismiss_parking_card', '1') }}
              className="text-xs px-2 py-1 rounded hover:bg-gray-200 dark:hover:bg-gray-700 transition-colors"
              style={{ color: 'var(--text-secondary)' }}
              aria-label="Dismiss parking card"
            >✕</button>
          </div>
          <div className="px-4 py-3">
            <p className="text-sm leading-relaxed" style={{ color: 'var(--text-secondary)' }}>
              Your savings account earns ~3.5%. Liquid mutual funds earn 6-7% with same-day withdrawal. Consider parking your emergency fund or idle cash here.
            </p>
            <div className="mt-3 grid gap-2 sm:grid-cols-3">
              {[
                { name: 'HDFC Liquid Direct Growth', code: '118989' },
                { name: 'SBI Liquid Direct Growth', code: '119707' },
                { name: 'Parag Parikh Liquid Direct Growth', code: '152710' },
              ].map(f => (
                <button
                  key={f.code}
                  onClick={() => navigate(`/fund/${f.code}`)}
                  className="flex items-center justify-between rounded-lg border px-3 py-2 text-left transition-all hover:border-teal-400 hover:shadow-sm"
                  style={{ backgroundColor: 'var(--page-bg)', borderColor: 'var(--border-primary)' }}
                >
                  <span className="text-xs font-medium truncate" style={{ color: 'var(--text-primary)' }}>{f.name}</span>
                  <span className="text-xs text-teal-500 ml-2 shrink-0">View →</span>
                </button>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* Quick Actions — compact for returning users */}
      {!loading && currentStep > 2 && (
        <>
          <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
            {quickActions.map(({ label, icon, path, hint }) => {
              const ActionIcon = icon
              return (
                <button
                  key={label}
                  onClick={() => navigate(path)}
                  className="flex items-center gap-3 rounded-xl border px-4 py-3 text-left transition-all duration-200 hover:border-indigo-300 hover:shadow-md hover:scale-[1.01] active:scale-[0.99]"
                  style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}
                >
                  <ActionIcon size={18} className="text-indigo-400 shrink-0" />
                  <div>
                    <span className="text-sm font-semibold" style={{ color: 'var(--text-primary)' }}>{label}</span>
                    <p className="text-xs leading-tight mt-0.5" style={{ color: 'var(--text-secondary)' }}>{hint}</p>
                  </div>
                </button>
              )
            })}
            {/* Starter Portfolio shortcut */}
            <button
              onClick={() => {
                const el = document.getElementById('starter-quiz')
                if (el) { el.open = true; el.scrollIntoView({ behavior: 'smooth' }) }
                else navigate('/profile')
              }}
              className="flex items-center gap-3 rounded-xl border px-4 py-3 text-left transition-all duration-200 hover:border-indigo-300 hover:shadow-md hover:scale-[1.01] active:scale-[0.99]"
              style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}
            >
              <span className="text-lg shrink-0">🎯</span>
              <div>
                <span className="text-sm font-semibold" style={{ color: 'var(--text-primary)' }}>Starter Portfolio</span>
                <p className="text-xs leading-tight mt-0.5" style={{ color: 'var(--text-secondary)' }}>Quick 2-min quiz for a personalized portfolio</p>
              </div>
            </button>
          </div>
        </>
      )}

      {/* Starter Portfolio Quiz for returning users */}
      {!loading && currentStep > 2 && (
        <details id="starter-quiz" className="p-4 border-2 border-dashed rounded-lg" style={{ borderColor: 'var(--border-primary)' }}>
          <summary className="text-base font-semibold cursor-pointer" style={{ color: 'var(--text-primary)' }}>🎯 Get Your Starter Portfolio (2-min quiz)</summary>
          <div className="mt-3 space-y-3">
            <div className="grid grid-cols-2 lg:grid-cols-5 gap-3">
              <div><label className="text-xs mb-1 block" style={{ color: 'var(--text-secondary)' }}>Your Age</label>
                <input type="number" aria-label="Your Age" value={quizAnswers.age} onChange={e => setQuizAnswers({...quizAnswers, age: +e.target.value})}
                  className="w-full p-2 border rounded-lg text-sm" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)', color: 'var(--text-primary)' }} /></div>
              <div><label className="text-xs mb-1 block" style={{ color: 'var(--text-secondary)' }}>Risk Appetite</label>
                <select aria-label="Risk Appetite" value={quizAnswers.risk_appetite} onChange={e => setQuizAnswers({...quizAnswers, risk_appetite: e.target.value})}
                  className="w-full p-2 border rounded-lg text-sm" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)', color: 'var(--text-primary)' }}>
                  <option value="conservative">Conservative</option><option value="moderate">Moderate</option><option value="aggressive">Aggressive</option>
                </select></div>
              <div><label className="text-xs mb-1 block" style={{ color: 'var(--text-secondary)' }}>Monthly SIP (₹)</label>
                <input type="number" aria-label="Monthly SIP Amount" value={quizAnswers.monthly_sip} onChange={e => setQuizAnswers({...quizAnswers, monthly_sip: +e.target.value})}
                  className="w-full p-2 border rounded-lg text-sm" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)', color: 'var(--text-primary)' }} /></div>
              <div><label className="text-xs mb-1 block" style={{ color: 'var(--text-secondary)' }}>Horizon (Years)</label>
                <input type="number" aria-label="Investment Horizon Years" value={quizAnswers.horizon_years} onChange={e => setQuizAnswers({...quizAnswers, horizon_years: +e.target.value})}
                  className="w-full p-2 border rounded-lg text-sm" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)', color: 'var(--text-primary)' }} /></div>
              <div><label className="text-xs mb-1 block" style={{ color: 'var(--text-secondary)' }}>Primary Goal</label>
                <select aria-label="Primary Goal" value={quizAnswers.goal} onChange={e => setQuizAnswers({...quizAnswers, goal: e.target.value})}
                  className="w-full p-2 border rounded-lg text-sm" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)', color: 'var(--text-primary)' }}>
                  <option value="wealth">Wealth Building</option><option value="retirement">Retirement</option><option value="tax_saving">Tax Saving</option><option value="emergency">Emergency Fund</option>
                </select></div>
            </div>
            <button onClick={getStarterPortfolio} className="bg-blue-600 text-white px-6 py-2 rounded-lg hover:bg-blue-700">Get My Portfolio →</button>
            {starterPortfolio && (
              <div className="mt-4">
                <h3 className="font-semibold mb-2" style={{ color: 'var(--text-primary)' }}>Recommended {starterPortfolio.risk_profile} Portfolio:</h3>
                <div className="space-y-2">
                  {starterPortfolio.portfolio?.map((p, i) => (
                    <div key={i} className="flex justify-between items-center p-2 rounded" style={{ backgroundColor: 'var(--card-bg)' }}>
                      <span className="text-sm" style={{ color: 'var(--text-primary)' }}><b>{p.allocation}%</b> — {p.category}</span>
                      <span className="text-xs" style={{ color: 'var(--text-secondary)' }}>{p.example} · ₹{p.monthly_sip}/mo</span>
                    </div>
                  ))}
                </div>
                <p className="text-xs mt-2" style={{ color: 'var(--text-secondary)' }}>💡 {starterPortfolio.note}</p>
              </div>
            )}
          </div>
        </details>
      )}

      {/* Privacy one-liner */}
      <p className="text-xs text-center py-2" style={{ color: 'var(--text-secondary)' }}>
        🔒 Your data stays yours — zero tie-ups with any AMC or distributor. All recommendations are unbiased.
      </p>
    </div>
  )
}
