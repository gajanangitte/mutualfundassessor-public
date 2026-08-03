import { useState, useEffect } from 'react'
import { Link } from 'react-router-dom'
import SEO from '../components/SEO'
import SEBIDisclaimer from '../components/SEBIDisclaimer'
import FundLink from '../components/FundLink'
import api from '../lib/api'

const EIGHTY_C_OPTIONS = [
  { name: 'ELSS (equity funds)', lockIn: '3 years', returns: 'Market-linked (historically ~11-14%)', taxOnGains: '12.5% LTCG above ₹1.25L/yr', risk: 'Moderate to high' },
  { name: 'PPF', lockIn: '15 years', returns: '~7.1% (govt-set)', taxOnGains: 'Fully tax-free', risk: 'Very low' },
  { name: 'NPS (Tier 1)', lockIn: 'Till age 60', returns: 'Market-linked', taxOnGains: 'Partly taxable at exit', risk: 'Low to moderate' },
  { name: '5-year tax-saver FD', lockIn: '5 years', returns: '~6.5-7.5%', taxOnGains: 'Interest fully taxable', risk: 'Very low' },
]

function verdictStyle(verdict) {
  if (verdict === 'Strong Buy') return { backgroundColor: 'rgba(22,163,74,0.12)', color: '#15803d', borderColor: 'rgba(22,163,74,0.3)' }
  if (verdict === 'Buy') return { backgroundColor: 'rgba(59,130,246,0.12)', color: '#1d4ed8', borderColor: 'rgba(59,130,246,0.3)' }
  if (verdict === 'Hold') return { backgroundColor: 'rgba(234,179,8,0.12)', color: '#a16207', borderColor: 'rgba(234,179,8,0.3)' }
  return { backgroundColor: 'var(--page-bg)', color: 'var(--text-secondary)', borderColor: 'var(--border-primary)' }
}

function ReturnPill({ label, value }) {
  if (value == null) return null
  const positive = value >= 0
  return (
    <span
      className="text-xs font-semibold px-2 py-0.5 rounded-md border"
      style={{
        backgroundColor: positive ? 'rgba(22,163,74,0.1)' : 'rgba(220,38,38,0.1)',
        borderColor: positive ? 'rgba(22,163,74,0.25)' : 'rgba(220,38,38,0.25)',
        color: positive ? '#15803d' : '#b91c1c',
      }}
    >
      {label}: {positive ? '↑' : '↓'}{Math.abs(value).toFixed(1)}%
    </span>
  )
}

function FundRow({ fund, rank }) {
  return (
    <div className="rounded-xl border p-4 flex flex-col sm:flex-row sm:items-center gap-3" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
      <div className="flex items-center gap-3 flex-1 min-w-0">
        <span className="w-7 h-7 shrink-0 rounded-full flex items-center justify-center text-sm font-bold" style={{ backgroundColor: 'rgba(16,185,129,0.12)', color: '#059669' }}>{rank}</span>
        <div className="min-w-0">
          <FundLink name={fund.scheme_name} schemeCode={fund.scheme_code} className="font-semibold" style={{ color: 'var(--text-primary)' }} />
          {fund.peer_tier && (
            <p className="text-xs mt-0.5" style={{ color: 'var(--text-tertiary)' }}>{fund.peer_tier}{fund.peer_rank && fund.peer_count ? ` · #${fund.peer_rank} of ${fund.peer_count} peers` : ''}</p>
          )}
        </div>
      </div>
      <div className="flex flex-wrap items-center gap-2 sm:justify-end">
        <ReturnPill label="1Y" value={fund.return_1y_pct} />
        <ReturnPill label="3Y" value={fund.return_3y_pct} />
        <ReturnPill label="5Y" value={fund.return_5y_pct} />
        {fund.verdict && (
          <span className="text-xs font-bold px-2.5 py-1 rounded-md border" style={verdictStyle(fund.verdict)}>{fund.verdict}</span>
        )}
        {fund.composite_score != null && (
          <span className="text-sm font-black px-2 py-1 rounded-md" style={{ backgroundColor: 'rgba(16,185,129,0.1)', color: '#059669' }}>{Number(fund.composite_score).toFixed(1)}/10</span>
        )}
      </div>
    </div>
  )
}

export default function BestElssFunds() {
  const [funds, setFunds] = useState(null)
  const [status, setStatus] = useState('loading') // loading | ready | empty | error

  useEffect(() => {
    let alive = true
    ;(async () => {
      try {
        const res = await api.get('/funds/top-funds?top=10')
        if (!alive) return
        const elss = res?.data?.top_picks?.elss
        if (Array.isArray(elss) && elss.length > 0) {
          setFunds(elss.slice(0, 8))
          setStatus('ready')
        } else {
          setStatus('empty')
        }
      } catch {
        if (alive) setStatus('error')
      }
    })()
    return () => { alive = false }
  }, [])

  return (
    <div className="max-w-5xl mx-auto space-y-8 pb-4">
      <SEO path="/best-elss-funds" />

      <header className="space-y-2">
        <h1 className="text-2xl sm:text-3xl font-black" style={{ color: 'var(--text-primary)' }}>
          Best ELSS Tax-Saving Mutual Funds 2026
        </h1>
        <p className="text-sm sm:text-base leading-relaxed" style={{ color: 'var(--text-secondary)' }}>
          ELSS funds let you claim a deduction of up to ₹1.5 lakh under Section 80C and carry the shortest lock-in
          of any tax-saving option, just 3 years. Below are quality ELSS picks ranked by our peer-aware engine,
          updated live and free to explore.
        </p>
      </header>

      {/* Key facts */}
      <section className="grid grid-cols-2 sm:grid-cols-4 gap-3">
        {[
          { k: 'Tax saved', v: 'Up to ₹46,800', s: 'per year in the 30% slab' },
          { k: '80C limit', v: '₹1.5 lakh', s: 'deduction on invested amount' },
          { k: 'Lock-in', v: '3 years', s: 'shortest under 80C' },
          { k: 'Min SIP', v: '₹500/mo', s: 'start small, step up later' },
        ].map(item => (
          <div key={item.k} className="rounded-xl border p-4" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
            <p className="text-xs font-medium mb-1" style={{ color: 'var(--text-tertiary)' }}>{item.k}</p>
            <p className="text-lg font-black" style={{ color: '#10b981' }}>{item.v}</p>
            <p className="text-xs mt-0.5" style={{ color: 'var(--text-tertiary)' }}>{item.s}</p>
          </div>
        ))}
      </section>

      {/* Live top ELSS funds */}
      <section className="space-y-4">
        <div className="flex items-center justify-between flex-wrap gap-2">
          <h2 className="text-xl font-bold" style={{ color: 'var(--text-primary)' }}>Top ELSS funds right now</h2>
          <Link to="/top-funds" className="text-sm font-medium text-indigo-500 hover:underline">View all categories →</Link>
        </div>

        {status === 'loading' && (
          <div className="space-y-3">
            {[0, 1, 2, 3].map(i => (
              <div key={i} className="rounded-xl border p-4 animate-pulse" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
                <div className="h-4 w-2/3 rounded" style={{ backgroundColor: 'var(--border-primary)' }} />
                <div className="h-3 w-1/3 mt-2 rounded" style={{ backgroundColor: 'var(--border-primary)' }} />
              </div>
            ))}
            <p className="text-xs" style={{ color: 'var(--text-tertiary)' }}>Scoring the live ELSS universe. This can take a few seconds.</p>
          </div>
        )}

        {status === 'ready' && funds && (
          <div className="space-y-3">
            {funds.map((fund, i) => <FundRow key={fund.scheme_code || i} fund={fund} rank={i + 1} />)}
            <p className="text-xs" style={{ color: 'var(--text-tertiary)' }}>
              Ranked by category-relative quality (returns, risk-adjusted performance, downside, cost, and consistency),
              not by raw 1-year return. Tap any fund for its full breakdown.
            </p>
          </div>
        )}

        {(status === 'empty' || status === 'error') && (
          <div className="rounded-xl border p-5" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
            <p className="text-sm mb-3" style={{ color: 'var(--text-secondary)' }}>
              The live ELSS ranking is busy right now. You can still screen every ELSS fund and open any one for a
              full assessment.
            </p>
            <div className="flex flex-wrap gap-2">
              <Link to="/screener" className="text-sm font-medium px-4 py-2 rounded-lg text-white bg-indigo-600 hover:bg-indigo-700 transition-colors">Screen ELSS funds</Link>
              <Link to="/top-funds" className="text-sm font-medium px-4 py-2 rounded-lg border transition-colors hover:border-indigo-400" style={{ borderColor: 'var(--border-primary)', color: 'var(--text-secondary)' }}>Browse top funds</Link>
            </div>
          </div>
        )}
      </section>

      {/* How ELSS saves tax */}
      <section className="space-y-3">
        <h2 className="text-xl font-bold" style={{ color: 'var(--text-primary)' }}>How much tax does ELSS save?</h2>
        <p className="text-sm leading-relaxed" style={{ color: 'var(--text-secondary)' }}>
          Investing ₹1.5 lakh in ELSS reduces your taxable income by the same amount. Your saving depends on your slab
          under the old tax regime.
        </p>
        <div className="overflow-x-auto rounded-xl border" style={{ borderColor: 'var(--border-primary)' }}>
          <table className="w-full text-sm">
            <thead>
              <tr style={{ backgroundColor: 'var(--page-bg)' }}>
                <th className="text-left px-4 py-2.5 font-semibold" style={{ color: 'var(--text-secondary)' }}>Tax slab</th>
                <th className="text-left px-4 py-2.5 font-semibold" style={{ color: 'var(--text-secondary)' }}>Invested under 80C</th>
                <th className="text-left px-4 py-2.5 font-semibold" style={{ color: 'var(--text-secondary)' }}>Tax saved / year</th>
              </tr>
            </thead>
            <tbody>
              {[
                ['5%', '₹1,50,000', '₹7,800'],
                ['20%', '₹1,50,000', '₹31,200'],
                ['30%', '₹1,50,000', '₹46,800'],
              ].map(row => (
                <tr key={row[0]} className="border-t" style={{ borderColor: 'var(--border-primary)' }}>
                  <td className="px-4 py-2.5 font-medium" style={{ color: 'var(--text-primary)' }}>{row[0]}</td>
                  <td className="px-4 py-2.5" style={{ color: 'var(--text-secondary)' }}>{row[1]}</td>
                  <td className="px-4 py-2.5 font-semibold" style={{ color: '#10b981' }}>{row[2]}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="text-xs" style={{ color: 'var(--text-tertiary)' }}>
          Figures include the 4% cess and assume the old regime. The new regime does not allow 80C deductions.
        </p>
      </section>

      {/* ELSS vs other 80C */}
      <section className="space-y-3">
        <h2 className="text-xl font-bold" style={{ color: 'var(--text-primary)' }}>ELSS vs other Section 80C options</h2>
        <div className="overflow-x-auto rounded-xl border" style={{ borderColor: 'var(--border-primary)' }}>
          <table className="w-full text-sm">
            <thead>
              <tr style={{ backgroundColor: 'var(--page-bg)' }}>
                {['Option', 'Lock-in', 'Returns', 'Tax on gains', 'Risk'].map(h => (
                  <th key={h} className="text-left px-4 py-2.5 font-semibold whitespace-nowrap" style={{ color: 'var(--text-secondary)' }}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {EIGHTY_C_OPTIONS.map(o => (
                <tr key={o.name} className="border-t" style={{ borderColor: 'var(--border-primary)' }}>
                  <td className="px-4 py-2.5 font-medium whitespace-nowrap" style={{ color: 'var(--text-primary)' }}>{o.name}</td>
                  <td className="px-4 py-2.5 whitespace-nowrap" style={{ color: 'var(--text-secondary)' }}>{o.lockIn}</td>
                  <td className="px-4 py-2.5" style={{ color: 'var(--text-secondary)' }}>{o.returns}</td>
                  <td className="px-4 py-2.5" style={{ color: 'var(--text-secondary)' }}>{o.taxOnGains}</td>
                  <td className="px-4 py-2.5 whitespace-nowrap" style={{ color: 'var(--text-secondary)' }}>{o.risk}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="text-sm leading-relaxed" style={{ color: 'var(--text-secondary)' }}>
          ELSS pairs the shortest lock-in with equity-level growth potential, which suits long-term goals if you can
          sit through market swings. PPF and tax-saver FDs trade lower returns for near-zero risk.
        </p>
      </section>

      {/* Internal links */}
      <section className="grid grid-cols-1 sm:grid-cols-3 gap-3">
        {[
          { to: '/sip-calculator', icon: '🧮', title: 'SIP calculator', body: 'Plan a monthly ELSS SIP and see the corpus.' },
          { to: '/mutual-fund-basics', icon: '📚', title: 'Mutual fund basics', body: 'Understand ELSS and fund types from scratch.' },
          { to: '/screener', icon: '🔎', title: 'Fund screener', body: 'Filter every ELSS fund by returns and cost.' },
        ].map(link => (
          <Link key={link.to} to={link.to} className="rounded-xl border p-4 transition-colors hover:border-indigo-400" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
            <div className="text-2xl mb-1.5">{link.icon}</div>
            <p className="font-semibold" style={{ color: 'var(--text-primary)' }}>{link.title}</p>
            <p className="text-sm mt-0.5" style={{ color: 'var(--text-secondary)' }}>{link.body}</p>
          </Link>
        ))}
      </section>

      <SEBIDisclaimer compact />
    </div>
  )
}
