import { useState, useMemo } from 'react'
import { Link } from 'react-router-dom'
import SEO from '../components/SEO'
import SEBIDisclaimer from '../components/SEBIDisclaimer'
import { formatINR, formatINRFull } from '../lib/format'
import { computeSip } from '../lib/sip'
import { InputField, ResultCard, InfoBox, MiniAreaChart } from '../components/calcAtoms'

const FAQS = [
  {
    q: 'What is a SIP?',
    a: 'A Systematic Investment Plan lets you invest a fixed amount into a mutual fund every month. Instead of timing the market, you buy more units when prices are low and fewer when prices are high. Over years this rupee cost averaging smooths out volatility and lets compounding do the heavy lifting.',
  },
  {
    q: 'How is the SIP maturity amount calculated?',
    a: 'Each monthly contribution earns a compounded return until the end of your horizon. This calculator compounds every instalment month by month, so an early instalment grows for the full period while a recent one has only just started. That is why the final corpus is far larger than the money you put in.',
  },
  {
    q: 'What return should I assume?',
    a: 'Indian equity funds have historically delivered roughly 11 to 14 percent a year over long periods, though any single year can be sharply higher or lower. Debt funds sit lower. Returns are never guaranteed, so it helps to run a conservative and an optimistic number and plan for the lower one.',
  },
  {
    q: 'What is a step-up SIP?',
    a: 'A step-up SIP raises your monthly amount by a fixed percentage every year, usually to match salary hikes. Even a 10 percent annual step-up can add a large chunk to your final corpus because the extra money also compounds for years.',
  },
  {
    q: 'Is this SIP calculator free?',
    a: 'Yes. Mutual Fund Assessor is free to use. We believe financial literacy is a universal right, so every tool here stays open with no paywall and no login required.',
  },
]

export default function SipCalculator() {
  const [sip, setSip] = useState(5000)
  const [ret, setRet] = useState(12)
  const [years, setYears] = useState(15)
  const [stepUp, setStepUp] = useState(10)
  const [showLumpsum, setShowLumpsum] = useState(false)

  const calc = useMemo(() => computeSip({ sip, ret, years, stepUp }), [sip, ret, years, stepUp])
  const roi = calc.totalInvested > 0 ? ((calc.wealthGained / calc.totalInvested) * 100).toFixed(0) : 0

  return (
    <div className="max-w-5xl mx-auto space-y-8 pb-4">
      <SEO path="/sip-calculator" />

      <header className="space-y-2">
        <h1 className="text-2xl sm:text-3xl font-black" style={{ color: 'var(--text-primary)' }}>
          SIP Calculator
        </h1>
        <p className="text-sm sm:text-base leading-relaxed" style={{ color: 'var(--text-secondary)' }}>
          See how a monthly mutual fund SIP grows over time. Adjust the amount, return, horizon, and annual step-up
          to watch the power of compounding play out. Free, instant, and no sign-up needed.
        </p>
      </header>

      {/* Calculator */}
      <section className="rounded-2xl border p-4 sm:p-6 space-y-6" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          <InputField label="Monthly SIP Amount" prefix="₹" value={sip} onChange={setSip} min={500} max={500000} step={500} hint="Amount you invest every month" />
          <InputField label="Expected Annual Return" suffix="%" value={ret} onChange={setRet} min={4} max={30} step={0.5} hint="Long-run equity average: 12 to 15%" />
          <InputField label="Investment Period" suffix="yrs" value={years} onChange={setYears} min={1} max={40} hint="How long you plan to invest" />
          <InputField label="Annual Step-up" suffix="%" value={stepUp} onChange={setStepUp} min={0} max={25} hint="Raise the SIP by this % each year" />
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          <ResultCard label="Total Invested" value={formatINR(calc.totalInvested)} sub={formatINRFull(calc.totalInvested)} />
          <ResultCard label="Expected Corpus (with step-up)" value={formatINR(calc.corpusWithStep)} sub={formatINRFull(calc.corpusWithStep)} color="#10b981" large />
          <ResultCard label="Corpus (without step-up)" value={formatINR(calc.corpusNoStep)} sub={formatINRFull(calc.corpusNoStep)} />
          <ResultCard label="Wealth Gained" value={formatINR(calc.wealthGained)} sub={`${roi}% return on the money you invested`} color="#10b981" />
        </div>

        <div className="flex items-center gap-3">
          <button
            onClick={() => setShowLumpsum(!showLumpsum)}
            className={`text-sm font-medium px-4 py-2 rounded-lg border transition-colors ${showLumpsum ? 'bg-indigo-600 text-white border-indigo-600' : ''}`}
            style={!showLumpsum ? { borderColor: 'var(--border-primary)', color: 'var(--text-secondary)', backgroundColor: 'var(--card-bg)' } : undefined}
          >
            {showLumpsum ? '✓ ' : ''}SIP vs Lumpsum Comparison
          </button>
        </div>

        {showLumpsum && (
          <div className="rounded-xl border p-4 space-y-3" style={{ backgroundColor: 'var(--page-bg)', borderColor: 'var(--border-primary)' }}>
            <p className="text-sm font-semibold" style={{ color: 'var(--text-primary)' }}>If you invested {formatINR(calc.totalInvested)} as a lumpsum at the start:</p>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
              <ResultCard label="Lumpsum Corpus" value={formatINR(calc.lumpsumCorpus)} color="#8b5cf6" />
              <ResultCard label="SIP Corpus (with step-up)" value={formatINR(calc.corpusWithStep)} color="#10b981" />
              <ResultCard label="Difference" value={formatINR(calc.lumpsumCorpus - calc.corpusWithStep)} sub={calc.lumpsumCorpus > calc.corpusWithStep ? 'Lumpsum wins (money in market longer)' : 'SIP wins (rupee cost averaging)'} color={calc.lumpsumCorpus > calc.corpusWithStep ? '#8b5cf6' : '#10b981'} />
            </div>
            <InfoBox>
              A lumpsum usually wins on paper because the full amount stays invested for the entire period. A SIP wins in real life because committing ₹{(Number(sip) || 0).toLocaleString('en-IN')} a month is far easier than {formatINR(calc.totalInvested)} upfront, and you keep buying through market dips.
            </InfoBox>
          </div>
        )}

        <MiniAreaChart data={calc.chartData} />
      </section>

      {/* How it works */}
      <section className="space-y-4">
        <h2 className="text-xl font-bold" style={{ color: 'var(--text-primary)' }}>How a SIP builds wealth</h2>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          {[
            { icon: '🔁', title: 'Rupee cost averaging', body: 'A fixed monthly amount buys more units when the market falls and fewer when it rises. Your average cost per unit stays lower than trying to time the market.' },
            { icon: '📈', title: 'Compounding', body: 'Returns earn their own returns. The corpus grows slowly at first, then accelerates sharply in the later years, which is why starting early matters more than investing large sums.' },
            { icon: '🪜', title: 'Step-up discipline', body: 'Raising your SIP a little each year, in line with your income, quietly multiplies the final corpus because every increase compounds for the remaining years.' },
          ].map(card => (
            <div key={card.title} className="rounded-xl border p-4" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
              <div className="text-2xl mb-2">{card.icon}</div>
              <h3 className="font-semibold mb-1" style={{ color: 'var(--text-primary)' }}>{card.title}</h3>
              <p className="text-sm leading-relaxed" style={{ color: 'var(--text-secondary)' }}>{card.body}</p>
            </div>
          ))}
        </div>
        <InfoBox icon="⏳">
          The single biggest lever is time. A ₹5,000 SIP started at 25 can end up worth far more at 55 than a ₹15,000 SIP started at 40, purely because the early money compounds for three extra decades.
        </InfoBox>
      </section>

      {/* Next steps / internal links */}
      <section className="space-y-4">
        <h2 className="text-xl font-bold" style={{ color: 'var(--text-primary)' }}>Turn the plan into a portfolio</h2>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          {[
            { to: '/best-elss-funds', icon: '🧾', title: 'Best ELSS tax-saving funds', body: 'Start a SIP that also saves tax under Section 80C.' },
            { to: '/top-funds', icon: '🏆', title: 'Peer-ranked top funds', body: 'See quality picks across 28 categories with factor scores.' },
            { to: '/explorer', icon: '🔍', title: 'Find and compare funds', body: 'Search any Indian mutual fund and study its full history.' },
            { to: '/mutual-fund-basics', icon: '📚', title: 'Mutual fund basics', body: 'New to investing? Learn how funds and SIPs actually work.' },
          ].map(link => (
            <Link key={link.to} to={link.to} className="rounded-xl border p-4 flex items-start gap-3 transition-colors hover:border-indigo-400" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
              <span className="text-2xl leading-none">{link.icon}</span>
              <span>
                <span className="block font-semibold" style={{ color: 'var(--text-primary)' }}>{link.title}</span>
                <span className="block text-sm mt-0.5" style={{ color: 'var(--text-secondary)' }}>{link.body}</span>
              </span>
            </Link>
          ))}
        </div>
      </section>

      {/* FAQ */}
      <section className="space-y-4">
        <h2 className="text-xl font-bold" style={{ color: 'var(--text-primary)' }}>SIP calculator FAQ</h2>
        <div className="space-y-3">
          {FAQS.map(item => (
            <details key={item.q} className="rounded-xl border p-4 group" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
              <summary className="font-semibold cursor-pointer list-none flex items-center justify-between" style={{ color: 'var(--text-primary)' }}>
                {item.q}
                <span className="ml-3 text-indigo-500 transition-transform group-open:rotate-45">+</span>
              </summary>
              <p className="mt-2 text-sm leading-relaxed" style={{ color: 'var(--text-secondary)' }}>{item.a}</p>
            </details>
          ))}
        </div>
      </section>

      <SEBIDisclaimer compact />
    </div>
  )
}
