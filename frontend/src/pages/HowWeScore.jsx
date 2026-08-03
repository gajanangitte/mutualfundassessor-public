import { Link } from 'react-router-dom'
import { Helmet } from 'react-helmet-async'
import SEO from '../components/SEO'
import SEBIDisclaimer from '../components/SEBIDisclaimer'

const FACTORS = [
  {
    icon: '📈',
    name: 'Returns',
    detail: 'A blend of 1Y, 3Y, and 5Y CAGR, with the 5Y record weighted most heavily. Longer track records predict future performance far better than the last twelve months, so recent pops count least.',
  },
  {
    icon: '⚖️',
    name: 'Risk-adjusted returns',
    detail: 'How much return the fund earned for each unit of risk it took, using Sharpe and alpha against a fair benchmark. A steadier fund beats a jumpy one at the same headline return.',
  },
  {
    icon: '🛡️',
    name: 'Downside protection',
    detail: 'How badly the fund fell in bad periods, measured through maximum drawdown and Sortino, which looks only at loss-side volatility. Protecting capital in downturns matters more than upside in booms.',
  },
  {
    icon: '💰',
    name: 'Cost',
    detail: 'The drag a fund\u2019s expense ratio puts on long-term compounding, judged against its category. Small fee differences compound into large gaps over decades, so lower cost scores higher.',
  },
  {
    icon: '🧩',
    name: 'Concentration',
    detail: 'How diversified the portfolio is versus how much it leans on a handful of holdings. Heavy single-stock or single-sector bets raise the concentration risk the score reflects.',
  },
  {
    icon: '🎯',
    name: 'Consistency',
    detail: 'The strength of the track record: whether returns hold up across 1Y, 3Y, and 5Y rather than depending on one lucky year, the fund scale and AUM as a liquidity proxy, and how long it has been running.',
  },
]

const WEIGHT_PROFILES = [
  { profile: 'Equity (large, mid, small, flexi)', returns: 30, risk: 10, downside: 5, cost: 15, conc: 5, consistency: 35 },
  { profile: 'Index funds', returns: 20, risk: 10, downside: 10, cost: 40, conc: 5, consistency: 15 },
  { profile: 'Debt funds', returns: 15, risk: 15, downside: 25, cost: 20, conc: 10, consistency: 15 },
  { profile: 'Hybrid / multi-asset', returns: 15, risk: 25, downside: 25, cost: 15, conc: 5, consistency: 15 },
]

const VERDICT_BANDS = [
  { band: '7.0 and above', verdict: 'Strong Buy', meaning: 'Top of its category on the blended factors, with the required confidence and peer position.' },
  { band: '5.5 to 6.9', verdict: 'Buy', meaning: 'A solid, above-average choice within its peer group.' },
  { band: '4.0 to 5.4', verdict: 'Hold', meaning: 'A middle-of-the-pack fund. Fine to keep, worth comparing against category leaders.' },
  { band: '2.5 to 3.9', verdict: 'Underweight', meaning: 'Below its peers on most factors. Review why you hold it.' },
  { band: 'Below 2.5', verdict: 'Avoid', meaning: 'Weak across the board relative to its category.' },
]

const FAQS = [
  {
    q: 'What does a score out of 10 actually mean?',
    a: 'It is the weighted average of six factor scores, each rated from 0 to 10, rolled into one number. A 7 or above means the fund sits near the top of its category once returns, risk, downside, cost, concentration, and consistency are all considered together.',
  },
  {
    q: 'Do you rank every fund against every other fund?',
    a: 'No. A fund is scored only against its own category peers, so a small-cap fund is judged against other small-cap funds, never against a liquid fund. That keeps the comparison fair.',
  },
  {
    q: 'Why is the fund with the highest 1-year return not always on top?',
    a: 'Because a single strong year is the weakest predictor of the future. The 5-year record carries the most weight, and an extreme recent run-up is flagged and capped so short-lived spikes cannot buy a fund a top rating.',
  },
  {
    q: 'Can I change the weights myself?',
    a: 'Yes. The Scoring Lab lets you move every weight and instantly re-rank funds to match what you care about, whether that is low cost, downside protection, or raw returns. The default weights are shown openly here.',
  },
  {
    q: 'What happens when data is missing?',
    a: 'A fund is never given a fake number. Missing inputs lower the confidence attached to its score, and that reduced confidence is shown alongside the rating so you know how complete the picture is.',
  },
  {
    q: 'Is this investment advice?',
    a: 'No. It is a free, educational research aid that shows how funds compare on objective, published factors. It is designed to inform your own decision, not to replace a professional advisor.',
  },
]

function Th({ children }) {
  return (
    <th className="text-left px-3 py-2.5 font-semibold whitespace-nowrap" style={{ color: 'var(--text-secondary)' }}>{children}</th>
  )
}

export default function HowWeScore() {
  const faqLd = {
    '@context': 'https://schema.org',
    '@type': 'FAQPage',
    mainEntity: FAQS.map(f => ({
      '@type': 'Question',
      name: f.q,
      acceptedAnswer: { '@type': 'Answer', text: f.a },
    })),
  }

  return (
    <div className="max-w-5xl mx-auto space-y-8 pb-4">
      <SEO
        path="/how-we-score"
        meta={{
          title: 'How We Score Mutual Funds — Our Transparent /10 Rating Methodology | MF Assessor',
          description: 'The exact, open methodology behind every mutual fund score at Mutual Fund Assessor. Six factors, category-aware weights, peer-relative ranking, and verdict bands. Free and fully transparent.',
          keywords: 'mutual fund scoring methodology, how mutual funds are rated India, fund rating explained, mutual fund score out of 10, peer ranked mutual funds, transparent fund scoring, mutual fund analysis methodology',
          type: 'article',
        }}
      />
      <Helmet>
        <script type="application/ld+json">{JSON.stringify(faqLd)}</script>
      </Helmet>

      <header className="space-y-3">
        <nav className="text-xs" style={{ color: 'var(--text-tertiary)' }} aria-label="Breadcrumb">
          <Link to="/" className="hover:underline">Home</Link>
          <span className="mx-1.5">/</span>
          <span style={{ color: 'var(--text-secondary)' }}>How we score</span>
        </nav>
        <h1 className="text-2xl sm:text-3xl font-black" style={{ color: 'var(--text-primary)' }}>
          How we score mutual funds
        </h1>
        <p className="text-sm sm:text-base leading-relaxed" style={{ color: 'var(--text-secondary)' }}>
          Every fund on Mutual Fund Assessor carries a score out of 10. We believe clear, honest fund analysis is a
          right, not a paid privilege, so the full method is published here for anyone to read, question, and even
          override. No login, no fee, no hidden model.
        </p>
      </header>

      {/* One-line summary */}
      <section className="rounded-xl border p-5" style={{ backgroundColor: 'rgba(16,185,129,0.06)', borderColor: 'rgba(16,185,129,0.25)' }}>
        <p className="text-sm sm:text-base leading-relaxed" style={{ color: 'var(--text-primary)' }}>
          <strong>The short version:</strong> each fund earns six factor scores from 0 to 10. We take a weighted
          average of those six, and that becomes the score out of 10 you see. The only judgement call is how much each
          factor is weighted, and those weights are shown below and are yours to change.
        </p>
      </section>

      {/* Six factors */}
      <section className="space-y-4">
        <h2 className="text-xl font-bold" style={{ color: 'var(--text-primary)' }}>The six factors behind every score</h2>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          {FACTORS.map(f => (
            <div key={f.name} className="rounded-xl border p-4" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
              <div className="flex items-center gap-2 mb-1.5">
                <span className="text-xl" aria-hidden="true">{f.icon}</span>
                <h3 className="font-bold" style={{ color: 'var(--text-primary)' }}>{f.name}</h3>
              </div>
              <p className="text-sm leading-relaxed" style={{ color: 'var(--text-secondary)' }}>{f.detail}</p>
            </div>
          ))}
        </div>
      </section>

      {/* Weights by category */}
      <section className="space-y-3">
        <h2 className="text-xl font-bold" style={{ color: 'var(--text-primary)' }}>Weights adapt to the fund type</h2>
        <p className="text-sm leading-relaxed" style={{ color: 'var(--text-secondary)' }}>
          A single set of weights would be unfair, because what makes a good index fund is not what makes a good debt
          fund. So each category uses its own profile. For an index fund, cost dominates. For a debt fund, downside
          protection matters most. The figures below are the actual default weights, in percent.
        </p>
        <div className="overflow-x-auto rounded-xl border" style={{ borderColor: 'var(--border-primary)' }}>
          <table className="w-full text-sm">
            <thead>
              <tr style={{ backgroundColor: 'var(--page-bg)' }}>
                <Th>Fund type</Th>
                <Th>Returns</Th>
                <Th>Risk-adj.</Th>
                <Th>Downside</Th>
                <Th>Cost</Th>
                <Th>Concen.</Th>
                <Th>Consist.</Th>
              </tr>
            </thead>
            <tbody>
              {WEIGHT_PROFILES.map(p => (
                <tr key={p.profile} className="border-t" style={{ borderColor: 'var(--border-primary)' }}>
                  <td className="px-3 py-2.5 font-medium" style={{ color: 'var(--text-primary)' }}>{p.profile}</td>
                  <td className="px-3 py-2.5" style={{ color: 'var(--text-secondary)' }}>{p.returns}%</td>
                  <td className="px-3 py-2.5" style={{ color: 'var(--text-secondary)' }}>{p.risk}%</td>
                  <td className="px-3 py-2.5" style={{ color: 'var(--text-secondary)' }}>{p.downside}%</td>
                  <td className="px-3 py-2.5" style={{ color: 'var(--text-secondary)' }}>{p.cost}%</td>
                  <td className="px-3 py-2.5" style={{ color: 'var(--text-secondary)' }}>{p.conc}%</td>
                  <td className="px-3 py-2.5" style={{ color: 'var(--text-secondary)' }}>{p.consistency}%</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="text-xs" style={{ color: 'var(--text-tertiary)' }}>
          Each row adds up to 100%. These are starting points. In the Scoring Lab you can set your own weights and
          watch the rankings update live.
        </p>
      </section>

      {/* From score to verdict */}
      <section className="space-y-3">
        <h2 className="text-xl font-bold" style={{ color: 'var(--text-primary)' }}>From a score to a verdict</h2>
        <p className="text-sm leading-relaxed" style={{ color: 'var(--text-secondary)' }}>
          The score out of 10 maps to a plain-language verdict so you can read it at a glance. A verdict is earned only
          when the fund also clears our confidence and peer-position checks, so a high number on thin data will not be
          labelled Strong Buy.
        </p>
        <div className="overflow-x-auto rounded-xl border" style={{ borderColor: 'var(--border-primary)' }}>
          <table className="w-full text-sm">
            <thead>
              <tr style={{ backgroundColor: 'var(--page-bg)' }}>
                <Th>Score</Th>
                <Th>Verdict</Th>
                <Th>What it means</Th>
              </tr>
            </thead>
            <tbody>
              {VERDICT_BANDS.map(v => (
                <tr key={v.verdict} className="border-t" style={{ borderColor: 'var(--border-primary)' }}>
                  <td className="px-3 py-2.5 font-semibold whitespace-nowrap" style={{ color: 'var(--text-primary)' }}>{v.band}</td>
                  <td className="px-3 py-2.5 font-bold whitespace-nowrap" style={{ color: 'var(--text-primary)' }}>{v.verdict}</td>
                  <td className="px-3 py-2.5" style={{ color: 'var(--text-secondary)' }}>{v.meaning}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* Peer-relative */}
      <section className="rounded-xl border p-5 space-y-2" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
        <h2 className="text-lg font-bold" style={{ color: 'var(--text-primary)' }}>We rank funds against their peers, not the whole market</h2>
        <p className="text-sm leading-relaxed" style={{ color: 'var(--text-secondary)' }}>
          Ranking a mid-cap fund against a liquid fund tells you nothing useful. Every fund is placed inside its own
          category cohort and given a peer rank and tier there. That is why the site shows lines like number 3 of 42
          peers. It answers the real question: among funds doing the same job, how does this one stack up?
        </p>
      </section>

      {/* Guards */}
      <section className="space-y-3">
        <h2 className="text-xl font-bold" style={{ color: 'var(--text-primary)' }}>Guards against hype and junk</h2>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div className="rounded-xl border p-4" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
            <h3 className="font-semibold text-sm mb-1" style={{ color: 'var(--text-primary)' }}>Bubble check on hot funds</h3>
            <p className="text-sm leading-relaxed" style={{ color: 'var(--text-secondary)' }}>
              When a fund's 1-year return runs far ahead of its longer record, the score is capped and flagged. A
              fund up 100 percent in a year cannot ride that spike to the top of its category.
            </p>
          </div>
          <div className="rounded-xl border p-4" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
            <h3 className="font-semibold text-sm mb-1" style={{ color: 'var(--text-primary)' }}>Dead and closed funds removed</h3>
            <p className="text-sm leading-relaxed" style={{ color: 'var(--text-secondary)' }}>
              Fixed maturity plans, closed-end series, segregated portfolios, and interval schemes are filtered out of
              the rankings, so what you compare are live, open funds you can actually invest in.
            </p>
          </div>
        </div>
      </section>

      {/* Try it yourself */}
      <section className="rounded-xl border p-5 space-y-3" style={{ backgroundColor: 'rgba(99,102,241,0.06)', borderColor: 'rgba(99,102,241,0.25)' }}>
        <h2 className="text-lg font-bold" style={{ color: 'var(--text-primary)' }}>Do not take our word for it. Change the weights.</h2>
        <p className="text-sm leading-relaxed" style={{ color: 'var(--text-secondary)' }}>
          Transparency only counts if you can test it. The Scoring Lab exposes every weight above and re-ranks the
          entire universe the moment you move a slider. Prefer cheap index funds? Push cost up. Care most about not
          losing money? Push downside up. The engine is the same one that powers every score on the site.
        </p>
        <div className="flex flex-wrap gap-2">
          <Link to="/scoring-lab" className="text-sm font-medium px-4 py-2 rounded-lg text-white bg-indigo-600 hover:bg-indigo-700 transition-colors">Open the Scoring Lab →</Link>
          <Link to="/top-funds" className="text-sm font-medium px-4 py-2 rounded-lg border transition-colors hover:border-indigo-400" style={{ borderColor: 'var(--border-primary)', color: 'var(--text-secondary)' }}>See the ranked funds</Link>
        </div>
      </section>

      {/* FAQ */}
      <section className="space-y-3">
        <h2 className="text-xl font-bold" style={{ color: 'var(--text-primary)' }}>Common questions about the score</h2>
        <div className="space-y-3">
          {FAQS.map(f => (
            <div key={f.q} className="rounded-xl border p-4" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
              <h3 className="font-semibold text-sm mb-1" style={{ color: 'var(--text-primary)' }}>{f.q}</h3>
              <p className="text-sm leading-relaxed" style={{ color: 'var(--text-secondary)' }}>{f.a}</p>
            </div>
          ))}
        </div>
      </section>

      {/* Internal links */}
      <section className="grid grid-cols-1 sm:grid-cols-3 gap-3">
        {[
          { to: '/top-funds', icon: '🏆', title: 'Top rated funds', body: 'See the scores in action across 28 categories.' },
          { to: '/screener', icon: '🔎', title: 'Fund screener', body: 'Filter every fund by returns, risk, and cost.' },
          { to: '/glossary', icon: '📚', title: 'Learn the terms', body: 'Sharpe, Sortino, alpha, and drawdown explained.' },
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
