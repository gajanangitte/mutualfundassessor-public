/**
 * SEBI Risk-o-meter — official 6-level risk classification display.
 * Colors and levels per SEBI circular.
 */

const RISK_LEVELS = {
  'Low Risk':             { level: 1, color: '#08A04B', bg: 'rgba(8,160,75,0.1)' },
  'Low':                  { level: 1, color: '#08A04B', bg: 'rgba(8,160,75,0.1)' },
  'Low to Moderate Risk': { level: 2, color: '#7FFF00', bg: 'rgba(127,255,0,0.1)' },
  'Low to Moderate':      { level: 2, color: '#6BCB3C', bg: 'rgba(107,203,60,0.1)' },
  'Moderate Risk':        { level: 3, color: '#DAA520', bg: 'rgba(218,165,32,0.1)' },
  'Moderate':             { level: 3, color: '#DAA520', bg: 'rgba(218,165,32,0.1)' },
  'Moderately High Risk': { level: 4, color: '#C68E17', bg: 'rgba(198,142,23,0.1)' },
  'Moderately High':      { level: 4, color: '#C68E17', bg: 'rgba(198,142,23,0.1)' },
  'High Risk':            { level: 5, color: '#FF8C00', bg: 'rgba(255,140,0,0.1)' },
  'High':                 { level: 5, color: '#FF8C00', bg: 'rgba(255,140,0,0.1)' },
  'Very High Risk':       { level: 6, color: '#F70D1A', bg: 'rgba(247,13,26,0.1)' },
  'Very High':            { level: 6, color: '#F70D1A', bg: 'rgba(247,13,26,0.1)' },
}

export default function RiskOMeter({ label, compact = false }) {
  if (!label) return null

  const info = RISK_LEVELS[label] || RISK_LEVELS[label + ' Risk'] || null
  if (!info) return <span className="text-xs" style={{ color: 'var(--text-secondary)' }}>{label}</span>

  if (compact) {
    return (
      <span className="inline-flex items-center gap-1 text-xs font-semibold px-2 py-0.5 rounded-full"
        style={{ backgroundColor: info.bg, color: info.color, border: `1px solid ${info.color}30` }}>
        <span className="w-1.5 h-1.5 rounded-full" style={{ backgroundColor: info.color }} />
        {label.replace(' Risk', '')}
      </span>
    )
  }

  return (
    <div className="flex items-center gap-2">
      <div className="flex gap-0.5">
        {[1, 2, 3, 4, 5, 6].map(l => (
          <div key={l} className="w-3 h-2 rounded-sm" style={{
            backgroundColor: l <= info.level
              ? ['#08A04B', '#6BCB3C', '#DAA520', '#C68E17', '#FF8C00', '#F70D1A'][l - 1]
              : 'var(--border-primary)',
            opacity: l <= info.level ? 1 : 0.3,
          }} />
        ))}
      </div>
      <span className="text-xs font-semibold" style={{ color: info.color }}>
        {label.replace(' Risk', '')}
      </span>
    </div>
  )
}
