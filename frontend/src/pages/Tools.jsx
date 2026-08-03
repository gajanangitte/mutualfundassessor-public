import { useState, useMemo } from 'react'
import SEO from '../components/SEO'
import SEBIDisclaimer from '../components/SEBIDisclaimer'
import { formatINR, formatINRFull } from '../lib/format'

/* ── Shared UI primitives ── */

function InputField({ label, hint, value, onChange, min, max, step = 1, prefix, suffix }) {
  return (
    <div>
      <label className="block text-sm font-medium mb-1" style={{ color: 'var(--text-primary)' }}>{label}</label>
      <div className="relative">
        {prefix && <span className="absolute left-3 top-1/2 -translate-y-1/2 text-sm font-medium" style={{ color: 'var(--text-tertiary)' }}>{prefix}</span>}
        <input
          type="number"
          value={value}
          onChange={e => onChange(e.target.value === '' ? '' : Number(e.target.value))}
          min={min}
          max={max}
          step={step}
          className="w-full p-2.5 border rounded-lg text-sm focus:ring-2 focus:ring-indigo-500 focus:border-indigo-500 outline-none transition-colors"
          style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)', color: 'var(--text-primary)', paddingLeft: prefix ? '1.75rem' : undefined, paddingRight: suffix ? '2.5rem' : undefined }}
        />
        {suffix && <span className="absolute right-3 top-1/2 -translate-y-1/2 text-sm" style={{ color: 'var(--text-tertiary)' }}>{suffix}</span>}
      </div>
      {hint && <p className="mt-1 text-xs" style={{ color: 'var(--text-tertiary)' }}>{hint}</p>}
    </div>
  )
}

function SelectField({ label, hint, value, onChange, options }) {
  return (
    <div>
      <label className="block text-sm font-medium mb-1" style={{ color: 'var(--text-primary)' }}>{label}</label>
      <select
        value={value}
        onChange={e => onChange(e.target.value)}
        className="w-full p-2.5 border rounded-lg text-sm font-medium focus:ring-2 focus:ring-indigo-500 focus:border-indigo-500 outline-none transition-colors"
        style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)', color: 'var(--text-primary)' }}
      >
        {options.map(o => <option key={o.value} value={o.value}>{o.label}</option>)}
      </select>
      {hint && <p className="mt-1 text-xs" style={{ color: 'var(--text-tertiary)' }}>{hint}</p>}
    </div>
  )
}

function ResultCard({ label, value, sub, color = 'var(--text-primary)', large }) {
  return (
    <div className="rounded-xl border p-4" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
      <p className="text-xs font-medium mb-1" style={{ color: 'var(--text-tertiary)' }}>{label}</p>
      <p className={`font-bold ${large ? 'text-2xl sm:text-3xl' : 'text-xl'}`} style={{ color }}>{value}</p>
      {sub && <p className="text-xs mt-1" style={{ color: 'var(--text-tertiary)' }}>{sub}</p>}
    </div>
  )
}

function InfoBox({ children, icon = '💡' }) {
  return (
    <div className="rounded-lg border px-4 py-3 text-sm leading-relaxed" style={{ borderColor: 'rgba(99,102,241,0.25)', backgroundColor: 'rgba(99,102,241,0.06)', color: 'var(--text-secondary)' }}>
      <span className="mr-1.5">{icon}</span>{children}
    </div>
  )
}

/* ── Simple SVG Area/Bar Chart ── */

function MiniAreaChart({ data, height = 160, color = '#6366f1', label = 'Corpus' }) {
  if (!data || data.length < 2) return null
  const maxVal = Math.max(...data.map(d => d.value))
  const minVal = 0
  const range = maxVal - minVal || 1
  const w = 100
  const h = 100
  const points = data.map((d, i) => {
    const x = (i / (data.length - 1)) * w
    const y = h - ((d.value - minVal) / range) * (h * 0.85)
    return `${x},${y}`
  })
  const areaPath = `M0,${h} L${points.join(' L')} L${w},${h} Z`
  const linePath = `M${points.join(' L')}`
  return (
    <div className="mt-4">
      <p className="text-xs font-medium mb-2" style={{ color: 'var(--text-tertiary)' }}>{label} Growth Over Time</p>
      <div className="rounded-lg border overflow-hidden" style={{ borderColor: 'var(--border-primary)', backgroundColor: 'var(--card-bg)' }}>
        <svg viewBox={`0 0 ${w} ${h + 10}`} preserveAspectRatio="none" style={{ width: '100%', height }}>
          <defs>
            <linearGradient id="areaFill" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor={color} stopOpacity="0.3" />
              <stop offset="100%" stopColor={color} stopOpacity="0.02" />
            </linearGradient>
          </defs>
          <path d={areaPath} fill="url(#areaFill)" />
          <path d={linePath} fill="none" stroke={color} strokeWidth="0.8" />
        </svg>
        <div className="flex justify-between px-3 pb-2 text-[10px]" style={{ color: 'var(--text-tertiary)' }}>
          <span>Year {data[0]?.year ?? 0}</span>
          <span>{formatINR(maxVal)}</span>
          <span>Year {data[data.length - 1]?.year ?? ''}</span>
        </div>
      </div>
    </div>
  )
}

/* ═══════════════════════════════════════════
   TAB 1: SIP Calculator
   ═══════════════════════════════════════════ */

function SIPCalculator() {
  const [sip, setSip] = useState(5000)
  const [ret, setRet] = useState(12)
  const [years, setYears] = useState(10)
  const [stepUp, setStepUp] = useState(10)
  const [showLumpsum, setShowLumpsum] = useState(false)

  const calc = useMemo(() => {
    const monthlyRate = (ret / 100) / 12
    let totalInvested = 0
    let corpusNoStep = 0
    let corpusWithStep = 0
    let currentSip = sip || 0
    const chartData = []

    for (let yr = 1; yr <= (years || 1); yr++) {
      for (let m = 0; m < 12; m++) {
        totalInvested += currentSip
        corpusNoStep = (corpusNoStep + (sip || 0)) * (1 + monthlyRate)
        corpusWithStep = (corpusWithStep + currentSip) * (1 + monthlyRate)
      }
      chartData.push({ year: yr, value: Math.round(corpusWithStep) })
      currentSip = Math.round(currentSip * (1 + (stepUp || 0) / 100))
    }

    // Lumpsum: invest total invested amount at start, compound for full period
    const lumpsumCorpus = totalInvested * Math.pow(1 + (ret || 0) / 100, years || 1)

    return {
      totalInvested: Math.round(totalInvested),
      corpusNoStep: Math.round(corpusNoStep),
      corpusWithStep: Math.round(corpusWithStep),
      wealthGained: Math.round(corpusWithStep - totalInvested),
      lumpsumCorpus: Math.round(lumpsumCorpus),
      chartData,
    }
  }, [sip, ret, years, stepUp])

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <InputField label="Monthly SIP Amount" prefix="₹" value={sip} onChange={setSip} min={500} max={500000} step={500} hint="Amount you invest every month" />
        <InputField label="Expected Annual Return" suffix="%" value={ret} onChange={setRet} min={4} max={30} step={0.5} hint="Historical equity average: 12-15%" />
        <InputField label="Investment Period" suffix="yrs" value={years} onChange={setYears} min={1} max={40} hint="How long you plan to invest" />
        <InputField label="Annual Step-up" suffix="%" value={stepUp} onChange={setStepUp} min={0} max={25} hint="Increase SIP by this % each year (e.g. with salary hikes)" />
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <ResultCard label="Total Invested" value={formatINR(calc.totalInvested)} sub={formatINRFull(calc.totalInvested)} />
        <ResultCard label="Expected Corpus (with step-up)" value={formatINR(calc.corpusWithStep)} sub={formatINRFull(calc.corpusWithStep)} color="#10b981" large />
        <ResultCard label="Corpus (without step-up)" value={formatINR(calc.corpusNoStep)} sub={formatINRFull(calc.corpusNoStep)} />
        <ResultCard label="Wealth Gained" value={formatINR(calc.wealthGained)} sub={`${calc.totalInvested > 0 ? ((calc.wealthGained / calc.totalInvested) * 100).toFixed(0) : 0}% returns on investment`} color="#10b981" />
      </div>

      {/* SIP vs Lumpsum toggle */}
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
        <div className="rounded-xl border p-4 space-y-3" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
          <p className="text-sm font-semibold" style={{ color: 'var(--text-primary)' }}>If you invested {formatINR(calc.totalInvested)} as lumpsum at start:</p>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
            <ResultCard label="Lumpsum Corpus" value={formatINR(calc.lumpsumCorpus)} color="#8b5cf6" />
            <ResultCard label="SIP Corpus (with step-up)" value={formatINR(calc.corpusWithStep)} color="#10b981" />
            <ResultCard label="Difference" value={formatINR(calc.lumpsumCorpus - calc.corpusWithStep)} sub={calc.lumpsumCorpus > calc.corpusWithStep ? 'Lumpsum wins (money in market longer)' : 'SIP wins (rupee cost averaging)'} color={calc.lumpsumCorpus > calc.corpusWithStep ? '#8b5cf6' : '#10b981'} />
          </div>
          <InfoBox>
            Lumpsum usually wins mathematically because money is invested for the entire period. But SIP wins psychologically — it's easier to commit ₹{(sip || 0).toLocaleString('en-IN')}/month than {formatINR(calc.totalInvested)} upfront, and you benefit from rupee cost averaging during market dips.
          </InfoBox>
        </div>
      )}

      <MiniAreaChart data={calc.chartData} />
    </div>
  )
}

/* ═══════════════════════════════════════════
   TAB 2: Direct vs Regular Savings Calculator
   ═══════════════════════════════════════════ */

function DirectVsRegularCalculator() {
  const [sip, setSip] = useState(10000)
  const [years, setYears] = useState(20)
  const [directReturn, setDirectReturn] = useState(12)
  const [commissionDrag, setCommissionDrag] = useState(1.0)

  const calc = useMemo(() => {
    const regularReturn = directReturn - commissionDrag
    const directMonthly = (directReturn / 100) / 12
    const regularMonthly = (regularReturn / 100) / 12
    const yearData = []
    let directCorpus = 0
    let regularCorpus = 0
    const monthlySip = sip || 0

    for (let yr = 1; yr <= (years || 1); yr++) {
      for (let m = 0; m < 12; m++) {
        directCorpus = (directCorpus + monthlySip) * (1 + directMonthly)
        regularCorpus = (regularCorpus + monthlySip) * (1 + regularMonthly)
      }
      yearData.push({
        year: yr,
        direct: Math.round(directCorpus),
        regular: Math.round(regularCorpus),
        diff: Math.round(directCorpus - regularCorpus),
      })
    }

    const totalInvested = monthlySip * 12 * (years || 1)
    const lost = Math.round(directCorpus - regularCorpus)
    const pctLost = directCorpus > 0 ? ((lost / directCorpus) * 100).toFixed(1) : 0

    return { directCorpus: Math.round(directCorpus), regularCorpus: Math.round(regularCorpus), lost, pctLost, totalInvested, yearData }
  }, [sip, years, directReturn, commissionDrag])

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <InputField label="Monthly SIP" prefix="₹" value={sip} onChange={setSip} min={500} max={500000} step={500} hint="Your monthly investment amount" />
        <InputField label="Investment Period" suffix="yrs" value={years} onChange={setYears} min={1} max={40} hint="How long you'll stay invested" />
        <InputField label="Expected Return (Direct)" suffix="%" value={directReturn} onChange={setDirectReturn} min={4} max={30} step={0.5} hint="Return for Direct plan (typically 0.5-1.5% more)" />
        <InputField label="Commission Drag" suffix="%" value={commissionDrag} onChange={setCommissionDrag} min={0.5} max={1.5} step={0.1} hint="Extra expense ratio in Regular plan (typically 0.5-1.5%)" />
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <ResultCard label="Direct Plan Corpus" value={formatINR(calc.directCorpus)} sub={formatINRFull(calc.directCorpus)} color="#10b981" />
        <ResultCard label="Regular Plan Corpus" value={formatINR(calc.regularCorpus)} sub={formatINRFull(calc.regularCorpus)} />
        <ResultCard label="₹ LOST to Commissions" value={formatINR(calc.lost)} sub={`${calc.pctLost}% of your Direct returns — gone!`} color="#ef4444" large />
        <ResultCard label="Total Invested" value={formatINR(calc.totalInvested)} sub="Same amount in both plans" />
      </div>

      <InfoBox icon="⚠️">
        Regular plans pay ~1% annual commission to distributors/banks. Over {years} years, this costs you <strong style={{ color: '#ef4444' }}>{formatINR(calc.lost)}</strong> on a ₹{(sip || 0).toLocaleString('en-IN')}/month SIP. <strong>Always choose Direct plans</strong> — buy from AMC website, Kuvera, Zerodha Coin, or MF Central (CAMS/KFintech). Same fund, same manager, just lower expense ratio.
      </InfoBox>

      {/* Year-by-year comparison table */}
      {calc.yearData.length > 0 && (
        <div className="rounded-xl border overflow-hidden" style={{ borderColor: 'var(--border-primary)' }}>
          <p className="px-4 py-3 text-sm font-semibold" style={{ color: 'var(--text-primary)', backgroundColor: 'var(--card-bg)' }}>Year-by-Year Comparison</p>
          <div className="overflow-x-auto">
            <table className="w-full text-sm" style={{ color: 'var(--text-primary)' }}>
              <thead>
                <tr style={{ backgroundColor: 'var(--bg-secondary)' }}>
                  <th className="px-4 py-2 text-left text-xs font-medium" style={{ color: 'var(--text-tertiary)' }}>Year</th>
                  <th className="px-4 py-2 text-right text-xs font-medium" style={{ color: 'var(--text-tertiary)' }}>Direct Plan</th>
                  <th className="px-4 py-2 text-right text-xs font-medium" style={{ color: 'var(--text-tertiary)' }}>Regular Plan</th>
                  <th className="px-4 py-2 text-right text-xs font-medium" style={{ color: '#ef4444' }}>₹ Lost</th>
                </tr>
              </thead>
              <tbody>
                {calc.yearData.filter((_, i) => i < 5 || (i + 1) % 5 === 0 || i === calc.yearData.length - 1).map(row => (
                  <tr key={row.year} className="border-t" style={{ borderColor: 'var(--border-primary)' }}>
                    <td className="px-4 py-2 font-medium">{row.year}</td>
                    <td className="px-4 py-2 text-right" style={{ color: '#10b981' }}>{formatINR(row.direct)}</td>
                    <td className="px-4 py-2 text-right">{formatINR(row.regular)}</td>
                    <td className="px-4 py-2 text-right font-semibold" style={{ color: '#ef4444' }}>{formatINR(row.diff)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      <MiniAreaChart
        data={calc.yearData.map(d => ({ year: d.year, value: d.diff }))}
        color="#ef4444"
        label="Commission Loss"
      />
    </div>
  )
}

/* ═══════════════════════════════════════════
   TAB 3: LTCG / STCG Tax Calculator
   ═══════════════════════════════════════════ */

function TaxCalculator() {
  const [holdingMonths, setHoldingMonths] = useState(18)
  const [purchaseAmount, setPurchaseAmount] = useState(500000)
  const [redemptionValue, setRedemptionValue] = useState(650000)
  const [fundType, setFundType] = useState('equity')

  const calc = useMemo(() => {
    const gain = (redemptionValue || 0) - (purchaseAmount || 0)
    if (gain <= 0) return { gain, taxableGain: 0, tax: 0, netGain: gain, type: 'No gain', rate: '0%', isLTCG: false }

    const months = holdingMonths || 0
    let isLTCG = false
    let taxRate = 0
    let taxableGain = gain
    let type = ''
    let rate = ''

    if (fundType === 'equity' || fundType === 'hybrid') {
      const threshold = fundType === 'equity' ? 12 : 12
      isLTCG = months >= threshold
      if (isLTCG) {
        // LTCG: 12.5% above ₹1.25L exemption
        taxableGain = Math.max(0, gain - 125000)
        taxRate = 0.125
        type = 'LTCG (Long Term Capital Gains)'
        rate = '12.5% above ₹1.25L exemption'
      } else {
        taxRate = 0.20
        taxableGain = gain
        type = 'STCG (Short Term Capital Gains)'
        rate = '20%'
      }
    } else {
      // Debt funds (purchased after April 2023) — taxed at slab rate
      taxRate = 0.30 // assuming highest slab
      taxableGain = gain
      type = 'Taxed at Income Tax Slab Rate'
      rate = 'Up to 30% (slab rate)'
      isLTCG = false
    }

    const tax = Math.round(taxableGain * taxRate)
    const netGain = gain - tax

    return { gain, taxableGain, tax, netGain, type, rate, isLTCG }
  }, [holdingMonths, purchaseAmount, redemptionValue, fundType])

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <InputField label="Holding Period" suffix="months" value={holdingMonths} onChange={setHoldingMonths} min={1} max={480} hint="How long you held the investment" />
        <InputField label="Purchase Amount" prefix="₹" value={purchaseAmount} onChange={setPurchaseAmount} min={1000} max={100000000} step={1000} hint="Total amount you invested" />
        <InputField label="Current / Redemption Value" prefix="₹" value={redemptionValue} onChange={setRedemptionValue} min={0} max={1000000000} step={1000} hint="Value at redemption or current NAV × units" />
        <SelectField
          label="Fund Type"
          value={fundType}
          onChange={setFundType}
          options={[
            { value: 'equity', label: 'Equity Fund (≥65% in stocks)' },
            { value: 'debt', label: 'Debt Fund' },
            { value: 'hybrid', label: 'Hybrid / Balanced (≥65% equity)' },
          ]}
          hint="Tax rules differ by fund category"
        />
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-4">
        <ResultCard label="Total Gain" value={formatINR(calc.gain)} color={calc.gain >= 0 ? '#10b981' : '#ef4444'} />
        <ResultCard label="Tax Type" value={calc.type} sub={calc.rate} />
        <ResultCard label="Taxable Gain" value={formatINR(calc.taxableGain)} sub={fundType === 'equity' && calc.isLTCG ? '₹1.25L exemption applied' : undefined} />
        <ResultCard label="Estimated Tax" value={formatINR(calc.tax)} color="#ef4444" large />
        <ResultCard label="Net Gain After Tax" value={formatINR(calc.netGain)} color="#10b981" />
      </div>

      {/* Tax rules summary */}
      <div className="rounded-xl border p-4 space-y-3" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
        <p className="text-sm font-semibold" style={{ color: 'var(--text-primary)' }}>📋 Current Tax Rules (effective since 23 Jul 2024)</p>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs" style={{ color: 'var(--text-secondary)' }}>
          <div className="rounded-lg border p-3" style={{ borderColor: 'var(--border-primary)' }}>
            <p className="font-semibold mb-1" style={{ color: 'var(--text-primary)' }}>📈 Equity Funds</p>
            <p>• &lt;12 months → STCG @ 20%</p>
            <p>• ≥12 months → LTCG @ 12.5%</p>
            <p>• ₹1.25L exemption per FY on LTCG</p>
          </div>
          <div className="rounded-lg border p-3" style={{ borderColor: 'var(--border-primary)' }}>
            <p className="font-semibold mb-1" style={{ color: 'var(--text-primary)' }}>🏦 Debt Funds</p>
            <p>• All gains taxed at your income tax slab rate</p>
            <p>• No indexation benefit (post April 2023)</p>
            <p>• Calculator assumes 30% slab (highest)</p>
          </div>
          <div className="rounded-lg border p-3" style={{ borderColor: 'var(--border-primary)' }}>
            <p className="font-semibold mb-1" style={{ color: 'var(--text-primary)' }}>⚖️ Hybrid Funds</p>
            <p>• If ≥65% in equity → equity taxation</p>
            <p>• If &lt;65% equity → debt taxation</p>
            <p>• Check scheme document for equity %</p>
          </div>
        </div>
      </div>

      <InfoBox icon="🧠">
        <strong>Tax Harvesting Tip:</strong> Consider booking ₹1.25L LTCG each financial year (April–March) to use the tax-free limit. Sell equity fund units with ₹1.25L profit, pay zero tax, and reinvest the next day. This resets your purchase price higher, reducing future tax liability.
      </InfoBox>
    </div>
  )
}

/* ═══════════════════════════════════════════
   TAB 4: Exit Load Calculator
   ═══════════════════════════════════════════ */

function ExitLoadCalculator() {
  const today = new Date().toISOString().split('T')[0]
  const oneYearAgo = new Date(Date.now() - 180 * 86400000).toISOString().split('T')[0]

  const [investDate, setInvestDate] = useState(oneYearAgo)
  const [redeemDate, setRedeemDate] = useState(today)
  const [amount, setAmount] = useState(100000)
  const [exitLoadPct, setExitLoadPct] = useState(1)
  const [exitLoadPeriod, setExitLoadPeriod] = useState(12)

  const calc = useMemo(() => {
    const start = new Date(investDate)
    const end = new Date(redeemDate || today)
    const diffMs = end - start
    if (diffMs < 0) return { holdingDays: 0, holdingMonths: 0, holdingRemainder: 0, applicable: false, loadAmount: 0, effectiveAmount: amount || 0, freeDate: '' }

    const totalDays = Math.floor(diffMs / 86400000)
    const holdingMonths = Math.floor(totalDays / 30.44)
    const holdingRemainder = Math.round(totalDays % 30.44)
    const periodDays = (exitLoadPeriod || 0) * 30.44
    const applicable = totalDays < periodDays
    const loadAmount = applicable ? Math.round((amount || 0) * (exitLoadPct || 0) / 100) : 0
    const effectiveAmount = (amount || 0) - loadAmount

    const freeDate = new Date(start.getTime() + periodDays * 86400000)
    const freeDateStr = freeDate.toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' })

    return { holdingDays: totalDays, holdingMonths, holdingRemainder, applicable, loadAmount, effectiveAmount, freeDate: freeDateStr }
  }, [investDate, redeemDate, amount, exitLoadPct, exitLoadPeriod, today])

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
        <div>
          <label className="block text-sm font-medium mb-1" style={{ color: 'var(--text-primary)' }}>Investment Date</label>
          <input
            type="date"
            value={investDate}
            onChange={e => setInvestDate(e.target.value)}
            className="w-full p-2.5 border rounded-lg text-sm focus:ring-2 focus:ring-indigo-500 focus:border-indigo-500 outline-none transition-colors"
            style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)', color: 'var(--text-primary)' }}
          />
          <p className="mt-1 text-xs" style={{ color: 'var(--text-tertiary)' }}>When you invested in the fund</p>
        </div>
        <div>
          <label className="block text-sm font-medium mb-1" style={{ color: 'var(--text-primary)' }}>Redemption Date</label>
          <input
            type="date"
            value={redeemDate}
            onChange={e => setRedeemDate(e.target.value)}
            className="w-full p-2.5 border rounded-lg text-sm focus:ring-2 focus:ring-indigo-500 focus:border-indigo-500 outline-none transition-colors"
            style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)', color: 'var(--text-primary)' }}
          />
          <p className="mt-1 text-xs" style={{ color: 'var(--text-tertiary)' }}>When you plan to redeem (default: today)</p>
        </div>
        <InputField label="Investment Amount" prefix="₹" value={amount} onChange={setAmount} min={1000} max={100000000} step={1000} hint="The amount you're redeeming" />
      </div>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
        <InputField label="Exit Load" suffix="%" value={exitLoadPct} onChange={setExitLoadPct} min={0} max={5} step={0.1} hint="Check your fund's scheme document (equity: typically 1%, liquid: 0%)" />
        <InputField label="Exit Load Period" suffix="months" value={exitLoadPeriod} onChange={setExitLoadPeriod} min={0} max={60} hint="Period within which exit load applies (equity: 12 months, liquid: 0.25 months)" />
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-4">
        <ResultCard label="Holding Period" value={`${calc.holdingMonths}m ${calc.holdingRemainder}d`} sub={`${calc.holdingDays} total days`} />
        <ResultCard
          label="Exit Load Applicable?"
          value={calc.applicable ? '⚠️ YES' : '✅ NO'}
          sub={calc.applicable ? `Within ${exitLoadPeriod}-month period` : 'Exit load period has passed'}
          color={calc.applicable ? '#ef4444' : '#10b981'}
          large
        />
        <ResultCard label="Exit Load Amount" value={formatINR(calc.loadAmount)} color={calc.loadAmount > 0 ? '#ef4444' : '#10b981'} />
        <ResultCard label="Amount After Exit Load" value={formatINR(calc.effectiveAmount)} color="#10b981" />
        <ResultCard label="Free to Redeem After" value={calc.freeDate} sub="No exit load after this date" />
      </div>

      <InfoBox icon="📌">
        <strong>Common exit load rules:</strong> Most equity funds charge 1% if redeemed within 12 months. Liquid funds charge 0.007% for day 1, decreasing to 0% after 7 days. ELSS has a 3-year lock-in with no exit load after. Always check your specific fund's scheme information document (SID) for exact exit load rules.
      </InfoBox>
    </div>
  )
}

/* ═══════════════════════════════════════════
   MAIN TOOLS PAGE
   ═══════════════════════════════════════════ */

const TABS = [
  { id: 'sip', label: 'SIP Calculator', icon: '📈', shortLabel: 'SIP' },
  { id: 'direct-vs-regular', label: 'Direct vs Regular', icon: '⚡', shortLabel: 'Direct vs Reg' },
  { id: 'tax', label: 'Tax Calculator', icon: '🧾', shortLabel: 'Tax' },
  { id: 'exit-load', label: 'Exit Load', icon: '🚪', shortLabel: 'Exit Load' },
]

export default function Tools() {
  const [activeTab, setActiveTab] = useState('sip')

  return (
    <div className="max-w-6xl mx-auto">
      <SEO path="/tools" />

      {/* Header */}
      <div className="rounded-2xl bg-gradient-to-r from-purple-600 to-indigo-600 px-6 py-8 mb-6 text-white">
        <h1 className="text-2xl sm:text-3xl font-bold mb-2">🧮 MF Tools & Calculators</h1>
        <p className="text-purple-100 text-sm sm:text-base max-w-2xl">
          Free calculators to plan your mutual fund investments. SIP growth, Direct vs Regular savings, tax estimation, and exit load — all computed instantly in your browser.
        </p>
      </div>

      {/* Tab bar */}
      <div className="flex gap-1 mb-6 overflow-x-auto pb-1 -mx-1 px-1" style={{ scrollbarWidth: 'none' }}>
        {TABS.map(tab => (
          <button
            key={tab.id}
            onClick={() => setActiveTab(tab.id)}
            className={`flex items-center gap-1.5 px-4 py-2.5 rounded-lg text-sm font-medium whitespace-nowrap transition-colors shrink-0 ${
              activeTab === tab.id
                ? 'bg-indigo-600 text-white shadow-md'
                : ''
            }`}
            style={activeTab !== tab.id ? { backgroundColor: 'var(--card-bg)', color: 'var(--text-secondary)', border: '1px solid var(--border-primary)' } : undefined}
          >
            <span>{tab.icon}</span>
            <span className="hidden sm:inline">{tab.label}</span>
            <span className="sm:hidden">{tab.shortLabel}</span>
          </button>
        ))}
      </div>

      {/* Tab content */}
      <div className="rounded-2xl border p-4 sm:p-6" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
        {activeTab === 'sip' && <SIPCalculator />}
        {activeTab === 'direct-vs-regular' && <DirectVsRegularCalculator />}
        {activeTab === 'tax' && <TaxCalculator />}
        {activeTab === 'exit-load' && <ExitLoadCalculator />}
      </div>

      <div className="mt-6">
        <SEBIDisclaimer compact />
      </div>
    </div>
  )
}
