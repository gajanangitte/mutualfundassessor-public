import { useState, useRef, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'

/**
 * Dictionary of financial jargon with simple definitions.
 * Keys are lowercase terms. `slug` matches the glossary page anchor.
 */
const JARGON = {
  nav: {
    term: 'NAV',
    definition: 'Net Asset Value — the price of one unit of a mutual fund, calculated daily. Like a "share price" for mutual funds.',
    slug: 'nav-net-asset-value',
  },
  xirr: {
    term: 'XIRR',
    definition: 'Extended Internal Rate of Return — your actual annualized return accounting for all your SIP dates and amounts. More accurate than simple returns.',
    slug: 'xirr-extended-internal-rate-of-return',
  },
  cagr: {
    term: 'CAGR',
    definition: 'Compound Annual Growth Rate — the average yearly return if the investment grew at a steady rate. Best for comparing fund performance over time.',
    slug: 'cagr-compound-annual-growth-rate',
  },
  sip: {
    term: 'SIP',
    definition: 'Systematic Investment Plan — investing a fixed amount every month automatically. Reduces risk through "rupee cost averaging".',
    slug: 'sip-systematic-investment-plan',
  },
  aum: {
    term: 'AUM',
    definition: 'Assets Under Management — total money managed by the fund across all investors. Larger AUM generally means more trust and liquidity.',
    slug: 'aum-assets-under-management',
  },
  'sharpe ratio': {
    term: 'Sharpe Ratio',
    definition: 'Measures return earned per unit of risk taken. Higher is better — above 1.0 is good, above 2.0 is excellent. Helps compare funds with different risk levels.',
    slug: 'sharpe-ratio',
  },
  sharpe: {
    term: 'Sharpe Ratio',
    definition: 'Measures return earned per unit of risk taken. Higher is better — above 1.0 is good, above 2.0 is excellent.',
    slug: 'sharpe-ratio',
  },
  'sortino ratio': {
    term: 'Sortino Ratio',
    definition: 'Like Sharpe Ratio but only penalizes downside risk (losses), not upside volatility. Higher is better. More useful for funds that have occasional big gains.',
    slug: 'sortino-ratio',
  },
  sortino: {
    term: 'Sortino Ratio',
    definition: 'Like Sharpe but only penalizes downside risk (losses). Higher is better.',
    slug: 'sortino-ratio',
  },
  'max drawdown': {
    term: 'Max Drawdown',
    definition: 'The biggest peak-to-trough drop in fund value. Shows the worst-case loss you could have experienced. E.g., -30% means the fund fell 30% from its high.',
    slug: 'max-drawdown',
  },
  drawdown: {
    term: 'Max Drawdown',
    definition: 'The biggest peak-to-trough drop in fund value — the worst-case loss scenario.',
    slug: 'max-drawdown',
  },
  volatility: {
    term: 'Volatility',
    definition: 'How much a fund\'s returns swing up and down. High volatility = more unpredictable. Measured as standard deviation of daily returns, annualized.',
    slug: 'standard-deviation-volatility',
  },
  'standard deviation': {
    term: 'Standard Deviation',
    definition: 'A measure of how spread out daily returns are from the average. Higher = more volatile and risky. Lower = more consistent.',
    slug: 'standard-deviation-volatility',
  },
  alpha: {
    term: 'Alpha',
    definition: 'Extra return a fund generates above its benchmark index (like Nifty 50). Positive alpha = fund manager is adding value. Negative = underperforming.',
    slug: 'alpha',
  },
  beta: {
    term: 'Beta',
    definition: 'How much a fund moves relative to the market. Beta 1.0 = moves with market. Beta 1.5 = 50% more volatile. Beta 0.7 = 30% less volatile.',
    slug: 'beta',
  },
  'expense ratio': {
    term: 'Expense Ratio (BER)',
    definition: 'Base Expense Ratio — the annual fee charged by the fund (as % of AUM). From April 2026, SEBI replaced TER with BER which excludes brokerage and taxes. Lower is better — 0.5% vs 1.5% can mean lakhs over decades.',
    slug: 'expense-ratio-ter',
  },
  ter: {
    term: 'BER (Base Expense Ratio)',
    definition: 'Replaced the old TER from April 2026. Covers only management fees and admin costs — brokerage, STT, GST are now shown separately. Lower BER = more of your returns stay with you.',
    slug: 'expense-ratio-ter',
  },
  expense_ratio: {
    term: 'Expense Ratio (BER)',
    definition: 'Base Expense Ratio — the annual management fee. From April 2026, brokerage and taxes are excluded and shown separately. Index/ETF funds capped at 0.90%.',
    slug: 'expense-ratio-ter',
  },
  'z-score': {
    term: 'Z-Score',
    definition: 'Measures how many standard deviations away a data point is from the average. Z-score ±2.5 = unusual, ±3 = very unusual, ±4 = extremely rare.',
    slug: 'standard-deviation-volatility',
  },
  elss: {
    term: 'ELSS',
    definition: 'Equity Linked Savings Scheme — tax-saving mutual funds under Section 80C. Save up to ₹46,800 in taxes per year. 3-year lock-in period.',
    slug: 'elss-tax-saving-fund',
  },
  'lump sum': {
    term: 'Lump Sum',
    definition: 'A one-time large investment, as opposed to monthly SIP. Better when you have a windfall and market is at a reasonable level.',
    slug: 'lump-sum',
  },
  correlation: {
    term: 'Correlation',
    definition: 'How similarly two funds move. +1.0 = identical movement, 0 = no relation, -1.0 = opposite. High correlation between your funds means less diversification.',
    slug: 'correlation',
  },
  diversification: {
    term: 'Diversification',
    definition: 'Spreading investments across different fund types/sectors to reduce risk. "Don\'t put all eggs in one basket."',
    slug: 'diversification',
  },
  'exit load': {
    term: 'Exit Load',
    definition: 'A fee charged when you sell/redeem your fund units before a certain period (usually 1 year). Typically 1% for equity funds if redeemed within 12 months.',
    slug: 'exit-load',
  },
  ltcg: {
    term: 'LTCG',
    definition: 'Long Term Capital Gains — tax on profits from equity funds held for 1+ year. Currently 10% on gains above ₹1 lakh per year.',
    slug: 'ltcg-long-term-capital-gains',
  },
  stcg: {
    term: 'STCG',
    definition: 'Short Term Capital Gains — tax on profits from equity funds held for less than 1 year. Currently 15%.',
    slug: 'stcg-short-term-capital-gains',
  },
  var: {
    term: 'VaR (Value at Risk)',
    definition: 'The maximum expected loss over a given time period at a confidence level. E.g., 95% daily VaR of 2% means: on 95% of days, you won\'t lose more than 2%.',
    slug: 'standard-deviation-volatility',
  },
  'rolling returns': {
    term: 'Rolling Returns',
    definition: 'Returns calculated over overlapping time periods (e.g., every 3-year window). Shows consistency — a fund with good rolling returns is reliable, not just lucky.',
    slug: 'rolling-returns',
  },
  'r-squared': {
    term: 'R-Squared',
    definition: 'How closely a fund follows its benchmark (0-100%). R² of 90% means 90% of the fund\'s movement is explained by its benchmark. Low R² means the fund takes its own path.',
    slug: 'r-squared',
  },
  percentile: {
    term: 'Percentile',
    definition: 'Your fund\'s rank compared to peers. 90th percentile = better than 90% of similar funds. 50th = average. Higher is better.',
    slug: 'standard-deviation-volatility',
  },
  rebalancing: {
    term: 'Rebalancing',
    definition: 'Adjusting your portfolio allocation back to target weights. E.g., if stocks grew to 80% (target 60%), sell some and buy bonds to restore balance.',
    slug: 'diversification',
  },
  'fund manager': {
    term: 'Fund Manager',
    definition: 'The person who decides which stocks/bonds to buy and sell for the fund. Experienced managers with 5+ years tenure tend to deliver more consistent results.',
    slug: 'fund-manager-tenure',
  },
  'style drift': {
    term: 'Style Drift',
    definition: 'When a fund strays from its stated strategy — e.g., a large-cap fund buying lots of mid/small-cap stocks. Can increase risk unexpectedly.',
    slug: 'style-drift',
  },
  anomaly: {
    term: 'Anomaly',
    definition: 'An unusual pattern in fund behavior — like a sudden price spike or drop that stands out from normal. Detected using statistical analysis (Z-scores).',
    slug: 'standard-deviation-volatility',
  },
  'tax harvesting': {
    term: 'Tax Harvesting',
    definition: 'Selling investments at a loss to offset capital gains tax, then reinvesting. A legal way to reduce your tax bill.',
    slug: 'tax-harvesting',
  },
  'ml score': {
    term: 'ML Score',
    definition: 'Our Machine Learning algorithm rates each fund 0-10 using returns, risk, consistency, cost, and quality metrics. Based on statistical analysis of NAV history, not opinions.',
    slug: 'ml-score',
  },
  'consistency score': {
    term: 'Consistency Score',
    definition: 'Measures how reliably a fund delivers returns over time. High consistency = fewer bad surprises. Based on rolling returns stability and positive-day ratio.',
    slug: 'consistency',
  },
  'cosine similarity': {
    term: 'Cosine Similarity',
    definition: 'A mathematical way to measure how similarly two funds behave by comparing their daily return patterns. 100% = identical twins, 0% = completely different.',
    slug: 'correlation',
  },
  'efficient frontier': {
    term: 'Efficient Frontier',
    definition: 'The set of portfolios that give the maximum return for each level of risk. Our optimizer moves your portfolio toward this ideal line.',
    slug: 'efficient-frontier',
  },
  cvar: {
    term: 'CVaR (Conditional VaR)',
    definition: 'Average loss in the worst-case scenarios (beyond VaR). If 95% VaR is 2%, CVaR tells you what the average loss is in the worst 5% of days.',
    slug: 'standard-deviation-volatility',
  },
  'tracking error': {
    term: 'Tracking Error',
    definition: 'How much a fund\'s returns deviate from its benchmark index. Low tracking error = closely follows the index. Important for index funds.',
    slug: 'tracking-error',
  },
  'portfolio health': {
    term: 'Portfolio Health',
    definition: 'An overall score (0-10) combining diversification, risk balance, fund quality, and goal alignment. Above 7 = healthy, below 4 = needs attention.',
    slug: 'diversification',
  },
  'silhouette score': {
    term: 'Silhouette Score',
    definition: 'Measures how well funds fit into their assigned cluster (−1 to +1). Above 0.5 = strong grouping, 0.25–0.5 = reasonable, below 0.25 = overlapping clusters. Higher means your funds are more distinctly different from each other.',
    slug: 'silhouette-score',
  },
  'fund cluster': {
    term: 'Fund Cluster',
    definition: 'A group of funds that behave similarly based on risk and return patterns. If you hold multiple funds in the same cluster, they may be redundant — consider keeping only the best performer.',
    slug: 'fund-clusters',
  },
}

/**
 * JargonTip — inline hover tooltip for financial terms.
 *
 * Usage:
 *   <JargonTip term="NAV" />              // renders "NAV" with tooltip
 *   <JargonTip term="sharpe">SR</JargonTip>  // renders "SR" with Sharpe tooltip
 *   <JargonTip term="xirr" inline />      // no underline, just hover
 */
export default function JargonTip({ term, children, inline = false }) {
  const [show, setShow] = useState(false)
  const [pos, setPos] = useState('bottom')
  const tipRef = useRef(null)
  const navigate = useNavigate()

  const key = term?.toLowerCase().trim().replace(/_/g, ' ')
  const entry = JARGON[key]

  useEffect(() => {
    if (show && tipRef.current) {
      try {
        const rect = tipRef.current.getBoundingClientRect()
        if (rect.bottom > window.innerHeight - 20) setPos('top')
        else setPos('bottom')
      } catch { /* ref not ready */ }
    }
  }, [show])

  if (!entry) return <span>{children || term}</span>

  const displayText = children || entry.term

  return (
    <span
      className={`relative inline-flex items-center cursor-help group ${inline ? '' : 'border-b border-dashed border-gray-400'}`}
      onMouseEnter={() => setShow(true)}
      onMouseLeave={() => setShow(false)}
    >
      <span className={inline ? '' : 'text-inherit font-semibold'}>{displayText}</span>

      {show && (
        <span
          ref={tipRef}
          className={`absolute z-[60] w-72 rounded-xl bg-gray-900 px-4 py-3 text-left shadow-xl border border-gray-700
            ${pos === 'top' ? 'bottom-full mb-2' : 'top-full mt-2'} left-1/2 -translate-x-1/2`}
          onClick={(e) => e.stopPropagation()}
        >
          {/* Arrow */}
          <span className={`absolute left-1/2 -translate-x-1/2 w-3 h-3 bg-gray-900 rotate-45 border-gray-700
            ${pos === 'top' ? '-bottom-1.5 border-r border-b' : '-top-1.5 border-l border-t'}`} />

          {/* Term title */}
          <span className="block text-xs font-bold text-indigo-300 mb-1">{entry.term}</span>

          {/* Definition */}
          <span className="block text-xs leading-relaxed text-gray-200">{entry.definition}</span>

          {/* Glossary link */}
          <button
            className="mt-2 flex items-center gap-1 text-xs font-semibold text-indigo-400 hover:text-indigo-300 transition-colors"
            onMouseDown={(e) => {
              e.preventDefault()
              navigate(`/glossary#${entry.slug}`)
              setShow(false)
            }}
          >
            📖 Learn more →
          </button>
        </span>
      )}
    </span>
  )
}

export { JARGON }
