import { useState, useEffect, useMemo } from 'react'
import api from '../lib/api'
import SEO from '../components/SEO'
import SEBIDisclaimer from '../components/SEBIDisclaimer'
import { useToast } from '../lib/ToastContext'

const DIMS = ['returns', 'risk_adjusted', 'downside', 'cost', 'concentration', 'consistency']
const DIM_LABEL = {
  returns: 'Returns', risk_adjusted: 'Risk-Adjusted', downside: 'Downside Protection',
  cost: 'Cost', concentration: 'Concentration', consistency: 'Consistency',
}

const PRESETS = {
  'Backtested default': { returns: 30, risk_adjusted: 10, downside: 5, cost: 15, concentration: 5, consistency: 35 },
  'Lowest cost': { returns: 15, risk_adjusted: 10, downside: 10, cost: 45, concentration: 5, consistency: 15 },
  'Pure returns': { returns: 70, risk_adjusted: 5, downside: 0, cost: 5, concentration: 0, consistency: 20 },
  'Downside-safe': { returns: 10, risk_adjusted: 20, downside: 35, cost: 15, concentration: 5, consistency: 15 },
}

const prettyCat = (c) => c.replace(/_/g, ' ').replace(/\b\w/g, (m) => m.toUpperCase())
const verdictColor = (v) => v === 'Strong Buy' ? '#16a34a' : v === 'Buy' ? '#65a30d' : v === 'Hold' ? '#ca8a04' : '#dc2626'
const peerTierColor = (tier) => tier === 'Top Tier' ? '#16a34a' : tier === 'Above Peers' ? '#2563eb' : tier === 'Around Average' ? '#ca8a04' : '#64748b'
const scoreBandLabel = (verdict) => ({
  'Strong Buy': 'Highest',
  Buy: 'Positive',
  Hold: 'Neutral',
  Underweight: 'Caution',
  Avoid: 'Lowest',
}[verdict] || verdict)

const DEFAULT_SETTINGS = {
  min_aum: '', max_expense_ratio: '', min_track_record_years: 0,
  verdict_strictness: 0, returns_horizon: 0,
}
const ZERO_WEIGHTS = { returns: 0, risk_adjusted: 0, downside: 0, cost: 0, concentration: 0, consistency: 0 }
const TRACK_OPTIONS = [
  { v: 0, label: 'Any' }, { v: 1, label: '≥ 1 year' },
  { v: 3, label: '≥ 3 years' }, { v: 5, label: '≥ 5 years' },
]

export default function ScoringLab() {
  const { error: showError, success: showSuccess } = useToast()
  const [methodology, setMethodology] = useState(null)
  const [weights, setWeights] = useState(PRESETS['Backtested default'])
  const [settings, setSettings] = useState(DEFAULT_SETTINGS)
  const [picks, setPicks] = useState(null)      // { cat: [funds] }
  const [selectedCat, setSelectedCat] = useState('')
  const [loading, setLoading] = useState(false)
  const [saving, setSaving] = useState(false)
  const [savedAt, setSavedAt] = useState(null)

  useEffect(() => {
    api.get('/funds/scoring-methodology').then((r) => setMethodology(r.data)).catch(() => {})
    // Load the user's saved config, if any
    api.get('/user/scoring-config').then((r) => {
      if (r.data?.saved && r.data.weights) {
        setWeights({ ...ZERO_WEIGHTS, ...r.data.weights })
        if (r.data.category) setSelectedCat(r.data.category)
        if (r.data.settings) setSettings({ ...DEFAULT_SETTINGS, ...r.data.settings })
        setSavedAt(r.data.updated_at || 'saved')
      }
    }).catch(() => {})
  }, [])

  const saveConfig = async () => {
    setSaving(true)
    try {
      const res = await api.put('/user/scoring-config', { weights, category: selectedCat || null, settings })
      setSavedAt(res.data?.updated_at || new Date().toISOString())
      showSuccess('Your engine config is saved to your account ✓')
    } catch {
      showError('Could not save your config — please try again')
    } finally {
      setSaving(false)
    }
  }

  const resetConfig = async () => {
    try { await api.delete('/user/scoring-config') } catch { /* ignore */ }
    setWeights({ ...PRESETS['Backtested default'] })
    setSettings({ ...DEFAULT_SETTINGS })
    setSavedAt(null)
    showSuccess('Reset to the default weights & filters')
  }

  const total = useMemo(() => DIMS.reduce((s, d) => s + (Number(weights[d]) || 0), 0) || 1, [weights])

  const rerank = async () => {
    setLoading(true)
    try {
      const res = await api.post('/funds/rank-custom', { weights, settings, top: 10 })
      const tp = res.data?.top_picks || {}
      setPicks(tp)
      const cats = Object.keys(tp).filter((c) => tp[c]?.length)
      if (cats.length && !cats.includes(selectedCat)) setSelectedCat(cats[0])
    } catch {
      showError('Could not re-rank — please try again')
    } finally {
      setLoading(false)
    }
  }

  const setDim = (d, v) => setWeights((w) => ({ ...w, [d]: Number(v) }))
  const setSetting = (k, v) => setSettings((s) => ({ ...s, [k]: v }))
  const applyPreset = (name) => setWeights({ ...PRESETS[name] })

  const cats = picks ? Object.keys(picks).filter((c) => picks[c]?.length).sort() : []
  const shown = picks && selectedCat ? (picks[selectedCat] || []) : []

  return (
    <div className="mx-auto max-w-5xl space-y-6 p-4">
      <SEO path="/scoring-lab" />

      <header className="rounded-2xl px-6 py-5 shadow-lg text-white"
        style={{ background: 'linear-gradient(135deg, #4f46e5 0%, #7c3aed 50%, #a855f7 100%)' }}>
        <h1 className="text-2xl sm:text-3xl font-extrabold tracking-tight">⚙️ Scoring Engine</h1>
        <p className="mt-1 text-sm text-white/85 max-w-2xl">
          Full transparency into how every fund is scored — and the controls to set your <b>own</b> ranking.
          Your custom weights, filters &amp; thresholds are saved to <b>your account only</b> and never change
          the backtested default ranking everyone else sees. This is an educational tool, not investment advice.
        </p>
      </header>

      {/* ── Interactive weight controls ── */}
      <section className="rounded-2xl border p-6 shadow-sm"
        style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
        <div className="flex flex-wrap items-center justify-between gap-2 mb-4">
          <h2 className="text-lg font-semibold" style={{ color: 'var(--text-primary)' }}>Set your ranking weights</h2>
          <div className="flex flex-wrap gap-1.5">
            {Object.keys(PRESETS).map((p) => (
              <button key={p} type="button" onClick={() => applyPreset(p)}
                className="rounded-full border px-3 py-1 text-xs font-medium cursor-pointer transition-colors"
                style={{ borderColor: 'var(--border-primary)', color: 'var(--text-secondary)' }}>
                {p}
              </button>
            ))}
          </div>
        </div>

        <div className="grid gap-4 sm:grid-cols-2">
          {DIMS.map((d) => {
            const pct = Math.round(((Number(weights[d]) || 0) / total) * 100)
            return (
              <div key={d}>
                <div className="flex items-center justify-between text-sm mb-1">
                  <span style={{ color: 'var(--text-primary)' }}>{DIM_LABEL[d]}</span>
                  <span className="font-semibold tabular-nums" style={{ color: 'var(--accent)' }}>{pct}%</span>
                </div>
                <input type="range" min="0" max="100" value={weights[d]}
                  onChange={(e) => setDim(d, e.target.value)}
                  className="w-full accent-indigo-600 cursor-pointer"
                  aria-label={`${DIM_LABEL[d]} weight`} />
                {methodology?.dimensions?.find((x) => x.key === d) && (
                  <p className="mt-0.5 text-xs" style={{ color: 'var(--text-secondary)' }}>
                    {methodology.dimensions.find((x) => x.key === d).description}
                  </p>
                )}
              </div>
            )
          })}
        </div>

        <div className="mt-5 flex flex-wrap items-center gap-3">
          <button type="button" onClick={rerank} disabled={loading}
            className="rounded-lg px-5 py-2.5 text-sm font-bold text-white shadow-sm disabled:opacity-60 cursor-pointer"
            style={{ backgroundColor: '#4f46e5' }}>
            {loading ? 'Re-ranking…' : '🔄 Re-rank funds with my weights'}
          </button>
          <button type="button" onClick={saveConfig} disabled={saving}
            className="rounded-lg border px-4 py-2.5 text-sm font-semibold disabled:opacity-60 cursor-pointer"
            style={{ borderColor: 'var(--accent)', color: 'var(--accent)' }}>
            {saving ? 'Saving…' : '💾 Save my config'}
          </button>
          {savedAt && (
            <button type="button" onClick={resetConfig}
              className="rounded-lg px-3 py-2.5 text-sm font-medium cursor-pointer"
              style={{ color: 'var(--text-secondary)' }}>
              ↺ Reset
            </button>
          )}
          <span className="text-xs" style={{ color: 'var(--text-secondary)' }}>
            {savedAt ? 'Saved ✓ — loads automatically next time.' : 'Weights are normalised to 100%. Save to keep them on your account.'}
          </span>
        </div>
      </section>

      {/* ── Filters & behaviour knobs ── */}
      <section className="rounded-2xl border p-6 shadow-sm"
        style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
        <h2 className="text-lg font-semibold mb-1" style={{ color: 'var(--text-primary)' }}>Filters &amp; behaviour</h2>
        <p className="text-xs mb-4" style={{ color: 'var(--text-secondary)' }}>
          Narrow the universe and tune how strict the engine is. These apply on top of your weights above.
        </p>

        <div className="grid gap-5 sm:grid-cols-2">
          {/* Min AUM */}
          <div>
            <label className="block text-sm mb-1" style={{ color: 'var(--text-primary)' }}>
              Minimum AUM (₹ Cr)
            </label>
            <input type="number" min="0" step="100" value={settings.min_aum}
              onChange={(e) => setSetting('min_aum', e.target.value)}
              placeholder="No minimum"
              className="w-full rounded-lg border px-3 py-2 text-sm"
              style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)', color: 'var(--text-primary)' }} />
            <p className="mt-0.5 text-xs" style={{ color: 'var(--text-secondary)' }}>Hide small, less-liquid funds below this size.</p>
          </div>

          {/* Max expense ratio */}
          <div>
            <label className="block text-sm mb-1" style={{ color: 'var(--text-primary)' }}>
              Maximum expense ratio (%)
            </label>
            <input type="number" min="0" max="5" step="0.05" value={settings.max_expense_ratio}
              onChange={(e) => setSetting('max_expense_ratio', e.target.value)}
              placeholder="No cap"
              className="w-full rounded-lg border px-3 py-2 text-sm"
              style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)', color: 'var(--text-primary)' }} />
            <p className="mt-0.5 text-xs" style={{ color: 'var(--text-secondary)' }}>Exclude funds costlier than this.</p>
          </div>

          {/* Min track record */}
          <div>
            <label className="block text-sm mb-1" style={{ color: 'var(--text-primary)' }}>
              Minimum track record
            </label>
            <select value={settings.min_track_record_years}
              onChange={(e) => setSetting('min_track_record_years', Number(e.target.value))}
              className="w-full rounded-lg border px-3 py-2 text-sm"
              style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)', color: 'var(--text-primary)' }}>
              {TRACK_OPTIONS.map((o) => <option key={o.v} value={o.v}>{o.label}</option>)}
            </select>
            <p className="mt-0.5 text-xs" style={{ color: 'var(--text-secondary)' }}>Require this much history before a fund is eligible.</p>
          </div>

          {/* Verdict strictness */}
          <div>
            <div className="flex items-center justify-between text-sm mb-1">
              <span style={{ color: 'var(--text-primary)' }}>Verdict strictness</span>
              <span className="font-semibold tabular-nums" style={{ color: 'var(--accent)' }}>
                {settings.verdict_strictness > 0 ? `+${settings.verdict_strictness}` : settings.verdict_strictness}
              </span>
            </div>
            <input type="range" min="-15" max="15" step="1" value={settings.verdict_strictness}
              onChange={(e) => setSetting('verdict_strictness', Number(e.target.value))}
              className="w-full accent-indigo-600 cursor-pointer" aria-label="Verdict strictness" />
            <div className="flex justify-between text-xs" style={{ color: 'var(--text-secondary)' }}>
              <span>Lenient</span><span>Default</span><span>Strict</span>
            </div>
          </div>

          {/* Returns horizon */}
          <div className="sm:col-span-2">
            <div className="flex items-center justify-between text-sm mb-1">
              <span style={{ color: 'var(--text-primary)' }}>Returns horizon</span>
              <span className="font-semibold tabular-nums" style={{ color: 'var(--accent)' }}>
                {settings.returns_horizon <= 15 ? 'Long-term' : settings.returns_horizon >= 85 ? 'Recent' : 'Balanced'}
              </span>
            </div>
            <input type="range" min="0" max="100" step="5" value={settings.returns_horizon}
              onChange={(e) => setSetting('returns_horizon', Number(e.target.value))}
              className="w-full accent-indigo-600 cursor-pointer" aria-label="Returns horizon" />
            <div className="flex justify-between text-xs" style={{ color: 'var(--text-secondary)' }}>
              <span>Long-term (5Y — default)</span><span>Recent momentum (1Y)</span>
            </div>
          </div>
        </div>
      </section>

      {/* ── Results ── */}
      {picks && (
        <section className="rounded-2xl border p-6 shadow-sm"
          style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
          <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
            <h2 className="text-lg font-semibold" style={{ color: 'var(--text-primary)' }}>Your ranking</h2>
            {cats.length > 0 && (
              <select value={selectedCat} onChange={(e) => setSelectedCat(e.target.value)}
                className="rounded-lg border px-3 py-1.5 text-sm"
                style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)', color: 'var(--text-primary)' }}>
                {cats.map((c) => <option key={c} value={c}>{prettyCat(c)} ({picks[c].length})</option>)}
              </select>
            )}
          </div>
          {shown.length === 0 ? (
            <p className="text-sm" style={{ color: 'var(--text-secondary)' }}>No funds in this category for these weights.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr style={{ color: 'var(--text-secondary)' }} className="text-left text-xs">
                    <th className="py-2 pr-2">#</th><th className="py-2 pr-2">Fund</th>
                    <th className="py-2 px-2 text-right">Your Score</th>
                    <th className="py-2 px-2 text-center">Peer Tier</th>
                    <th className="py-2 px-2 text-center">Score Band</th>
                    <th className="py-2 px-2 text-center">Data</th>
                    <th className="py-2 px-2 text-right">1Y</th><th className="py-2 px-2 text-right">3Y</th><th className="py-2 px-2 text-right">5Y</th>
                  </tr>
                </thead>
                <tbody>
                  {shown.map((f, i) => (
                    <tr key={f.scheme_code} style={{ borderTop: '1px solid var(--border-primary)' }}>
                      <td className="py-2 pr-2" style={{ color: 'var(--text-secondary)' }}>{f.peer_rank || i + 1}</td>
                      <td className="py-2 pr-2" style={{ color: 'var(--text-primary)' }}>{f.scheme_name}</td>
                      <td className="py-2 px-2 text-right font-bold tabular-nums" style={{ color: 'var(--text-primary)' }}>{Number(f.composite_score).toFixed(1)}/10</td>
                      <td className="py-2 px-2 text-center">
                        <span className="rounded-full px-2 py-0.5 text-xs font-semibold text-white" style={{ backgroundColor: peerTierColor(f.peer_tier) }}>{f.peer_tier || 'Unranked'}</span>
                      </td>
                      <td className="py-2 px-2 text-center">
                        <span className="rounded-full px-2 py-0.5 text-xs font-semibold text-white" style={{ backgroundColor: verdictColor(f.verdict) }}>{scoreBandLabel(f.verdict)}</span>
                      </td>
                      <td className="py-2 px-2 text-center text-xs" style={{ color: 'var(--text-secondary)' }}>{f.data_confidence || 'Low'} · {f.data_coverage ?? 0}%</td>
                      <td className="py-2 px-2 text-right tabular-nums" style={{ color: 'var(--text-secondary)' }}>{f.return_1y_pct != null ? `${Number(f.return_1y_pct).toFixed(1)}%` : '—'}</td>
                      <td className="py-2 px-2 text-right tabular-nums" style={{ color: 'var(--text-secondary)' }}>{f.return_3y_pct != null ? `${Number(f.return_3y_pct).toFixed(1)}%` : '—'}</td>
                      <td className="py-2 px-2 text-right tabular-nums" style={{ color: 'var(--text-secondary)' }}>{f.return_5y_pct != null ? `${Number(f.return_5y_pct).toFixed(1)}%` : '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}

      {/* ── Transparent methodology ── */}
      {methodology && (
        <section className="rounded-2xl border p-6 shadow-sm space-y-4"
          style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
          <h2 className="text-lg font-semibold" style={{ color: 'var(--text-primary)' }}>📖 How the engine works (in full)</h2>
          <p className="text-sm" style={{ color: 'var(--text-secondary)' }}>{methodology.summary}</p>

          <div>
            <h3 className="text-sm font-semibold mb-2" style={{ color: 'var(--text-primary)' }}>The six dimensions</h3>
            <div className="grid gap-2 sm:grid-cols-2">
              {methodology.dimensions.map((d) => (
                <div key={d.key} className="rounded-lg border p-3" style={{ borderColor: 'var(--border-primary)' }}>
                  <p className="text-sm font-medium" style={{ color: 'var(--text-primary)' }}>{d.label}</p>
                  <p className="text-xs mt-0.5" style={{ color: 'var(--text-secondary)' }}>{d.description}</p>
                </div>
              ))}
            </div>
          </div>

          <div>
            <h3 className="text-sm font-semibold mb-1" style={{ color: 'var(--text-primary)' }}>Raw score-band thresholds (/10)</h3>
            <div className="flex flex-wrap gap-2">
              {methodology.verdict_thresholds.map((v) => (
                <span key={v.verdict} className="rounded-full px-3 py-1 text-xs font-semibold text-white" style={{ backgroundColor: verdictColor(v.verdict) }}>
                  {scoreBandLabel(v.verdict)} ≥ {(v.min_composite / 10).toFixed(1)}
                </span>
              ))}
            </div>
            {methodology.ranking_rules?.strongest_band && (
              <p className="mt-2 text-xs" style={{ color: 'var(--text-secondary)' }}>
                The highest score band is shown only when peer rank, data confidence, peer count, and warning checks also pass.
              </p>
            )}
          </div>

          <div>
            <h3 className="text-sm font-semibold mb-1" style={{ color: 'var(--text-primary)' }}>Default weights by category</h3>
            <div className="overflow-x-auto">
              <table className="w-full text-xs">
                <thead>
                  <tr style={{ color: 'var(--text-secondary)' }} className="text-left">
                    <th className="py-1 pr-2">Profile</th>
                    {DIMS.map((d) => <th key={d} className="py-1 px-1 text-right">{DIM_LABEL[d].split(' ')[0]}</th>)}
                  </tr>
                </thead>
                <tbody>
                  {Object.entries(methodology.default_weight_profiles).map(([name, w]) => (
                    <tr key={name} style={{ borderTop: '1px solid var(--border-primary)' }}>
                      <td className="py-1 pr-2" style={{ color: 'var(--text-primary)' }}>{prettyCat(name)}</td>
                      {DIMS.map((d) => <td key={d} className="py-1 px-1 text-right tabular-nums" style={{ color: 'var(--text-secondary)' }}>{Math.round(w[d] * 100)}%</td>)}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          <ul className="list-disc pl-5 text-xs space-y-1" style={{ color: 'var(--text-secondary)' }}>
            {methodology.notes.map((n, i) => <li key={i}>{n}</li>)}
          </ul>
        </section>
      )}

      <SEBIDisclaimer />
    </div>
  )
}
