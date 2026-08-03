import { Link } from 'react-router-dom'
import SEO from '../components/SEO'
import SEBIDisclaimer from '../components/SEBIDisclaimer'

const FUND_TYPES = [
  { icon: '📈', name: 'Equity funds', body: 'Invest mainly in stocks. Higher growth potential and higher swings. Best for goals 5+ years away. Includes large, mid, small, flexi, and ELSS.' },
  { icon: '🏦', name: 'Debt funds', body: 'Lend to governments and companies. Steadier and lower risk than equity. Useful for short horizons and parking money.' },
  { icon: '⚖️', name: 'Hybrid funds', body: 'Mix equity and debt in one fund. A middle path for first-time or cautious investors who want some growth with a cushion.' },
  { icon: '📊', name: 'Index funds', body: 'Quietly track a benchmark like the Nifty 50 at very low cost. No fund manager guesswork, just the market return minus a tiny fee.' },
  { icon: '🧾', name: 'ELSS (tax saver)', body: 'Equity funds that also give a Section 80C tax deduction, with a 3-year lock-in. The shortest lock-in among tax-saving options.' },
  { icon: '🌍', name: 'International funds', body: 'Invest in overseas markets like the US. Adds geographic diversification, with currency movement as an extra factor.' },
]

const TERMS = [
  { term: 'NAV', body: 'Net Asset Value, the per-unit price of a fund. It updates once a day after markets close.' },
  { term: 'SIP', body: 'Systematic Investment Plan, a fixed amount invested every month instead of a lumpsum.' },
  { term: 'Expense ratio', body: 'The annual fee a fund charges, as a percentage. Lower is better because it compounds against you over time.' },
  { term: 'AUM', body: 'Assets Under Management, the total money a fund is running. A rough size indicator.' },
  { term: 'Exit load', body: 'A small fee charged if you redeem too early, often within a year. Meant to discourage quick exits.' },
  { term: 'CAGR', body: 'Compound Annual Growth Rate, the smoothed yearly return over a period. The fairest way to compare funds.' },
]

const STEPS = [
  { n: 1, title: 'Set your goal and horizon', body: 'Decide what the money is for and when you need it. Longer horizons can take more equity, short ones lean debt.' },
  { n: 2, title: 'Pick the right category', body: 'Match fund type to your goal and comfort with risk. A first equity fund is often a flexi cap or an index fund.' },
  { n: 3, title: 'Start a SIP you can sustain', body: 'Begin with an amount you can keep up every month, even a small one. Consistency beats a large one-off.' },
  { n: 4, title: 'Review once or twice a year', body: 'Check that funds still fit your plan. Avoid reacting to every market headline. Time in the market matters more.' },
]

export default function MutualFundBasics() {
  return (
    <div className="max-w-5xl mx-auto space-y-8 pb-4">
      <SEO path="/mutual-fund-basics" />

      <header className="space-y-2">
        <h1 className="text-2xl sm:text-3xl font-black" style={{ color: 'var(--text-primary)' }}>
          Mutual Fund Basics for Beginners
        </h1>
        <p className="text-sm sm:text-base leading-relaxed" style={{ color: 'var(--text-secondary)' }}>
          A plain-language guide to mutual fund investing in India. Learn what a fund is, how NAV and SIP work, the
          main fund types, and how to start with as little as ₹500 a month. Free to read, with no sign-up.
        </p>
      </header>

      {/* What is a mutual fund */}
      <section className="space-y-3">
        <h2 className="text-xl font-bold" style={{ color: 'var(--text-primary)' }}>What is a mutual fund?</h2>
        <p className="text-sm leading-relaxed" style={{ color: 'var(--text-secondary)' }}>
          A mutual fund pools money from many investors and hands it to a professional fund manager, who buys a basket
          of stocks or bonds on everyone's behalf. When you invest, you receive units priced at the fund's NAV. As the
          underlying holdings rise or fall, so does the NAV, and so does the value of your units. This lets a small
          investor own a diversified, professionally run portfolio for a modest fee.
        </p>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          {[
            { icon: '🤝', title: 'Pooled and diversified', body: 'Your money spreads across dozens of securities, so no single stock can sink you.' },
            { icon: '👔', title: 'Professionally managed', body: 'A fund manager and research team handle the buying, selling, and monitoring.' },
            { icon: '🛡️', title: 'Regulated by SEBI', body: 'Indian mutual funds follow strict SEBI rules on disclosure, costs, and safety.' },
          ].map(card => (
            <div key={card.title} className="rounded-xl border p-4" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
              <div className="text-2xl mb-2">{card.icon}</div>
              <h3 className="font-semibold mb-1" style={{ color: 'var(--text-primary)' }}>{card.title}</h3>
              <p className="text-sm leading-relaxed" style={{ color: 'var(--text-secondary)' }}>{card.body}</p>
            </div>
          ))}
        </div>
      </section>

      {/* Key terms */}
      <section className="space-y-3">
        <div className="flex items-center justify-between flex-wrap gap-2">
          <h2 className="text-xl font-bold" style={{ color: 'var(--text-primary)' }}>Key terms in one minute</h2>
          <Link to="/glossary" className="text-sm font-medium text-indigo-500 hover:underline">Full glossary →</Link>
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          {TERMS.map(t => (
            <div key={t.term} className="rounded-xl border p-4" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
              <p className="font-semibold" style={{ color: 'var(--text-primary)' }}>{t.term}</p>
              <p className="text-sm mt-0.5 leading-relaxed" style={{ color: 'var(--text-secondary)' }}>{t.body}</p>
            </div>
          ))}
        </div>
      </section>

      {/* Types of funds */}
      <section className="space-y-3">
        <h2 className="text-xl font-bold" style={{ color: 'var(--text-primary)' }}>Main types of mutual funds</h2>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          {FUND_TYPES.map(f => (
            <div key={f.name} className="rounded-xl border p-4 flex items-start gap-3" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
              <span className="text-2xl leading-none">{f.icon}</span>
              <span>
                <span className="block font-semibold" style={{ color: 'var(--text-primary)' }}>{f.name}</span>
                <span className="block text-sm mt-0.5 leading-relaxed" style={{ color: 'var(--text-secondary)' }}>{f.body}</span>
              </span>
            </div>
          ))}
        </div>
      </section>

      {/* Direct vs regular */}
      <section className="space-y-3">
        <h2 className="text-xl font-bold" style={{ color: 'var(--text-primary)' }}>Direct vs Regular plans</h2>
        <p className="text-sm leading-relaxed" style={{ color: 'var(--text-secondary)' }}>
          Every fund comes in two flavours. A <strong style={{ color: 'var(--text-primary)' }}>Regular plan</strong> pays a
          commission to a distributor, baked into a higher expense ratio. A <strong style={{ color: 'var(--text-primary)' }}>Direct plan</strong> cuts
          out that commission, so its expense ratio is lower and its NAV grows a little faster. Over 15 to 20 years that
          gap can add up to lakhs. If you are comfortable choosing funds yourself, Direct plans keep more of the return
          in your pocket.
        </p>
      </section>

      {/* How to start */}
      <section className="space-y-3">
        <h2 className="text-xl font-bold" style={{ color: 'var(--text-primary)' }}>How to start investing</h2>
        <div className="space-y-3">
          {STEPS.map(step => (
            <div key={step.n} className="rounded-xl border p-4 flex items-start gap-3" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
              <span className="w-7 h-7 shrink-0 rounded-full flex items-center justify-center text-sm font-bold" style={{ backgroundColor: 'rgba(99,102,241,0.12)', color: '#6366f1' }}>{step.n}</span>
              <span>
                <span className="block font-semibold" style={{ color: 'var(--text-primary)' }}>{step.title}</span>
                <span className="block text-sm mt-0.5 leading-relaxed" style={{ color: 'var(--text-secondary)' }}>{step.body}</span>
              </span>
            </div>
          ))}
        </div>
      </section>

      {/* Internal links */}
      <section className="grid grid-cols-1 sm:grid-cols-3 gap-3">
        {[
          { to: '/sip-calculator', icon: '🧮', title: 'SIP calculator', body: 'See how a monthly SIP grows over the years.' },
          { to: '/best-elss-funds', icon: '🧾', title: 'Best ELSS funds', body: 'Save tax under 80C with equity growth.' },
          { to: '/top-funds', icon: '🏆', title: 'Top funds', body: 'Peer-ranked picks across 28 categories.' },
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
