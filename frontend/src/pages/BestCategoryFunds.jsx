import { useState, useEffect } from 'react'
import { Link } from 'react-router-dom'
import { Helmet } from 'react-helmet-async'
import SEO from '../components/SEO'
import SEBIDisclaimer from '../components/SEBIDisclaimer'
import FundLink from '../components/FundLink'
import api from '../lib/api'
import { findCategoryPage, categoryPagePath } from '../data/categoryPages'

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

function riskChipStyle(risk) {
  const r = (risk || '').toLowerCase()
  if (r.includes('very high')) return { backgroundColor: 'rgba(220,38,38,0.12)', color: '#b91c1c' }
  if (r.includes('high')) return { backgroundColor: 'rgba(234,88,12,0.12)', color: '#c2410c' }
  if (r.includes('moderate')) return { backgroundColor: 'rgba(234,179,8,0.14)', color: '#a16207' }
  return { backgroundColor: 'rgba(16,185,129,0.12)', color: '#059669' }
}

export default function BestCategoryFunds({ slug }) {
  const cfg = findCategoryPage(slug)
  const [funds, setFunds] = useState(null)
  const [status, setStatus] = useState('loading') // loading | ready | empty | error

  useEffect(() => {
    if (!cfg) return
    let alive = true
    ;(async () => {
      setStatus('loading')
      setFunds(null)
      try {
        const res = await api.get('/funds/top-funds?top=10')
        if (!alive) return
        const picks = res?.data?.top_picks?.[cfg.apiKey]
        if (Array.isArray(picks) && picks.length > 0) {
          setFunds(picks.slice(0, 8))
          setStatus('ready')
        } else {
          setStatus('empty')
        }
      } catch {
        if (alive) setStatus('error')
      }
    })()
    return () => { alive = false }
  }, [cfg])

  if (!cfg) {
    return (
      <div className="max-w-3xl mx-auto py-16 text-center space-y-4">
        <h1 className="text-2xl font-black" style={{ color: 'var(--text-primary)' }}>Category not found</h1>
        <Link to="/top-funds" className="text-indigo-500 hover:underline">Browse top funds across all categories →</Link>
      </div>
    )
  }

  const path = categoryPagePath(cfg.slug)
  const faqLd = {
    '@context': 'https://schema.org',
    '@type': 'FAQPage',
    mainEntity: cfg.faqs.map(f => ({
      '@type': 'Question',
      name: f.q,
      acceptedAnswer: { '@type': 'Answer', text: f.a },
    })),
  }

  return (
    <div className="max-w-5xl mx-auto space-y-8 pb-4">
      <SEO
        path={path}
        meta={{ title: cfg.metaTitle, description: cfg.metaDescription, keywords: cfg.keywords, type: 'article' }}
      />
      <Helmet>
        <script type="application/ld+json">{JSON.stringify(faqLd)}</script>
      </Helmet>

      <header className="space-y-3">
        <nav className="text-xs" style={{ color: 'var(--text-tertiary)' }} aria-label="Breadcrumb">
          <Link to="/" className="hover:underline">Home</Link>
          <span className="mx-1.5">/</span>
          <Link to="/top-funds" className="hover:underline">Top Funds</Link>
          <span className="mx-1.5">/</span>
          <span style={{ color: 'var(--text-secondary)' }}>Best {cfg.name} Funds</span>
        </nav>
        <div className="flex items-center gap-3 flex-wrap">
          <h1 className="text-2xl sm:text-3xl font-black" style={{ color: 'var(--text-primary)' }}>
            Best {cfg.name} Mutual Funds 2026
          </h1>
          <span className="text-xs font-bold px-2.5 py-1 rounded-full" style={riskChipStyle(cfg.risk)}>Risk: {cfg.risk}</span>
        </div>
        <p className="text-sm sm:text-base leading-relaxed" style={{ color: 'var(--text-secondary)' }}>
          {cfg.intro}
        </p>
      </header>

      {/* Live top funds for this category */}
      <section className="space-y-4">
        <div className="flex items-center justify-between flex-wrap gap-2">
          <h2 className="text-xl font-bold" style={{ color: 'var(--text-primary)' }}>Top {cfg.name.toLowerCase()} funds right now</h2>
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
            <p className="text-xs" style={{ color: 'var(--text-tertiary)' }}>Scoring the live {cfg.name.toLowerCase()} universe. This can take a few seconds.</p>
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
              The live {cfg.name.toLowerCase()} ranking is busy right now. You can still screen every fund in this category and
              open any one for a full assessment.
            </p>
            <div className="flex flex-wrap gap-2">
              <Link to="/screener" className="text-sm font-medium px-4 py-2 rounded-lg text-white bg-indigo-600 hover:bg-indigo-700 transition-colors">Open the screener</Link>
              <Link to="/top-funds" className="text-sm font-medium px-4 py-2 rounded-lg border transition-colors hover:border-indigo-400" style={{ borderColor: 'var(--border-primary)', color: 'var(--text-secondary)' }}>Browse top funds</Link>
            </div>
          </div>
        )}
      </section>

      {/* What is / Who is it for */}
      <section className="grid grid-cols-1 sm:grid-cols-2 gap-4">
        <div className="rounded-xl border p-5" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
          <h2 className="text-lg font-bold mb-2" style={{ color: 'var(--text-primary)' }}>What is a {cfg.name.toLowerCase()} fund?</h2>
          <p className="text-sm leading-relaxed" style={{ color: 'var(--text-secondary)' }}>{cfg.whatIs}</p>
        </div>
        <div className="rounded-xl border p-5" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
          <h2 className="text-lg font-bold mb-2" style={{ color: 'var(--text-primary)' }}>Who should invest?</h2>
          <p className="text-sm leading-relaxed" style={{ color: 'var(--text-secondary)' }}>{cfg.whoFor}</p>
        </div>
      </section>

      {/* How we rank */}
      <section className="rounded-xl border p-5" style={{ backgroundColor: 'var(--page-bg)', borderColor: 'var(--border-primary)' }}>
        <h2 className="text-lg font-bold mb-2" style={{ color: 'var(--text-primary)' }}>How we rank {cfg.name.toLowerCase()} funds</h2>
        <p className="text-sm leading-relaxed" style={{ color: 'var(--text-secondary)' }}>
          Every fund is scored against its own peer group, so a {cfg.name.toLowerCase()} fund is judged only against other
          {' '}{cfg.name.toLowerCase()} funds. The score blends returns, risk-adjusted performance, downside protection,
          cost, and consistency rather than chasing the highest recent return. It is a research aid, free and updated live,
          and is designed to inform your own decision, not replace advice.
        </p>
        <p className="text-sm mt-2">
          <Link to="/how-we-score" className="font-semibold text-indigo-500 hover:underline">See exactly how the score out of 10 is built →</Link>
        </p>
      </section>

      {/* FAQ */}
      <section className="space-y-3">
        <h2 className="text-xl font-bold" style={{ color: 'var(--text-primary)' }}>{cfg.name} funds: common questions</h2>
        <div className="space-y-3">
          {cfg.faqs.map(f => (
            <div key={f.q} className="rounded-xl border p-4" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
              <h3 className="font-semibold text-sm mb-1" style={{ color: 'var(--text-primary)' }}>{f.q}</h3>
              <p className="text-sm leading-relaxed" style={{ color: 'var(--text-secondary)' }}>{f.a}</p>
            </div>
          ))}
        </div>
      </section>

      {/* Related categories */}
      <section className="space-y-3">
        <h2 className="text-lg font-bold" style={{ color: 'var(--text-primary)' }}>Explore related categories</h2>
        <div className="grid grid-cols-2 sm:grid-cols-3 gap-3">
          {cfg.related.map(rel => {
            const relCfg = findCategoryPage(rel)
            if (!relCfg) return null
            return (
              <Link key={rel} to={categoryPagePath(rel)} className="rounded-xl border p-3 transition-colors hover:border-indigo-400" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
                <p className="font-semibold text-sm" style={{ color: 'var(--text-primary)' }}>Best {relCfg.name} funds</p>
                <p className="text-xs mt-0.5" style={{ color: 'var(--text-tertiary)' }}>Risk: {relCfg.risk}</p>
              </Link>
            )
          })}
        </div>
      </section>

      {/* Tools */}
      <section className="grid grid-cols-1 sm:grid-cols-3 gap-3">
        {[
          { to: '/sip-calculator', icon: '🧮', title: 'SIP calculator', body: `Plan a monthly ${cfg.name.toLowerCase()} SIP and see the corpus.` },
          { to: '/screener', icon: '🔎', title: 'Fund screener', body: 'Filter every fund by returns, risk, and cost.' },
          { to: '/mutual-fund-basics', icon: '📚', title: 'Mutual fund basics', body: 'New to funds? Start with the fundamentals.' },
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
