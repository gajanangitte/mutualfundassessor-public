import { useState, useCallback } from 'react'
import api from '../lib/api'
import { formatINR } from '../lib/format'

const FIELD_HINTS = {
  current_age: 'Your age today. Starting early gives you a huge compounding advantage.',
  retirement_age: 'When you plan to stop working. Most people target 55-65.',
  life_expectancy: 'Plan for longer — running out of money at 80 is worse than having extra.',
  monthly_expenses: 'Your current monthly spending. Include rent, groceries, EMIs, bills, leisure — everything.',
  current_savings: 'All your existing investments: MFs, FDs, stocks, NPS, EPF, PPF combined.',
  monthly_sip: 'How much you invest every month through SIPs and recurring deposits.',
  expected_return_pre: 'Expected annual return before retirement. Equity MFs: 12-15%, Balanced: 10-12%.',
  expected_return_post: 'Expected return after retirement. Conservative mix: 7-9% (more debt, less equity).',
  inflation: 'India\'s long-term inflation: 6-7%. This erodes your purchasing power over time.',
}

export default function RetirementCalculator() {
  const [inputs, setInputs] = useState({
    current_age: 30,
    retirement_age: 60,
    life_expectancy: 85,
    monthly_expenses: 50000,
    current_savings: 0,
    monthly_sip: 10000,
    expected_return_pre: 12,
    expected_return_post: 8,
    inflation: 6,
  })
  const [result, setResult] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)

  const handleChange = (field, value) => {
    setInputs(prev => ({ ...prev, [field]: value }))
    setResult(null)
  }

  const calculate = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const res = await api.post('/analysis/retirement-calculator', inputs)
      setResult(res.data)
    } catch (e) {
      setError(e.response?.data?.detail || 'Calculation failed')
    } finally {
      setLoading(false)
    }
  }, [inputs])

  const readiness = result?.readiness_pct || 0
  const readinessColor = readiness >= 100 ? '#10b981' : readiness >= 70 ? '#f59e0b' : '#ef4444'

  return (
    <div>
      <p className="text-sm mb-4" style={{ color: 'var(--text-secondary)' }}>
        Find out if you're saving enough to retire comfortably. Adjust the sliders to see how small changes today create massive differences.
      </p>

      <div className="grid grid-cols-1 md:grid-cols-3 gap-4 mb-4">
        {[
          { key: 'current_age', label: 'Current Age', min: 18, max: 70, step: 1, suffix: ' yrs' },
          { key: 'retirement_age', label: 'Retirement Age', min: 40, max: 75, step: 1, suffix: ' yrs' },
          { key: 'life_expectancy', label: 'Plan Until Age', min: 70, max: 100, step: 1, suffix: ' yrs' },
        ].map(({ key, label, min, max, step, suffix }) => (
          <div key={key} className="rounded-xl p-3 border" style={{ borderColor: 'var(--border-primary)', backgroundColor: 'var(--bg-secondary)' }}>
            <label className="text-xs font-medium block mb-1" style={{ color: 'var(--text-secondary)' }}>{label}</label>
            <div className="flex items-center gap-2">
              <input type="range" min={min} max={max} step={step} value={inputs[key]}
                onChange={e => handleChange(key, Number(e.target.value))}
                className="flex-1 h-1.5 rounded-lg appearance-none cursor-pointer accent-indigo-500"
                style={{ background: `linear-gradient(to right, #6366f1 ${((inputs[key] - min) / (max - min)) * 100}%, var(--border-primary) 0%)` }}
              />
              <span className="text-sm font-bold min-w-[40px] text-right" style={{ color: 'var(--text-primary)' }}>{inputs[key]}{suffix}</span>
            </div>
            <p className="text-[10px] mt-1" style={{ color: 'var(--text-tertiary)' }}>{FIELD_HINTS[key]}</p>
          </div>
        ))}
      </div>

      <div className="grid grid-cols-1 md:grid-cols-3 gap-4 mb-4">
        {[
          { key: 'monthly_expenses', label: 'Monthly Expenses (today)', prefix: '₹', type: 'number' },
          { key: 'current_savings', label: 'Total Savings Today', prefix: '₹', type: 'number' },
          { key: 'monthly_sip', label: 'Monthly SIP / Investment', prefix: '₹', type: 'number' },
        ].map(({ key, label, prefix, type }) => (
          <div key={key} className="rounded-xl p-3 border" style={{ borderColor: 'var(--border-primary)', backgroundColor: 'var(--bg-secondary)' }}>
            <label className="text-xs font-medium block mb-1" style={{ color: 'var(--text-secondary)' }}>{label}</label>
            <div className="flex items-center gap-1">
              <span className="text-sm" style={{ color: 'var(--text-secondary)' }}>{prefix}</span>
              <input type={type} value={inputs[key]} onChange={e => handleChange(key, Number(e.target.value))}
                className="w-full rounded-lg px-2 py-1.5 text-sm border" style={{ backgroundColor: 'var(--bg-primary)', borderColor: 'var(--border-primary)', color: 'var(--text-primary)' }}
              />
            </div>
            <p className="text-[10px] mt-1" style={{ color: 'var(--text-tertiary)' }}>{FIELD_HINTS[key]}</p>
          </div>
        ))}
      </div>

      <div className="grid grid-cols-1 md:grid-cols-3 gap-4 mb-4">
        {[
          { key: 'expected_return_pre', label: 'Pre-Retirement Return', suffix: '%', min: 4, max: 20, step: 0.5 },
          { key: 'expected_return_post', label: 'Post-Retirement Return', suffix: '%', min: 4, max: 15, step: 0.5 },
          { key: 'inflation', label: 'Inflation Rate', suffix: '%', min: 3, max: 10, step: 0.5 },
        ].map(({ key, label, suffix, min, max, step }) => (
          <div key={key} className="rounded-xl p-3 border" style={{ borderColor: 'var(--border-primary)', backgroundColor: 'var(--bg-secondary)' }}>
            <label className="text-xs font-medium block mb-1" style={{ color: 'var(--text-secondary)' }}>{label}</label>
            <div className="flex items-center gap-2">
              <input type="range" min={min} max={max} step={step} value={inputs[key]}
                onChange={e => handleChange(key, Number(e.target.value))}
                className="flex-1 h-1.5 rounded-lg appearance-none cursor-pointer accent-indigo-500"
                style={{ background: `linear-gradient(to right, #6366f1 ${((inputs[key] - min) / (max - min)) * 100}%, var(--border-primary) 0%)` }}
              />
              <span className="text-sm font-bold min-w-[40px] text-right" style={{ color: 'var(--text-primary)' }}>{inputs[key]}{suffix}</span>
            </div>
            <p className="text-[10px] mt-1" style={{ color: 'var(--text-tertiary)' }}>{FIELD_HINTS[key]}</p>
          </div>
        ))}
      </div>

      <button onClick={calculate} disabled={loading}
        className="w-full py-2.5 rounded-xl font-bold text-white text-sm transition-all cursor-pointer"
        style={{ background: loading ? '#9ca3af' : 'linear-gradient(135deg, #6366f1, #8b5cf6)', opacity: loading ? 0.7 : 1 }}>
        {loading ? '⏳ Calculating...' : '🧮 Calculate Retirement Readiness'}
      </button>

      {error && <p className="text-red-500 text-sm mt-2">{error}</p>}

      {result && (
        <div className="mt-4 space-y-4">
          {/* Readiness Gauge */}
          <div className="rounded-xl p-4 border text-center" style={{ borderColor: readinessColor + '40', backgroundColor: readinessColor + '10' }}>
            <p className="text-xs uppercase tracking-wider mb-1" style={{ color: 'var(--text-secondary)' }}>Retirement Readiness</p>
            <p className="text-4xl font-black" style={{ color: readinessColor }}>{readiness}%</p>
            <p className="text-sm mt-1" style={{ color: 'var(--text-secondary)' }}>
              {readiness >= 100 ? '🎉 You\'re on track! Your savings + SIPs will cover your retirement.' :
               readiness >= 70 ? '⚠️ Almost there — a small increase in SIP can close the gap.' :
               '❌ Significant gap — you need to increase SIPs or extend your working years.'}
            </p>
          </div>

          {/* Key Numbers */}
          <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
            <div className="rounded-xl p-3 border text-center" style={{ borderColor: 'var(--border-primary)', backgroundColor: 'var(--bg-secondary)' }}>
              <p className="text-[10px] uppercase" style={{ color: 'var(--text-tertiary)' }}>Corpus Needed</p>
              <p className="text-lg font-bold" style={{ color: '#ef4444' }}>{formatINR(result.corpus_needed)}</p>
            </div>
            <div className="rounded-xl p-3 border text-center" style={{ borderColor: 'var(--border-primary)', backgroundColor: 'var(--bg-secondary)' }}>
              <p className="text-[10px] uppercase" style={{ color: 'var(--text-tertiary)' }}>Projected Corpus</p>
              <p className="text-lg font-bold" style={{ color: result.on_track ? '#10b981' : '#f59e0b' }}>{formatINR(result.projected_corpus)}</p>
            </div>
            <div className="rounded-xl p-3 border text-center" style={{ borderColor: 'var(--border-primary)', backgroundColor: 'var(--bg-secondary)' }}>
              <p className="text-[10px] uppercase" style={{ color: 'var(--text-tertiary)' }}>Monthly at Retirement</p>
              <p className="text-lg font-bold" style={{ color: 'var(--text-primary)' }}>{formatINR(result.monthly_expense_at_retirement)}</p>
            </div>
            <div className="rounded-xl p-3 border text-center" style={{ borderColor: result.gap > 0 ? '#ef444440' : '#10b98140', backgroundColor: result.gap > 0 ? '#ef444410' : '#10b98110' }}>
              <p className="text-[10px] uppercase" style={{ color: 'var(--text-tertiary)' }}>{result.gap > 0 ? 'Shortfall' : 'Surplus'}</p>
              <p className="text-lg font-bold" style={{ color: result.gap > 0 ? '#ef4444' : '#10b981' }}>{formatINR(result.gap || result.projected_corpus - result.corpus_needed)}</p>
            </div>
          </div>

          {/* Additional SIP needed */}
          {result.additional_sip_needed > 0 && (
            <div className="rounded-xl p-4 border" style={{ borderColor: '#6366f140', backgroundColor: '#6366f108' }}>
              <p className="text-sm font-medium" style={{ color: 'var(--text-primary)' }}>
                💡 To close the gap, increase your monthly SIP by <strong style={{ color: '#6366f1' }}>{formatINR(result.additional_sip_needed)}/month</strong>
              </p>
              <p className="text-xs mt-1" style={{ color: 'var(--text-secondary)' }}>
                That's {formatINR(result.additional_sip_needed * 12)}/year extra. Even half this amount will significantly improve your readiness.
              </p>
            </div>
          )}

          {/* Disclaimer */}
          <p className="text-[10px] text-center" style={{ color: 'var(--text-tertiary)' }}>
            ⚠️ This is a simplified projection. Actual returns vary. Inflation may be higher/lower. Consult a SEBI-registered investment adviser for personalized retirement planning.
          </p>
        </div>
      )}
    </div>
  )
}
