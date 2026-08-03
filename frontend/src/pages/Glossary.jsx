import { useState, useEffect, memo } from 'react'
import { FiSearch, FiChevronDown, FiChevronRight, FiTrendingUp, FiTrendingDown, FiAlertTriangle, FiCheckCircle } from 'react-icons/fi'
import { BarChart, Bar, XAxis, YAxis, ResponsiveContainer, Cell, LineChart, Line, CartesianGrid } from 'recharts'
import SEO from '../components/SEO'
import { trackGlossaryTerm, bumpSessionEngagement } from '../lib/analytics'

/* ── Mini visual components for glossary ── */

const MiniBar = memo(function MiniBar({ data, colors }) {
 return (
 <div className="mt-3 h-24 w-full">
 <ResponsiveContainer width="100%" height="100%">
 <BarChart data={data} margin={{ top: 5, right: 5, bottom: 0, left: -20 }}>
 <XAxis dataKey="label" tick={{ fontSize: 10 }} />
 <YAxis tick={{ fontSize: 10 }} />
 <Bar dataKey="value" radius={[3, 3, 0, 0]}>
 {data.map((_, i) => <Cell key={i} fill={colors?.[i] || '#6366f1'} />)}
 </Bar>
 </BarChart>
 </ResponsiveContainer>
 </div>
 )
})

const MiniLine = memo(function MiniLine({ data }) {
 return (
 <div className="mt-3 h-24 w-full">
 <ResponsiveContainer width="100%" height="100%">
 <LineChart data={data} margin={{ top: 5, right: 5, bottom: 0, left: -20 }}>
 <CartesianGrid strokeDasharray="3 3" stroke="var(--border-primary)" />
 <XAxis dataKey="label" tick={{ fontSize: 10 }} />
 <YAxis tick={{ fontSize: 10 }} />
 <Line type="monotone" dataKey="value" stroke="#6366f1" strokeWidth={2} dot={{ r: 2 }} />
 </LineChart>
 </ResponsiveContainer>
 </div>
 )
})

function ScaleBar({ value, min, max, label, goodEnd }) {
 const pct = Math.max(0, Math.min(100, ((value - min) / (max - min)) * 100))
 return (
 <div className="mt-3">
 <div className="flex justify-between text-xs" style={{ color: 'var(--text-tertiary)' }}>
 <span>{goodEnd === 'left' ? '✅ Better' : '⚠️ Worse'}</span>
 <span>{label}: {value}</span>
 <span>{goodEnd === 'right' ? '✅ Better' : '⚠️ Worse'}</span>
 </div>
 <div className="mt-1 h-2 w-full rounded-full" style={{ background: 'linear-gradient(to right, #86efac, #fde047, #fca5a5)' }}>
 <div className="relative h-full" style={{ width: `${pct}%` }}>
 <div className="absolute right-0 top-1/2 -translate-y-1/2 h-4 w-4 rounded-full border-2 border-white bg-indigo-600 shadow" />
 </div>
 </div>
 </div>
 )
}

function ExampleBox({ children }) {
 return (
 <div className="mt-2 rounded-lg border px-3 py-2 text-xs leading-relaxed" style={{ borderColor: 'rgba(99,102,241,0.25)', backgroundColor: 'rgba(99,102,241,0.08)', color: 'var(--text-primary)' }}>
 <span className="font-bold" style={{ color: 'var(--text-secondary)' }}>💡 Example: </span>{children}
 </div>
 )
}

function RatingGuide({ ratings }) {
 return (
 <div className="mt-2 flex flex-wrap gap-1.5">
 {ratings.map(([label, colorStyle]) => (
 <span key={label} className="rounded-full px-2 py-0.5 text-xs font-bold" style={colorStyle}>{label}</span>
 ))}
 </div>
 )
}

const glossaryData = [
 {
 category: 'What Are Mutual Funds?',
 icon: '🎓',
 terms: [
 {
 title: 'What is a Mutual Fund?',
 explanation: 'A mutual fund pools money from thousands of investors and invests it in stocks, bonds, or other assets. A professional fund manager makes the buy/sell decisions. You own "units" of the fund — as the investments grow, your units become more valuable. It\'s the easiest way to invest in the stock market without picking individual stocks.',
 example: 'You invest ₹10,000 in a flexi cap mutual fund. The fund manager uses your money (along with lakhs of other investors\') to buy shares of Reliance, TCS, Infosys, etc. If those stocks go up 15%, your ₹10,000 becomes ~₹11,500.',
 },
 {
 title: 'Direct vs Regular Plan',
 explanation: 'Every mutual fund has two versions: Regular (sold through distributors who earn commission from your returns) and Direct (bought directly from the AMC, no middleman). Direct plans have 0.5-1.5% lower expense ratio, which means significantly more money over 10-20 years. Always choose Direct plans.',
 example: 'HDFC Flexi Cap Regular: ER 1.41% → ₹10L grows to ₹38L in 20 years. HDFC Flexi Cap Direct: ER 0.68% → ₹10L grows to ₹45L in 20 years. That\'s ₹7 lakh MORE just from choosing Direct!',
 },
 {
 title: 'Growth vs IDCW (Dividend) Option',
 explanation: 'Growth option reinvests all profits back into the fund, compounding your wealth. IDCW (Income Distribution cum Capital Withdrawal) pays out profits periodically — but this is taxed AND reduces your NAV. For wealth building, always choose Growth. IDCW is only for retirees who need regular income.',
 example: 'If a fund earns 15% return: Growth option → your ₹1L becomes ₹1.15L (all reinvested). IDCW → you get ₹10K as "dividend" (taxed at your slab rate) + your investment drops to ₹1.05L. Growth wins long-term.',
 },
 ]
 },
 {
 category: 'Fund Categories Explained',
 icon: '🗂️',
 terms: [
 {
 title: 'Large Cap Funds',
 explanation: 'Invest in the top 100 companies by market value (Reliance, TCS, HDFC Bank, Infosys). These are the safest equity funds — big companies rarely go bankrupt. Returns are moderate (10-14% CAGR) but consistent. Best for: beginners, conservative investors, or as a stable core of your portfolio.',
 example: 'A typical large cap fund invests in blue-chip giants like Reliance, TCS, HDFC Bank. Even in the 2020 COVID crash, large caps fell only 25-30% and recovered within 6 months.',
 },
 {
 title: 'Mid Cap Funds',
 explanation: 'Invest in companies ranked 101-250 by market value. These are established but still growing companies — higher returns than large caps (15-20% CAGR) but more volatile. They can fall 30-40% in crashes but recover strongly. Best for: 5+ year horizon.',
 example: 'A good mid cap fund invests in growing companies like Persistent Systems, Coforge, Indian Hotels. Top mid caps have delivered 20-25% returns over 3 years.',
 },
 {
 title: 'Small Cap Funds',
 explanation: 'Invest in companies ranked 251+ by market value. These are the smallest listed companies with highest growth potential — some become the next mid/large caps. Returns can be 20-25% CAGR but drawdowns of 40-60% are common. Best for: aggressive investors with 7+ year horizon.',
 example: 'Top small cap funds have delivered 25-30% over 3 years, but can fall 25-40% in corrections. High reward comes with high risk.',
 },
 {
 title: 'Flexi Cap Funds',
 explanation: 'The fund manager can invest freely across large, mid, and small caps — no minimum allocation rules. This gives maximum flexibility to shift between segments based on market conditions. Best all-rounder category for most investors.',
 example: 'A good flexi cap fund might hold Reliance (large cap), international stocks (Google, Alphabet), and mid caps — all in one fund for full diversification.',
 },
 {
 title: 'ELSS (Tax Saver)',
 explanation: 'Equity Linked Savings Scheme — the only mutual fund that gives tax deduction under Section 80C (up to ₹1.5L/year = save ₹46,800 tax). Has a mandatory 3-year lock-in — shortest among all 80C investments (PPF is 15 years, FD is 5 years). Invests in stocks, so you get equity returns + tax savings.',
 example: 'Invest ₹1.5L/year in any ELSS fund → save ₹46,800 in tax (30% slab). After 3-year lock-in, your ₹1.5L might be ₹2.1L (if 12% returns). Effective return = 12% + tax saving = ~25% in year 1.',
 },
 {
 title: 'Index Funds',
 explanation: 'Passively track a market index (Nifty 50, Sensex) without any fund manager intervention. Ultra-low expense ratio (0.1-0.3%) because no active management. Returns mirror the index exactly. Warren Buffett recommends index funds for most people. Best for: "can\'t beat the market" believers.',
 example: 'A typical Nifty 50 index fund charges only 0.1-0.2% ER. If Nifty goes up 12%, your fund goes up ~11.8%. No fund manager risk, no style drift.',
 },
 {
 title: 'Sectoral / Thematic Funds',
 explanation: 'Bet on specific sectors (IT, pharma, banking, infra) or themes (PSU, manufacturing, ESG). Very high returns when the sector is hot, very poor when it\'s not. Requires timing — most investors get this wrong. Best for: experienced investors making tactical bets.',
 example: 'PSU sector funds returned 30%+ in recent years because government stocks rallied. But IT sector funds lost money in the same period. Sector rotation is real.',
 },
 {
 title: 'Debt / Bond Funds',
 explanation: 'Invest in government bonds, corporate bonds, and money market instruments. Returns are lower (6-8%) but much more stable than equity. Near-zero chance of losing money in liquid/overnight funds. Best for: emergency funds, short-term goals (1-3 years), or conservative investors.',
 example: 'Money market funds typically return 7-7.5% — better than most FDs (6-6.5%) and fully liquid (withdraw anytime). No lock-in, no penalty.',
 },
 {
 title: 'Hybrid / Balanced Funds',
 explanation: 'Mix of equity + debt in one fund. Aggressive Hybrid = 65-80% equity + 20-35% debt. Conservative Hybrid = 75-90% debt + 10-25% equity. Balanced Advantage Funds dynamically shift between equity and debt based on market valuation. Best for: investors who want both growth and stability.',
 example: 'A balanced advantage fund automatically increases equity when the market is cheap and moves to debt when expensive. Like an auto-pilot for your asset allocation.',
 },
 ]
 },
 {
 category: 'Basic Terms',
 icon: '📚',
 terms: [
 {
 title: 'NAV (Net Asset Value)',
 explanation: 'The price of one unit of a mutual fund. Think of it like the "share price" of a mutual fund. It\'s calculated daily by dividing the total value of all the fund\'s investments by the total number of units held by all investors.',
 example: 'If a fund holds stocks worth ₹100 crore and has 10 crore units, NAV = ₹100 crore ÷ 10 crore = ₹10 per unit. If you invest ₹5,000 at NAV ₹10, you get 500 units.',
 visual: 'line',
 visualData: [
 { label: 'Jan', value: 10 }, { label: 'Mar', value: 10.5 }, { label: 'May', value: 11.2 },
 { label: 'Jul', value: 10.8 }, { label: 'Sep', value: 11.5 }, { label: 'Nov', value: 12.1 },
 ],
 visualCaption: 'NAV grows over time as the fund\'s investments appreciate',
 },
 {
 title: 'AUM (Assets Under Management)',
 explanation: 'The total money managed by a fund, across all investors. Larger AUM (₹10,000+ crore) generally means more investor trust and better liquidity. Very small AUM (<₹500 crore) may mean higher risk of the fund being closed.',
 example: 'HDFC Mid-Cap Opportunities has AUM of ~₹45,000 crore — that\'s 45 lakh investors trusting ₹1 lakh each on average. A new small fund might have AUM of just ₹100 crore.',
 ratings: [['<₹500 Cr: Low', { backgroundColor: 'rgba(234,179,8,0.1)', color: '#a16207' }], ['₹500-5000 Cr: Average', { backgroundColor: 'rgba(59,130,246,0.1)', color: '#1d4ed8' }], ['₹5000+ Cr: Good', { backgroundColor: 'rgba(22,163,74,0.1)', color: '#15803d' }]],
 },
 {
 title: 'SIP (Systematic Investment Plan)',
 explanation: 'Instead of investing a big amount once, SIP lets you invest a fixed amount every month automatically (like ₹5,000/month). The biggest advantage: you buy more units when prices are low and fewer when prices are high. This "rupee cost averaging" removes the stress of timing the market.',
 example: 'Month 1: NAV ₹10 → ₹5,000 buys 500 units. Month 2: NAV drops to ₹8 → ₹5,000 buys 625 units. Month 3: NAV rises to ₹12 → ₹5,000 buys 417 units. Total: 1,542 units at avg cost ₹9.73 instead of ₹10.',
 visual: 'bar',
 visualData: [
 { label: 'M1: ₹10', value: 500 }, { label: 'M2: ₹8', value: 625 },
 { label: 'M3: ₹12', value: 417 }, { label: 'M4: ₹9', value: 556 },
 ],
 visualColors: ['#6366f1', '#10b981', '#f59e0b', '#6366f1'],
 visualCaption: 'Units bought per month — you get MORE units when NAV is LOW (green bar)',
 },
 {
 title: 'Lump Sum',
 explanation: 'A one-time investment of a larger amount, as opposed to regular SIP. Best when you have a windfall (bonus, inheritance) and the market is at a reasonable level. Riskier than SIP because your entire investment depends on one entry price.',
 example: 'You invest ₹1,00,000 at once at NAV ₹50 = 2,000 units. If NAV goes to ₹60, you gain ₹20,000 (20%). But if NAV drops to ₹40, you lose ₹20,000 (20%). With SIP, the damage would have been less.',
 },
 {
 title: 'ELSS (Tax-Saving Fund)',
 explanation: 'Equity Linked Savings Scheme — mutual funds that save you taxes under Section 80C. You can claim up to ₹1.5 lakh deduction per year. Comes with a mandatory 3-year lock-in period. The ONLY tax-saving instrument that also gives equity market returns.',
 example: 'You\'re in the 30% tax bracket. Investing ₹1.5L in ELSS saves ₹46,800 in taxes (30% + cess). Plus you earn ~12% returns on the investment. After 3 years, you can redeem.',
 },
 {
 title: 'AMC (Asset Management Company)',
 explanation: 'The company that manages the mutual fund — they pick stocks, rebalance, and handle operations. Popular AMCs in India: HDFC AMC, SBI MF, ICICI Prudential, Axis, Kotak, Nippon India, Mirae Asset.',
 example: '"NJ Flexi Cap Fund" is managed by NJ Mutual Fund (the AMC). The AMC employs fund managers who decide which stocks to buy and sell.',
 },
 {
 title: 'Direct vs Regular Plan',
 explanation: 'Every fund has two versions. Direct Plan: you invest directly with the AMC (lower expense ratio, higher returns). Regular Plan: you invest via a distributor/broker who takes a commission (higher expense ratio). The fund portfolio is identical — the only difference is cost.',
 example: 'Fund X Direct: Expense ratio 0.5%, returns 14.5%. Fund X Regular: Expense ratio 1.8%, returns 13.2%. Over 20 years on ₹10,000/month SIP, Direct gives ₹1.05 crore vs Regular ₹87 lakh — a ₹18 lakh difference!',
 visual: 'bar',
 visualData: [
 { label: 'Direct', value: 105 }, { label: 'Regular', value: 87 },
 ],
 visualColors: ['#10b981', '#ef4444'],
 visualCaption: 'Growth of ₹10K/month SIP over 20 years (₹ in lakhs)',
 },
 ],
 },
 {
 category: 'Returns — How to Measure Performance',
 icon: '📈',
 terms: [
 {
 title: 'CAGR (Compound Annual Growth Rate)',
 explanation: 'The average annual return if your investment had grown at a steady rate each year. Best for comparing lump-sum investments. Formula: (End Value / Start Value)^(1/years) - 1.',
 example: 'You invested ₹1,00,000. After 3 years it\'s worth ₹1,50,000. CAGR = (1.5)^(1/3) - 1 = 14.47% per year. This means your money grew as if it earned 14.47% every year consistently.',
 visual: 'line',
 visualData: [
 { label: 'Y0', value: 100 }, { label: 'Y1', value: 114 },
 { label: 'Y2', value: 131 }, { label: 'Y3', value: 150 },
 ],
 visualCaption: 'CAGR smooths the bumpy ride into a steady 14.47%/year line',
 },
 {
 title: 'XIRR (Extended Internal Rate of Return)',
 explanation: 'Your TRUE annualized return when you\'ve invested at different times (like SIPs). CAGR only works for one lump sum; XIRR handles "₹5K in Jan, ₹5K in Feb, ₹10K in June" and tells you your real yearly return. This is THE number you should use for SIP investments.',
 example: 'You do SIP of ₹5,000/month for 12 months (total ₹60,000). Current value: ₹66,000. Absolute return = 10%, but XIRR = 18.5% because your earlier installments grew more (invested longer) while later ones grew less. XIRR captures this correctly.',
 visual: 'bar',
 visualData: [
 { label: 'Abs. Return', value: 10 }, { label: 'CAGR', value: 10 }, { label: 'XIRR', value: 18.5 },
 ],
 visualColors: ['#94a3b8', '#f59e0b', '#10b981'],
 visualCaption: 'Same investment, 3 ways to measure — XIRR (green) is the most accurate for SIPs',
 },
 {
 title: 'Absolute Return',
 explanation: 'The simplest return calculation: how much did your money grow in total? Formula: (Current Value - Invested) / Invested × 100. Problem: it ignores TIME. 50% return in 1 year is great, but 50% in 10 years is poor.',
 example: 'Invested ₹1,00,000, now worth ₹1,50,000. Absolute return = 50%. But was this over 1 year (amazing!) or 10 years (meh — only ~4% per year)? That\'s why CAGR/XIRR are better.',
 },
 {
 title: 'Rolling Returns',
 explanation: 'Instead of just looking at one time period, rolling returns show you EVERY possible return period. It answers: "If I had invested on ANY random day and held for 3 years, what would my return have been?" This shows consistency — a fund with steady rolling returns is more reliable than one with a few great years.',
 example: 'Fund A: 3-year rolling returns range from 8-15% (consistent ✅). Fund B: 3-year rolling returns range from -5% to +40% (volatile ⚠️). Fund A is more predictable even though Fund B\'s best case is higher.',
 },
 ],
 },
 {
 category: 'Risk Metrics — Is This Fund Safe?',
 icon: '⚖️',
 terms: [
 {
 title: 'Standard Deviation (Volatility)',
 explanation: 'Measures how wildly a fund\'s returns jump around. If average return is 12% and std dev is 5%, returns typically range from 7% to 17%. Higher std dev = more unpredictable. Think of it as the "bumpiness" of the ride.',
 example: 'Fund A: 12% avg return, 5% std dev → returns usually 7-17% (smooth ride 🚗). Fund B: 12% avg return, 20% std dev → returns usually -8% to +32% (rollercoaster 🎢). Same average return but very different experiences!',
 ratings: [['<10%: Low Risk', { backgroundColor: 'rgba(22,163,74,0.1)', color: '#15803d' }], ['10-20%: Moderate', { backgroundColor: 'rgba(234,179,8,0.1)', color: '#a16207' }], ['20%+: High Risk', { backgroundColor: 'rgba(220,38,38,0.1)', color: '#b91c1c' }]],
 },
 {
 title: 'Sharpe Ratio',
 explanation: 'The most important risk metric. It asks: "For every unit of risk I took, how much extra return did I earn?" Formula: (Fund Return - FD Return) / Std Deviation. Higher = better risk-reward. It\'s like asking "is this rollercoaster worth the scary ride?"',
 example: 'Fund A: 15% return, 10% std dev, FD rate 6%. Sharpe = (15-6)/10 = 0.9. Fund B: 18% return, 20% std dev. Sharpe = (18-6)/20 = 0.6. Fund A gives better "bang for the risk" even though Fund B has higher raw returns.',
 ratings: [['<0.5: Poor', { backgroundColor: 'rgba(220,38,38,0.1)', color: '#b91c1c' }], ['0.5-1: Average', { backgroundColor: 'rgba(234,179,8,0.1)', color: '#a16207' }], ['1-2: Good', { backgroundColor: 'rgba(22,163,74,0.1)', color: '#15803d' }], ['>2: Excellent', { backgroundColor: 'rgba(16,185,129,0.1)', color: '#047857' }]],
 visual: 'bar',
 visualData: [
 { label: 'Fund A\nSharpe 0.9', value: 0.9 }, { label: 'Fund B\nSharpe 0.6', value: 0.6 },
 ],
 visualColors: ['#10b981', '#f59e0b'],
 visualCaption: 'Fund A is the better choice despite lower raw returns',
 },
 {
 title: 'Sortino Ratio',
 explanation: 'Like Sharpe, but smarter — it only counts DOWNSIDE volatility as risk. After all, if a fund shoots up 30% one month, that\'s "volatile" but you\'re not complaining! Sortino ignores good surprises and only penalizes bad ones.',
 example: 'Fund A gains +20%, +15%, -5%, +18%. Sharpe sees the big +20% as "volatile". Sortino ignores it and only counts the -5% drop. More useful for funds that occasionally spike upward.',
 ratings: [['<0.5: Poor', { backgroundColor: 'rgba(220,38,38,0.1)', color: '#b91c1c' }], ['0.5-1: Average', { backgroundColor: 'rgba(234,179,8,0.1)', color: '#a16207' }], ['1-1.5: Good', { backgroundColor: 'rgba(22,163,74,0.1)', color: '#15803d' }], ['>1.5: Excellent', { backgroundColor: 'rgba(16,185,129,0.1)', color: '#047857' }]],
 },
 {
 title: 'Beta',
 explanation: 'How much your fund moves when the market moves. Beta = 1 means it moves exactly with the market. Beta = 1.5 means if Nifty goes up 10%, your fund goes up 15% (but also falls 15% when Nifty drops 10%). Beta = 0.7 means your fund is calmer than the market.',
 example: 'Aggressive growth fund: Beta 1.3 — amplifies market moves. Balanced fund: Beta 0.6 — dampens market swings. If you expect markets to go up, high beta is good. If you\'re nervous, choose low beta.',
 scale: { value: 1.0, min: 0, max: 2, label: 'Beta', goodEnd: 'left' },
 },
 {
 title: 'Alpha',
 explanation: 'The fund manager\'s "skill score". It measures extra return the manager generated ABOVE what the market gave. Positive alpha = skilled manager who earns their fees. Negative alpha = the manager is doing worse than a simple index fund. This is why you pay for active management.',
 example: 'Market returned 12%. Fund returned 15%. If the fund took the same risk as the market, Alpha = +3%. This manager earned 3% extra through stock-picking skill. If alpha is -2%, just buy a Nifty index fund instead!',
 ratings: [['>5: Excellent', { backgroundColor: 'rgba(22,163,74,0.1)', color: '#15803d' }], ['2-5: Good', { backgroundColor: 'rgba(16,185,129,0.1)', color: '#047857' }], ['0-2: Average', { backgroundColor: 'rgba(234,179,8,0.1)', color: '#a16207' }], ['<0: Poor (buy index fund)', { backgroundColor: 'rgba(220,38,38,0.1)', color: '#b91c1c' }]],
 },
 {
 title: 'Max Drawdown',
 explanation: 'The WORST loss you would have experienced from peak to bottom. If you had the worst possible timing (invested at the highest point), this is how much you\'d lose before recovery. Smaller drawdown = more peace of mind.',
 example: 'Fund peaked at ₹1,00,000 and fell to ₹70,000 during COVID crash. Max drawdown = -30%. This means at the worst moment, you were staring at a ₹30,000 loss. The fund later recovered to ₹1,20,000, but that -30% period tests your patience.',
 visual: 'line',
 visualData: [
 { label: 'Jan', value: 100 }, { label: 'Mar', value: 95 }, { label: 'May', value: 70 },
 { label: 'Jul', value: 80 }, { label: 'Sep', value: 95 }, { label: 'Nov', value: 110 },
 ],
 visualCaption: '📉 Max drawdown = the drop from 100 to 70 (-30%)',
 },
 {
 title: 'Treynor Ratio',
 explanation: 'Like Sharpe ratio, but instead of total risk, it only considers MARKET risk (beta). Useful when your portfolio is well-diversified. Higher is better.',
 example: 'Two funds both return 15%. Fund A has beta 1.0, Fund B has beta 1.5. Treynor A = (15-6)/1.0 = 9.0. Treynor B = (15-6)/1.5 = 6.0. Fund A delivered the same return with less market risk exposure.',
 },
 {
 title: 'Information Ratio',
 explanation: 'Measures how CONSISTENTLY a fund beats its benchmark — not just by how much, but how reliably. A high Information Ratio means the manager consistently adds value, not just getting lucky once.',
 example: 'Fund beats Nifty by 1-2% almost every year → high IR (consistent outperformance ✅). Another fund beats Nifty by 20% one year but loses by 15% the next → low IR (inconsistent ⚠️).',
 ratings: [['>1.0: Excellent', { backgroundColor: 'rgba(22,163,74,0.1)', color: '#15803d' }], ['0.5-1.0: Good', { backgroundColor: 'rgba(16,185,129,0.1)', color: '#047857' }], ['0-0.5: Average', { backgroundColor: 'rgba(234,179,8,0.1)', color: '#a16207' }], ['<0: Underperforming', { backgroundColor: 'rgba(220,38,38,0.1)', color: '#b91c1c' }]],
 },
 {
 title: 'R-Squared',
 explanation: 'Shows what % of a fund\'s movement is explained by the market index (0-100%). High R² (>85%) means the fund basically moves with the index — so why pay active management fees? Low R² (<70%) means the manager is making genuinely different bets.',
 example: 'Nifty Index Fund: R² = 99% (moves exactly like Nifty, as expected). Active Mid-Cap Fund: R² = 65% (manager picks very different stocks). If an "active" fund has R² = 95%, it\'s a closet index fund charging 1.5% for what a 0.1% index fund does.',
 },
 {
 title: 'Upside & Downside Capture',
 explanation: 'The dream combination: Upside Capture >100% (earns MORE than the market in good months) + Downside Capture <100% (loses LESS than the market in bad months). Together, they show whether the fund gives you the best of both worlds.',
 example: 'Market goes up 10% → Fund goes up 12% (Upside Capture = 120%). Market drops 10% → Fund drops only 7% (Downside Capture = 70%). This fund amplifies gains and cushions losses — the ideal actively managed fund.',
 visual: 'bar',
 visualData: [
 { label: 'Market Up\n+10%', value: 12 }, { label: 'Market Down\n-10%', value: -7 },
 ],
 visualColors: ['#10b981', '#ef4444'],
 visualCaption: 'Upside capture 120% (earns more) + Downside capture 70% (loses less)',
 },
 ],
 },
 {
 category: 'Fund Manager — Who\'s Driving?',
 icon: '👤',
 terms: [
 {
 title: 'Fund Manager Tenure',
 explanation: 'How long the current manager has been running the fund. If a fund shows "10Y return: 18%" but the current manager joined 2 years ago, that 10Y track record belongs to someone else! Always check if the manager who built the track record is still there.',
 example: 'Fund shows 15% 5Y return, but manager changed 6 months ago → those returns reflect the OLD manager\'s skill. The new manager might do better or worse. Tenure >5 years on the same fund = the track record is trustworthy.',
 ratings: [['>10y: Expert', { backgroundColor: 'rgba(22,163,74,0.1)', color: '#15803d' }], ['5-10y: Experienced', { backgroundColor: 'rgba(16,185,129,0.1)', color: '#047857' }], ['3-5y: Developing', { backgroundColor: 'rgba(234,179,8,0.1)', color: '#a16207' }], ['<3y: New', { backgroundColor: 'rgba(249,115,22,0.1)', color: '#c2410c' }]],
 },
 {
 title: 'Manager Focus (Funds Managed)',
 explanation: 'A fund manager running 2-3 funds can deeply research each stock. A manager running 8+ funds is likely copy-pasting the same strategy across all of them — less conviction, more index-hugging.',
 example: 'Manager A: Manages 2 funds, top 10 holdings are very different between them (focused, high conviction ✅). Manager B: Manages 9 funds, most have 70% overlap in holdings (spread too thin ⚠️).',
 },
 {
 title: 'Style Drift',
 explanation: 'When a fund changes what it does without telling you. You bought a "Large Cap" fund, but the manager starts buying small-cap stocks to chase returns. Your carefully planned asset allocation gets silently distorted. Score: 0 = no drift, 1 = extreme drift.',
 example: 'You chose a large-cap fund for stability. Over 2 years, the fund shifts to 40% mid-caps. Now your "safe" investment is actually quite aggressive. Check if the fund\'s market cap allocation matches its stated mandate.',
 },
 {
 title: 'Portfolio Turnover',
 explanation: 'How much the manager trades in a year. 100% turnover means the manager replaced the entire portfolio in one year. High turnover = higher costs (brokerage, impact cost) + higher tax drag. Low turnover suggests patience and conviction.',
 example: 'Fund A turnover: 25% (buys and holds, patient). Fund B turnover: 150% (trades aggressively). At 0.5% trading cost per transaction, Fund B loses ~0.75% extra to trading costs. Over 20 years, that compounds to a lot of money you never see.',
 ratings: [['<30%: Patient ✅', { backgroundColor: 'rgba(22,163,74,0.1)', color: '#15803d' }], ['30-60%: Moderate', { backgroundColor: 'rgba(234,179,8,0.1)', color: '#a16207' }], ['60-100%: Active', { backgroundColor: 'rgba(249,115,22,0.1)', color: '#c2410c' }], ['>100%: Churning ⚠️', { backgroundColor: 'rgba(220,38,38,0.1)', color: '#b91c1c' }]],
 },
 ],
 },
 {
 category: 'Costs — The Silent Killer',
 icon: '💸',
 terms: [
 {
 title: 'Expense Ratio (BER)',
 explanation: 'The annual fee the fund charges you, deducted from the fund\'s NAV daily. From April 2026, SEBI replaced TER with BER (Base Expense Ratio) — brokerage, STT, GST, and stamp duty are now shown separately instead of being bundled in. You never "see" it leaving your account — it silently reduces your returns. A 0.5% vs 2% BER might seem small, but over 20-30 years, the compounding effect is devastating.',
 example: '₹10,000/month SIP for 20 years at 12% gross return:\n• 0.5% BER → ₹98.9 lakh\n• 1.5% BER → ₹85.3 lakh\n• 2.5% BER → ₹73.4 lakh\nThe 2% higher BER silently ate ₹25.5 LAKH of your money!',
 visual: 'bar',
 visualData: [
 { label: '0.5% BER', value: 99 }, { label: '1.5% BER', value: 85 }, { label: '2.5% BER', value: 73 },
 ],
 visualColors: ['#10b981', '#f59e0b', '#ef4444'],
 visualCaption: 'Same ₹10K/month SIP, 20 years — BER silently eats ₹25L+ (₹ in lakhs)',
 ratings: [['<0.5%: Excellent', { backgroundColor: 'rgba(22,163,74,0.1)', color: '#15803d' }], ['0.5-1%: Good', { backgroundColor: 'rgba(16,185,129,0.1)', color: '#047857' }], ['1-1.5%: Average', { backgroundColor: 'rgba(234,179,8,0.1)', color: '#a16207' }], ['1.5-2%: High', { backgroundColor: 'rgba(249,115,22,0.1)', color: '#c2410c' }], ['>2%: Very High', { backgroundColor: 'rgba(220,38,38,0.1)', color: '#b91c1c' }]],
 },
 {
 title: 'Exit Load',
 explanation: 'A penalty fee for selling (redeeming) your investment "too early". Most equity funds charge 1% if redeemed within 1 year. After 1 year, exit load is usually zero. Liquid funds and some debt funds have shorter exit load windows (7-30 days).',
 example: 'You invested ₹1,00,000 in a fund with "1% exit load if redeemed within 1 year". If you sell after 6 months when value is ₹1,10,000, you pay 1% × ₹1,10,000 = ₹1,100 as penalty. After 1 year → no penalty.',
 },
 {
 title: 'Tax Drag',
 explanation: 'The portion of returns you lose to taxes. In India, equity mutual fund taxation is straightforward but important to understand. Holding longer = paying less tax. This is why SIPs older than 1 year are more tax-efficient.',
 example: 'You earned ₹2,00,000 profit on equity funds.\n• Sold before 1 year (STCG): Pay 15% = ₹30,000 tax.\n• Sold after 1 year (LTCG): First ₹1L is tax-free, pay 10% on remaining ₹1L = ₹10,000 tax.\nHolding 1 extra year saved ₹20,000 in taxes!',
 },
 ],
 },
 {
 category: 'Portfolio — The Big Picture',
 icon: '🎯',
 terms: [
 {
 title: 'Diversification',
 explanation: 'Don\'t put all your eggs in one basket. Spread investments across different fund types (large cap, mid cap, debt), sectors (IT, banking, pharma), and styles so that when one falls, others may hold up or rise. True diversification means your funds don\'t all move in the same direction.',
 example: 'Bad diversification: 5 large-cap funds that all hold Reliance, TCS, HDFC Bank → they all fall together. Good diversification: 1 large-cap + 1 mid-cap + 1 international + 1 debt fund → different risk/return profiles protect you.',
 },
 {
 title: 'Correlation',
 explanation: 'Measures how similarly two funds move, from -1 to +1. If two funds have correlation 0.95, they basically move together — holding both adds no diversification. For true diversification, pair funds with low correlation (<0.3).',
 example: 'Fund A (Nifty 50 Index) and Fund B (another large-cap fund): Correlation 0.92 → almost identical movements, redundant. Fund A and Fund C (Gold fund): Correlation 0.1 → they move independently, great diversification.',
 visual: 'bar',
 visualData: [
 { label: 'Similar\nFunds', value: 0.92 }, { label: 'Diff\nCategory', value: 0.45 }, { label: 'Gold vs\nEquity', value: 0.1 },
 ],
 visualColors: ['#ef4444', '#f59e0b', '#10b981'],
 visualCaption: 'Lower correlation (green) = better diversification benefit',
 },
 {
 title: 'Redundant Funds',
 explanation: 'Funds that are so similar (>90% correlation) that holding both is wasteful. You\'re paying TWO expense ratios for essentially ONE exposure. Common mistake: holding 3-4 large-cap funds that all own the same top stocks.',
 example: 'You hold HDFC Top 100 and ICICI Bluechip. Both have Reliance, HDFC Bank, Infosys, TCS as top holdings with 80%+ overlap. You\'re paying 2× expense ratios for the same stocks. Keep the better performer, switch the other to a different category.',
 },
 {
 title: 'Effective Number of Funds',
 explanation: 'You may hold 10 funds, but if 7 of them are highly correlated, your EFFECTIVE diversification is only 3-4 funds. This metric reveals your true diversification level.',
 example: 'Portfolio: 8 funds. But 5 are large-cap with 85%+ correlation. Effective number = ~4. You have the complexity of managing 8 funds but only the diversification of 4.',
 },
 ],
 },
 {
 category: 'Tax — Keep More of Your Returns',
 icon: '🏛️',
 terms: [
 {
 title: 'LTCG (Long Term Capital Gains)',
 explanation: 'Tax on equity fund profits when you hold for MORE than 1 year. Rate: 10% on gains ABOVE ₹1 lakh per year. The first ₹1 lakh of LTCG is completely tax-free every year. Strategy: redeem just enough each year to stay under the ₹1L threshold.',
 example: 'You sell equity funds after 2 years with ₹2,50,000 profit. First ₹1,00,000 → tax free. Remaining ₹1,50,000 → taxed at 10% = ₹15,000. Total tax = ₹15,000 on ₹2.5L profit (effective rate: just 6%).',
 },
 {
 title: 'STCG (Short Term Capital Gains)',
 explanation: 'Tax on equity fund profits when you sell WITHIN 1 year. Rate: flat 15%. No ₹1 lakh exemption. This is why panicking and selling during a crash (within 1 year) is doubly expensive — you lock in losses AND pay higher tax if any gains exist.',
 example: 'You sell after 8 months with ₹50,000 profit. STCG tax = 15% × ₹50,000 = ₹7,500. If you had waited 4 more months (total 1 year), it would qualify for LTCG with ₹1L exemption → tax = ₹0.',
 },
 {
 title: 'Tax Harvesting',
 explanation: 'A smart strategy: sell your equity funds and immediately rebuy them every year to "book" up to ₹1 lakh LTCG tax-free. This resets your purchase price higher, so future gains are smaller and less taxable.',
 example: 'Your fund has ₹1L unrealized gain after 1+ year. Sell → ₹0 tax (within ₹1L exemption). Immediately rebuy. Your new purchase price is now higher. When you sell again later, the taxable gain is smaller.',
 },
 ],
 },
 {
 category: 'ML & Portfolio Analytics',
 icon: '🤖',
 terms: [
 {
 title: 'ML Score',
 explanation: 'Our Machine Learning algorithm rates each fund from 0 to 10 using five pillars: Returns (how well it grew), Risk (how bumpy the ride was), Consistency (how reliable the returns are), Cost (expense ratio), and Quality (AUM size & fund manager experience). It uses statistical analysis of NAV history — no opinions or guesswork.',
 example: 'A fund with ML Score 8.5/10 might have: Returns 9.0 (top 10% of peers), Risk 7.5 (low volatility), Consistency 8.8 (steady gains), Cost 9.0 (0.3% expense), Quality 8.2 (large AUM, experienced manager). Score below 4? Red flag — consider switching.',
 visual: 'bar',
 visualData: [
 { label: 'Returns', value: 9.0 }, { label: 'Risk', value: 7.5 },
 { label: 'Consistency', value: 8.8 }, { label: 'Cost', value: 9.0 }, { label: 'Quality', value: 8.2 },
 ],
 visualColors: ['#10b981', '#f59e0b', '#10b981', '#10b981', '#10b981'],
 visualCaption: 'Example ML Score breakdown — all scores on 0-10 scale',
 },
 {
 title: 'Consistency',
 explanation: 'Consistency measures how reliably a fund delivers positive returns over time. A fund might have great average returns but wild swings (inconsistent) or moderate returns that are steady month after month (consistent). We measure this using rolling return stability and the ratio of positive-return days to total trading days.',
 example: 'Fund A: 15% CAGR but returns range from -20% to +50% in different years (inconsistent). Fund B: 12% CAGR but returns range from +8% to +16% every year (highly consistent). For SIP investors, Fund B may actually build more wealth because you avoid panic-selling during bad years.',
 },
 {
 title: 'Efficient Frontier',
 explanation: 'Imagine plotting every possible portfolio combination as a dot on a graph (X = risk, Y = return). The "efficient frontier" is the upper-left edge of this cloud — portfolios that give the maximum return for each level of risk. Our optimizer tries to move your portfolio toward this line.',
 example: 'Your portfolio: 10% return at 15% risk. Efficient frontier shows you COULD get 14% return at the SAME 15% risk, just by rebalancing. That\'s the gap we\'re trying to close.',
 },
 {
 title: 'Tracking Error',
 explanation: 'How closely a fund follows its benchmark index. An index fund with 0% tracking error perfectly mirrors the index. Higher tracking error means the fund deviates more — which is fine for active funds (that\'s the point!) but a problem for index funds.',
 example: 'Nifty 50 Index Fund with 0.2% tracking error: Very close to Nifty. An active Large Cap fund with 5% tracking error: Manager is taking big bets away from the benchmark. For index funds, look for tracking error below 0.5%.',
 },
 {
 title: 'Cosine Similarity',
 explanation: 'A mathematical measure of how similarly two funds behave. We compare their daily return patterns as vectors and calculate the angle between them. 100% = identical twins (they go up and down together), 0% = completely different behavior. If two of your funds have >85% cosine similarity, you\'re essentially paying fees on duplicate exposure.',
 example: 'HDFC Large Cap and ICICI Bluechip might have 92% cosine similarity — they hold similar stocks and move together. Having both doesn\'t add diversification. Consider keeping the one with better score and lower expense ratio.',
 },
 ],
 },
 {
 category: 'Goal-Based Investing',
 icon: '🎯',
 terms: [
 {
 title: 'Goal Mapping',
 explanation: 'Match each financial goal with the right type of fund based on your timeline. Short-term goals (1-3 years): debt/liquid funds. Medium-term (3-7 years): hybrid/balanced funds. Long-term (7+ years): equity funds. Never use equity for short-term goals — a crash at the wrong time can destroy your plan.',
 example: 'Emergency fund (1 year): Liquid fund. Vacation (2 years): Short-term debt fund. Car (5 years): Balanced advantage fund. Retirement (25 years): Flexi-cap equity fund + mid-cap fund.',
 },
 {
 title: 'Required SIP',
 explanation: 'The monthly SIP amount needed to reach your financial goal, given your timeline and expected returns. This app calculates this for you based on your goals.',
 example: 'Goal: ₹1 crore for retirement in 25 years. At 12% expected return, required SIP = ~₹5,300/month. If you start 5 years late (20 year horizon), required SIP jumps to ~₹10,100/month. Starting early is the biggest advantage.',
 visual: 'bar',
 visualData: [
 { label: '25 years\n₹5,300', value: 5300 }, { label: '20 years\n₹10,100', value: 10100 },
 { label: '15 years\n₹20,200', value: 20200 }, { label: '10 years\n₹43,500', value: 43500 },
 ],
 visualColors: ['#10b981', '#f59e0b', '#f97316', '#ef4444'],
 visualCaption: 'Monthly SIP needed for ₹1 crore — starting early saves a LOT',
 },
  {
  title: 'Retirement Corpus — The 4% Rule',
  explanation: 'How much do you need to retire? The 4% Rule says: your corpus should be 25× your annual expenses. Withdraw 4% per year (adjusted for inflation) and your money lasts 30+ years. In India, with higher inflation (6%), some advisers recommend the 3% Rule (33× annual expenses) for safety.',
  example: 'Monthly expenses ₹50,000 → Annual ₹6L → Need ₹1.5 Cr (25×). Monthly expenses ₹1L → Annual ₹12L → Need ₹3 Cr (25×) or ₹4 Cr (33× for safety). Adjust for inflation: ₹50K/month today at 6% inflation = ₹1.6L/month in 20 years.',
  visual: 'bar',
  visualData: [
  { label: '₹30K/mo\n₹90L', value: 90 }, { label: '₹50K/mo\n₹1.5Cr', value: 150 },
  { label: '₹1L/mo\n₹3Cr', value: 300 }, { label: '₹2L/mo\n₹6Cr', value: 600 },
  ],
  visualColors: ['#10b981', '#3b82f6', '#f59e0b', '#ef4444'],
  visualCaption: 'Retirement corpus needed (25× annual expenses, no inflation adjustment)',
  },
  {
  title: 'Inflation — The Silent Killer',
  explanation: 'At 6% inflation, prices double every 12 years. ₹50,000/month today will buy the same as ₹1L/month in 12 years, ₹2L/month in 24 years. Your investments MUST beat inflation — a fixed deposit at 6% with 6% inflation gives you 0% real return. Equity mutual funds (12-15% long-term) are the only asset class that consistently beats inflation.',
  example: '₹50,000/month today: In 10 years (6% inflation) = ₹89,542/month needed. In 20 years = ₹1,60,357/month needed. In 30 years = ₹2,87,175/month needed. This is why starting early with equity SIPs matters.',
  },
 ],
 },
{
  category: 'Fund Types — Know What You\'re Buying',
 icon: '🏷️',
 terms: [
 {
 title: 'Gold Fund / Gold ETF',
 explanation: 'Mutual funds that invest in physical gold or gold ETFs, tracking gold prices. No making charges, no storage hassle. Returns mirror gold prices minus a small expense ratio (0.1-0.5%). Available as ETFs (need demat) or Fund-of-Funds (no demat needed, SIP possible).',
 example: 'You invest ₹10,000/month SIP in a gold fund. Over 5 years, if gold appreciates 12% CAGR, your ₹6L investment becomes ~₹8.2L. Unlike physical gold, you pay zero making charges (saving 8-25%) and zero locker fees.',
 visual: 'bar',
 visualData: [
 { label: 'Gold Jewellery', value: 25 }, { label: 'Gold Coin', value: 3 },
 { label: 'Gold ETF (0.2%)', value: 1 }, { label: 'Gold Fund (0.5%)', value: 1.5 },
 ],
 visualColors: ['#ef4444', '#f59e0b', '#10b981', '#6366f1'],
 visualCaption: 'Buying cost — Gold Fund saves you 25% vs jewellery (actual % shown in labels)',
 },
 {
 title: 'Silver Fund / Silver ETF',
 explanation: 'Newer category of funds tracking silver prices. Silver has dual demand — precious metal (like gold) + industrial metal (electronics, solar panels, EVs). This makes silver more volatile but potentially higher-returning than gold. 5Y returns have beaten gold in recent years due to industrial demand surge.',
 example: 'Silver surged 33% CAGR over 2020-2025 vs gold\'s 28%. But in 2022, silver fell 15% while gold was flat. Higher reward comes with higher risk. Best as 5-10% of portfolio alongside gold.',
 },
 {
 title: 'Balanced Advantage Fund (BAF)',
 explanation: 'A "set it and forget it" fund that automatically shifts between equity (30-80%) and debt based on market valuation. When markets are expensive (high PE), it reduces equity. When cheap, it increases equity. The fund manager handles timing so you don\'t have to.',
 example: 'In March 2020 crash, BAFs automatically increased equity from 40% to 70%, buying cheap. When Nifty hit all-time highs in late 2024, they reduced to 35% equity. You got downside protection + upside participation without doing anything.',
 visual: 'bar',
 visualData: [
 { label: 'Crash (PE<15)', value: 75 }, { label: 'Fair (PE 18-22)', value: 55 },
 { label: 'Expensive (PE>25)', value: 35 },
 ],
 visualColors: ['#10b981', '#f59e0b', '#ef4444'],
 visualCaption: 'Auto equity allocation — buys more when market is cheap',
 },
 {
 title: 'Sectoral / Thematic Fund',
 explanation: 'Funds concentrated in one sector (Banking, IT, Pharma) or theme (Infrastructure, ESG, Manufacturing). Very high risk — if the sector booms, returns are 30-50%+. If it busts, losses can be 30-50%. Only for investors with strong conviction about a specific sector\'s future.',
 example: 'IT sector funds returned 65% in 2020-21 (work-from-home boom) but fell 25% in 2022 (rate hikes). Infrastructure funds surged 45% in 2023-24 on government capex. Timing matters — these are NOT core holdings.',
 },
 {
 title: 'Gilt Fund (Government Bond)',
 explanation: 'Funds investing only in government securities — zero credit risk since the government can\'t default. But high interest rate sensitivity — when RBI cuts rates, gilt funds surge (15-20%); when rates rise, they can lose 5-10%. Best during rate-cut cycles.',
 example: 'When RBI cut rates from 6.5% to 5% in 2020, gilt funds returned 12-15%. But when rates rose from 4% to 6.5% in 2022-23, some gilt funds lost 3-5%. Use when you believe rates will fall.',
 },
 {
 title: 'International / Global Fund',
 explanation: 'Funds investing in foreign markets — US (S&P 500, Nasdaq 100), China, Europe, Emerging Markets. Provides geographic diversification — when Indian markets fall, US markets may not. Returns include currency benefit (rupee depreciation vs dollar adds 3-4% annually).',
 example: 'Motilal Oswal Nasdaq 100 FoF returned 22% CAGR over 5 years (in INR terms). Even if Nasdaq returned 15% in USD, the rupee falling from ₹75 to ₹84 added ~3% extra. But SEBI has capped inflows into international funds, so check availability.',
 },
 {
 title: 'Multi Asset Allocation Fund',
 explanation: 'Must invest minimum 10% each in equity, debt, AND a third asset class (usually gold). Provides built-in diversification across 3+ asset classes in a single fund. Lower than pure equity returns but smoother ride with less drawdown.',
 example: 'A multi-asset fund with 55% equity + 25% debt + 20% gold might return 11% CAGR vs 14% for pure equity — but during the 2020 crash, it fell only 15% vs 35% for equity. The gold component acts as a shock absorber.',
 },
 ],
 },
]

export default function Glossary() {
 const [search, setSearch] = useState('')
 const [expanded, setExpanded] = useState(() => glossaryData.map(() => true))

 const toggle = (idx) => {
 setExpanded((prev) => prev.map((v, i) => (i === idx ? !v : v)))
 const term = glossaryData[idx]
 if (term && !expanded[idx]) { trackGlossaryTerm(term.term || term.title || `term-${idx}`); bumpSessionEngagement() }
 }

 // Scroll to hash term on mount or hash change
 useEffect(() => {
 const scrollToHash = () => {
 const hash = window.location.hash?.slice(1)
 if (hash) {
 setTimeout(() => {
 const el = document.getElementById(hash)
 if (el) {
 const categoryIdx = glossaryData.findIndex((g) =>
 g.terms.some((t) => t.title.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/(^-|-$)/g, '') === hash)
 )
 if (categoryIdx !== -1) {
 setExpanded((prev) => { const next = [...prev]; next[categoryIdx] = true; return next })
 }
 el.scrollIntoView({ behavior: 'smooth', block: 'center' })
 el.classList.add('ring-2', 'ring-indigo-400', 'ring-offset-2')
 setTimeout(() => el.classList.remove('ring-2', 'ring-indigo-400', 'ring-offset-2'), 3000)
 }
 }, 200)
 }
 }
 scrollToHash()
 window.addEventListener('hashchange', scrollToHash)
 return () => window.removeEventListener('hashchange', scrollToHash)
 }, [])

 const query = search.toLowerCase().trim()

 const filtered = glossaryData
 .map((group) => ({
 ...group,
 terms: group.terms.filter(
 (t) =>
 t.title.toLowerCase().includes(query) ||
 t.explanation.toLowerCase().includes(query)
 ),
 }))
 .filter((group) => group.terms.length > 0)

 return (
 <div className="mx-auto max-w-3xl">
 <SEO path="/glossary" />
 <h1 className="text-3xl font-bold" style={{ color: 'var(--text-primary)' }}>Learn</h1>
 <p className="mt-1" style={{ color: 'var(--text-tertiary)' }}>
 Financial terms and concepts explained in simple language.
 </p>

 {/* Search */}
 <div className="relative mt-5">
 <FiSearch className="absolute left-3 top-1/2 -translate-y-1/2" size={18} style={{ color: 'var(--text-tertiary)' }} />
 <input
 type="text"
 placeholder="Search terms…"
 value={search}
 onChange={(e) => setSearch(e.target.value)}
 className="w-full rounded-lg border border-gray-300 py-2.5 pl-10 pr-4 text-sm shadow-sm focus:border-indigo-400 focus:outline-none focus:ring-2 focus:ring-indigo-100"
 style={{ backgroundColor: 'var(--card-bg)', color: 'var(--text-primary)' }}
 />
 </div>

 {/* Categories */}
 <div className="mt-6 space-y-4">
 {filtered.length === 0 && (
 <p className="py-8 text-center" style={{ color: 'var(--text-tertiary)' }}>No terms match your search.</p>
 )}

 {filtered.map((group) => {
 const origIdx = glossaryData.findIndex(
 (g) => g.category === group.category
 )
 const isOpen = expanded[origIdx]

 return (
 <div key={group.category} className="rounded-xl border shadow-sm" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
 <button
 onClick={() => toggle(origIdx)}
 className="flex w-full items-center justify-between px-5 py-3.5 text-left"
 >
 <span className="text-sm font-semibold" style={{ color: '#6366f1' }}>
 {group.icon && <span className="mr-2">{group.icon}</span>}
 {group.category}
 <span className="ml-2 text-xs font-normal" style={{ color: 'var(--text-tertiary)' }}>({group.terms.length} terms)</span>
 </span>
 {isOpen ? (
 <FiChevronDown size={18} style={{ color: 'var(--text-tertiary)' }} />
 ) : (
 <FiChevronRight size={18} style={{ color: 'var(--text-tertiary)' }} />
 )}
 </button>

 {isOpen && (
 <ul className="divide-y border-t" style={{ borderColor: 'var(--border-primary)' }}>
 {group.terms.map((term) => {
 const termSlug = term.title.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/(^-|-$)/g, '')
 return (
 <li key={term.title} id={termSlug} className="px-5 py-4 transition-all scroll-mt-24">
 <p className="text-sm font-semibold" style={{ color: 'var(--text-primary)' }}>{term.title}</p>
 <p className="mt-1 text-sm leading-relaxed" style={{ color: 'var(--text-secondary)' }}>
 {term.explanation}
 </p>
 {term.example && <ExampleBox>{term.example}</ExampleBox>}
 {term.ratings && <RatingGuide ratings={term.ratings} />}
 {term.scale && <ScaleBar {...term.scale} />}
 {term.visual === 'bar' && term.visualData && (
 <>
 <MiniBar data={term.visualData} colors={term.visualColors} />
 {term.visualCaption && <p className="mt-1 text-xs text-center" style={{ color: 'var(--text-tertiary)' }}>{term.visualCaption}</p>}
 </>
 )}
 {term.visual === 'line' && term.visualData && (
 <>
 <MiniLine data={term.visualData} />
 {term.visualCaption && <p className="mt-1 text-xs text-center" style={{ color: 'var(--text-tertiary)' }}>{term.visualCaption}</p>}
 </>
 )}
 </li>
 )
 })}
 </ul>
 )}
 </div>
 )
 })}
 </div>
 </div>
 )
}
