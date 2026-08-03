import { formatINR } from '../lib/format'

/*
 * Small presentational atoms shared by the standalone calculator/landing pages.
 * These mirror the private atoms inside Tools.jsx. Tools.jsx is a production
 * financial surface, so it is left untouched and this copy is kept additive.
 */

export function InputField({ label, hint, value, onChange, min, max, step = 1, prefix, suffix }) {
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

export function ResultCard({ label, value, sub, color = 'var(--text-primary)', large }) {
  return (
    <div className="rounded-xl border p-4" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
      <p className="text-xs font-medium mb-1" style={{ color: 'var(--text-tertiary)' }}>{label}</p>
      <p className={`font-bold ${large ? 'text-2xl sm:text-3xl' : 'text-xl'}`} style={{ color }}>{value}</p>
      {sub && <p className="text-xs mt-1" style={{ color: 'var(--text-tertiary)' }}>{sub}</p>}
    </div>
  )
}

export function InfoBox({ children, icon = '💡' }) {
  return (
    <div className="rounded-lg border px-4 py-3 text-sm leading-relaxed" style={{ borderColor: 'rgba(99,102,241,0.25)', backgroundColor: 'rgba(99,102,241,0.06)', color: 'var(--text-secondary)' }}>
      <span className="mr-1.5">{icon}</span>{children}
    </div>
  )
}

export function MiniAreaChart({ data, height = 160, color = '#6366f1', label = 'Corpus' }) {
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
            <linearGradient id="calcAreaFill" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor={color} stopOpacity="0.3" />
              <stop offset="100%" stopColor={color} stopOpacity="0.02" />
            </linearGradient>
          </defs>
          <path d={areaPath} fill="url(#calcAreaFill)" />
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
