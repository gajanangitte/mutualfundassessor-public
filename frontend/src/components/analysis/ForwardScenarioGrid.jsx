const formatPercent = (value) => {
  const numeric = Number(value)
  return Number.isFinite(numeric) ? `${numeric.toFixed(1)}%` : '—'
}

export default function ForwardScenarioGrid({ scenarios }) {
  if (!scenarios?.length) return null

  return (
    <div className="space-y-3">
      <div className="rounded-xl border px-4 py-3" style={{ borderColor: 'rgba(79,70,229,0.25)', backgroundColor: 'rgba(79,70,229,0.06)' }}>
        <p className="text-sm font-bold" style={{ color: 'var(--text-primary)' }}>🔭 Forward-looking what-if scenarios</p>
        <p className="mt-1 text-xs leading-relaxed" style={{ color: 'var(--text-secondary)' }}>
          Conditional exposure ranges—not event probabilities or return forecasts. Low confidence means category-level exposure was used because detailed fund holdings were unavailable.
        </p>
      </div>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {scenarios.map((scenario) => {
          const range = scenario.impact_range_pct || {}
          return (
            <div key={scenario.scenario_id} className="rounded-xl border p-4" style={{ borderColor: 'var(--border-primary)', backgroundColor: 'var(--page-bg)' }}>
              <div className="flex items-start justify-between gap-2">
                <span className="text-sm font-bold" style={{ color: 'var(--text-primary)' }}>{scenario.name}</span>
                <span className="rounded-full px-2 py-0.5 text-[10px] font-semibold" style={{ backgroundColor: 'var(--card-bg)', color: 'var(--text-secondary)' }}>
                  {scenario.exposure_confidence} exposure confidence
                </span>
              </div>
              <p className="mt-1 text-xs" style={{ color: 'var(--text-secondary)' }}>{scenario.description}</p>
              <div className="mt-3">
                <p className="text-[10px] uppercase tracking-wide" style={{ color: 'var(--text-secondary)' }}>Conditional portfolio range</p>
                <p className="text-lg font-bold" style={{ color: 'var(--text-primary)' }}>
                  {formatPercent(range.low)} to {formatPercent(range.high)}
                </p>
                <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>
                  Central sensitivity: {formatPercent(range.mid)} • {scenario.horizon}
                </p>
              </div>
              {scenario.transmission_channels?.length > 0 && (
                <p className="mt-2 text-[10px]" style={{ color: 'var(--text-secondary)' }}>
                  Channels: {scenario.transmission_channels.join(', ')}
                </p>
              )}
            </div>
          )
        })}
      </div>
    </div>
  )
}
