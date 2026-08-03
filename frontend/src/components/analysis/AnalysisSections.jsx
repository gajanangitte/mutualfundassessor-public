import { useState } from 'react'
import FundLink from '../FundLink'
import JargonTip from '../JargonTip'
import SEO from '../SEO'
import { formatINR, GOAL_LABELS } from './analysisUtils'

export function GaugeScore({ score }) {
 const pct = ((score ?? 0) / 10) * 100
 const color = score < 4 ? '#ef4444' : score <= 7 ? '#f59e0b' : '#10b981'
 const label = score >= 8 ? 'Excellent' : score >= 7 ? 'Good' : score >= 5 ? 'Average' : score >= 3 ? 'Below Average' : 'Poor'
 const emoji = score >= 8 ? '🟢' : score >= 7 ? '✅' : score >= 5 ? '🟡' : score >= 3 ? '🟠' : '🔴'
 return (
 <div className="rounded-2xl border p-6 shadow-md flex flex-col items-center gap-3 relative overflow-hidden" style={{ borderColor: 'var(--border-primary)', background: 'linear-gradient(to bottom right, var(--card-bg), var(--card-bg))' }}>
 <div className="absolute -top-4 -right-4 text-7xl opacity-5 select-none">📊</div>
 <div className="relative h-44 w-44">
 <svg viewBox="0 0 120 80" className="w-full">
 <path d="M10 70 A50 50 0 0 1 110 70" fill="none" stroke="currentColor" strokeWidth="10" strokeLinecap="round" className="text-gray-200" />
 <path d="M10 70 A50 50 0 0 1 110 70" fill="none" stroke={color} strokeWidth="10" strokeLinecap="round"
 strokeDasharray={`${pct * 1.57} 157`} />
 <text x="60" y="60" textAnchor="middle" className="font-black" fill={color} fontSize="26">{score ?? '—'}</text>
 <text x="60" y="76" textAnchor="middle" fill="currentColor" fontSize="9" className="font-semibold" style={{ color: 'var(--text-secondary)' }}>out of 10</text>
 </svg>
 </div>
 <div className="flex items-center gap-2">
 <span className="text-xl">{emoji}</span>
 <span className="text-lg font-bold" style={{ color }}>{label}</span>
 </div>
 <p className="text-sm text-center max-w-xs" style={{ color: 'var(--text-secondary)' }}>
 Measures how well your portfolio is spread across different funds, sectors, and market cap segments.
 </p>
 </div>
 )
}

export function OverlapTable({ overlaps, mlSimilarity }) {
 // If no stock-level overlaps, try to show ML-based similarity as overlap proxy
 if (!overlaps?.length && mlSimilarity?.length > 0) {
 const highSim = mlSimilarity.filter(s => (s.cosine_similarity ?? 0) > 0.6)
 if (highSim.length > 0) {
 return (
 <div className="space-y-4">
 <div className="rounded-xl border px-4 py-3 flex items-start gap-2" style={{ backgroundColor: 'rgba(59,130,246,0.1)', borderColor: 'rgba(59,130,246,0.25)' }}>
 <span className="text-lg shrink-0 mt-0.5">📊</span>
 <p className="text-sm" style={{ color: '#1d4ed8' }}>
 <span className="font-bold">Using ML-based return correlation</span> as overlap proxy — stock-level holdings data is unavailable for these funds.
 Funds with high similarity (&gt;60%) behave very similarly and may be redundant.
 </p>
 </div>
 <div className="overflow-x-auto rounded-xl border shadow-sm" style={{ borderColor: 'var(--border-primary)' }}>
 <table className="w-full text-left text-sm">
 <thead><tr className="text-sm font-semibold" style={{ backgroundColor: 'var(--card-bg-hover)', color: 'var(--text-secondary)' }}>
 <th className="py-3 px-4">Fund A</th><th className="py-3 px-4">Fund B</th><th className="py-3 px-4 text-center"><span title="Cosine similarity of daily return patterns — 100% = identical behavior, 0% = completely different">Similarity</span></th><th className="py-3 px-4 text-center"><span title="How closely two funds move together — 100% = move in lockstep, 0% = no relation">Correlation</span></th><th className="py-3 px-4 text-center">Status</th>
 </tr></thead>
 <tbody>
 {highSim.map((s, i) => {
 const sim = ((s.cosine_similarity ?? 0) * 100).toFixed(0)
 const corr = ((s.correlation ?? 0) * 100).toFixed(0)
 return (
 <tr key={i} className="border-t transition-colors" style={{ borderColor: 'var(--border-primary)', ...(sim > 85 ? { backgroundColor: 'var(--page-bg)' } : {}) }}>
 <td className="py-3 px-4">
 <span className="font-bold text-sm" style={{ color: 'var(--text-primary)' }} title={s.fund_a}>{s.fund_a}</span>
 </td>
 <td className="py-3 px-4">
 <span className="font-bold text-sm" style={{ color: 'var(--text-primary)' }} title={s.fund_b}>{s.fund_b}</span>
 </td>
 <td className="py-3 px-4 text-center">
 <span className="rounded-full px-3 py-1 text-sm font-bold border" style={sim > 85 ? { color: '#b91c1c', backgroundColor: 'rgba(220,38,38,0.1)', borderColor: 'rgba(220,38,38,0.25)' } : sim > 60 ? { color: '#92400e', backgroundColor: 'rgba(245,158,11,0.1)', borderColor: 'rgba(245,158,11,0.25)' } : { color: '#15803d', backgroundColor: 'rgba(22,163,74,0.1)', borderColor: 'rgba(22,163,74,0.25)' }}>{sim}%</span>
 </td>
 <td className="py-3 px-4 text-center">
 <span className="text-sm font-semibold" style={{ color: 'var(--text-secondary)' }}>{corr}%</span>
 </td>
 <td className="py-3 px-4 text-center">
 {s.is_redundant && <span className="rounded-full border px-3 py-1 text-xs font-bold" style={{ color: '#b91c1c', backgroundColor: 'rgba(220,38,38,0.1)', borderColor: 'rgba(220,38,38,0.25)' }} title="These two funds behave almost identically — holding both adds fees without improving diversification. Consider keeping only the better performer.">⚠️ Redundant</span>}
 {!s.is_redundant && sim > 60 && <span className="rounded-full border px-3 py-1 text-xs font-bold" style={{ color: '#92400e', backgroundColor: 'rgba(245,158,11,0.1)', borderColor: 'rgba(245,158,11,0.25)' }} title="These funds share similar return patterns. Not necessarily redundant, but worth reviewing whether both add unique value to your portfolio.">🟡 Similar</span>}
 </td>
 </tr>
 )
 })}
 </tbody>
 </table>
 </div>
 </div>
 )
 }
 }
 if (!overlaps?.length) return (
 <div className="rounded-2xl border p-6 text-center" style={{ backgroundColor: 'rgba(22,163,74,0.1)', borderColor: 'rgba(22,163,74,0.25)' }}>
 <span className="text-3xl mb-2 block">✅</span>
 <p className="text-base font-bold" style={{ color: '#15803d' }}>No Overlapping Stocks Detected</p>
 <p className="text-sm mt-1 max-w-md mx-auto" style={{ color: '#15803d' }}>Your funds don't share common stocks, or detailed holdings data isn't available for these funds. This is generally a good sign for diversification!</p>
 </div>
 )
 // Filter out negligible overlaps (<1% combined weight)
 const significantOverlaps = overlaps.filter(o => (o.combined_weight ?? 0) >= 1)
 const hiddenCount = overlaps.length - significantOverlaps.length
 if (!significantOverlaps.length) return (
 <div className="rounded-2xl border p-6 text-center" style={{ backgroundColor: 'rgba(22,163,74,0.1)', borderColor: 'rgba(22,163,74,0.25)' }}>
 <span className="text-3xl mb-2 block">✅</span>
 <p className="text-base font-bold" style={{ color: '#15803d' }}>No Significant Overlaps</p>
 <p className="text-sm mt-1 max-w-md mx-auto" style={{ color: '#15803d' }}>{overlaps.length} overlapping stocks found, but all have &lt;1% portfolio weight — negligible impact on diversification.</p>
 </div>
 )
 return (
 <div className="space-y-3">
 <div className="overflow-x-auto rounded-xl border shadow-sm" style={{ borderColor: 'var(--border-primary)' }}>
 <table className="w-full text-left text-sm">
 <thead><tr className="text-sm font-semibold" style={{ backgroundColor: 'var(--card-bg-hover)', color: 'var(--text-secondary)' }}>
 <th className="py-3 px-4">Stock</th><th className="py-3 px-4"><span title="Funds that hold this stock, with the stock's weight inside each fund shown as a %">Funds & Weight in Fund</span></th><th className="py-3 px-4 text-center" title="The stock's effective weight in your overall portfolio, combining all funds that hold it">Combined Portfolio Weight</th><th className="py-3 px-4" />
 </tr></thead>
 <tbody>
 {significantOverlaps.map((o, i) => (
 <tr key={i} className="border-t transition-colors" style={{ borderColor: 'var(--border-primary)', ...((o.combined_weight ?? 0) > 8 ? { backgroundColor: 'var(--page-bg)' } : {}) }}>
 <td className="py-3 px-4 font-bold" style={{ color: 'var(--text-primary)' }}>{o.stock}</td>
 <td className="py-3 px-4">
 {o.fund_weights?.length ? (
 <div className="space-y-1">
 {o.fund_weights.map((fw, j) => (
 <div key={j} className="flex items-center gap-2">
 <span className="text-sm font-semibold" style={{ color: 'var(--text-primary)' }}>{fw.fund?.split(' - ')[0]?.substring(0, 35)}</span>
 <span className="text-xs font-bold rounded-full px-2 py-0.5" style={{ color: '#4f46e5', backgroundColor: 'rgba(99,102,241,0.12)' }} title="This stock makes up this % of the fund's portfolio">{fw.weight}%</span>
 </div>
 ))}
 </div>
 ) : (
 <span className="text-sm font-semibold" style={{ color: 'var(--text-primary)' }}>{Array.isArray(o.funds) ? o.funds.join(', ') : o.funds}</span>
 )}
 </td>
 <td className="py-3 px-4 text-center">
 <span className="rounded-full px-3 py-1 text-sm font-bold border" style={(o.combined_weight ?? 0) > 8 ? { color: '#b91c1c', backgroundColor: 'rgba(220,38,38,0.1)', borderColor: 'rgba(220,38,38,0.25)' } : (o.combined_weight ?? 0) > 4 ? { color: '#92400e', backgroundColor: 'rgba(245,158,11,0.1)', borderColor: 'rgba(245,158,11,0.25)' } : { color: '#15803d', backgroundColor: 'rgba(22,163,74,0.1)', borderColor: 'rgba(22,163,74,0.25)' }}>
 {(o.combined_weight ?? 0).toFixed(2)}%
 </span>
 </td>
 <td className="py-2">{o.combined_weight > 8 && <span className="rounded px-2 py-0.5 text-xs font-semibold" style={{ color: '#b91c1c', backgroundColor: 'rgba(220,38,38,0.1)' }}>High Overlap</span>}</td>
 </tr>
 ))}
 </tbody>
 </table>
 </div>
 {hiddenCount > 0 && (
 <p className="text-xs italic" style={{ color: 'var(--text-secondary)' }}>ℹ️ {hiddenCount} minor overlap{hiddenCount > 1 ? 's' : ''} hidden (each &lt;1% portfolio weight — negligible impact).</p>
 )}
 <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>
 💡 Portfolio Weight = stock's weight in each fund × fund's share of your total investment.
 </p>
 </div>
 )
}

export function GoalCards({ goals }) {
 if (!goals?.length) return <p style={{ color: 'var(--text-secondary)' }}>No goals configured. Add goals in your Profile to see alignment.</p>
 return (
 <div className="grid gap-5 sm:grid-cols-2">
 {goals.map((g, i) => {
 const goalKey = g.goal_type ?? g.goal ?? g.name ?? ''
 const meta = GOAL_LABELS[goalKey] || { label: goalKey.replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase()), icon: '🎯', bg: '', border: '' }
 const target = g.target_amount ?? g.target ?? 0
 const projected = g.projected_value ?? g.projected ?? 0
 const gap = g.gap_amount ?? g.gap ?? 0
 const score = g.alignment_score ?? g.score ?? 0
 const timeline = g.timeline_years
 const currentAlloc = g.current_allocation ?? 0
 const recSip = g.recommended_monthly_sip ?? 0
 const suitableTypes = g.suitable_fund_types ?? []
 const gapPct = g.gap_pct ?? 0
 const progressPct = target > 0 ? Math.min(100, Math.round((projected / target) * 100)) : 0
 const isOnTrack = gap <= 0

 const scoreColorStyle = score >= 7 ? { color: '#15803d' } : score >= 4 ? { color: '#92400e' } : { color: '#b91c1c' }
 const scoreBgStyle = score >= 7 ? { backgroundColor: 'rgba(22,163,74,0.1)', borderColor: 'rgba(22,163,74,0.25)' } : score >= 4 ? { backgroundColor: 'rgba(245,158,11,0.1)', borderColor: 'rgba(245,158,11,0.25)' } : { backgroundColor: 'rgba(220,38,38,0.1)', borderColor: 'rgba(220,38,38,0.25)' }
 const progressColor = isOnTrack ? 'bg-green-500' : progressPct >= 50 ? 'bg-amber-500' : 'bg-red-500'
 const scoreEmoji = score >= 8 ? '🟢' : score >= 6 ? '🟡' : score >= 4 ? '🟠' : '🔴'

 return (
 <div key={i} className="rounded-xl border shadow-sm overflow-hidden" style={{ borderColor: 'var(--border-primary)', backgroundColor: 'var(--card-bg)' }}>
 {/* Header */}
 <div className={`flex items-center justify-between px-5 py-3.5 ${meta.bg} border-b ${meta.border}`}>
 <div className="flex items-center gap-2.5">
 <span className="text-2xl">{meta.icon}</span>
 <div>
 <h4 className="font-bold" style={{ color: 'var(--text-primary)' }}>{meta.label}</h4>
 {timeline && <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>{timeline} year{timeline !== 1 ? 's' : ''} horizon</p>}
 </div>
 </div>
 <div className="flex items-center gap-1.5 rounded-lg border px-3 py-1.5" style={scoreBgStyle}>
 <span className="text-sm">{scoreEmoji}</span>
 <span className="text-lg font-extrabold" style={scoreColorStyle}>{score}</span>
 <span className="text-xs" style={{ color: 'var(--text-secondary)' }}>/10</span>
 </div>
 </div>

 <div className="px-5 py-4 space-y-4">
 {/* Progress bar with labels on ends */}
 <div>
 <div className="flex items-end justify-between mb-2">
 <div>
 <p className="text-xs uppercase tracking-wide" style={{ color: 'var(--text-secondary)' }}>Projected</p>
 <p className="text-base font-bold" style={{ color: isOnTrack ? '#15803d' : 'var(--text-primary)' }}>{formatINR(projected)}</p>
 </div>
 <div className="text-right">
 <p className="text-xs uppercase tracking-wide" style={{ color: 'var(--text-secondary)' }}>Target</p>
 <p className="text-base font-bold" style={{ color: 'var(--text-primary)' }}>{target > 0 ? formatINR(target) : 'Not set'}</p>
 </div>
 </div>
 <div className="relative h-3 w-full rounded-full overflow-hidden" style={{ backgroundColor: 'var(--card-bg)' }}>
 <div className={`h-full rounded-full ${progressColor} transition-all duration-700 ease-out`}
 style={{ width: `${progressPct}%` }} />
 </div>
 <div className="flex items-center justify-between mt-1">
 <span className="text-xs" style={{ color: 'var(--text-secondary)' }}>Currently invested: {formatINR(currentAlloc)}</span>
 <span className="text-sm font-bold" style={isOnTrack ? { color: '#15803d' } : progressPct >= 50 ? { color: '#92400e' } : { color: '#b91c1c' }}>{progressPct}%</span>
 </div>
 </div>

 {/* Gap / surplus banner */}
 {target > 0 && (
 <div className="rounded-lg px-4 py-3 border" style={isOnTrack ? { backgroundColor: 'rgba(22,163,74,0.1)', borderColor: 'rgba(22,163,74,0.25)' } : { backgroundColor: 'rgba(220,38,38,0.1)', borderColor: 'rgba(220,38,38,0.25)' }}>
 {isOnTrack ? (
 <div className="flex items-start gap-2">
 <span className="text-lg">🎉</span>
 <div>
 <p className="font-semibold text-sm" style={{ color: '#15803d' }}>On Track!</p>
 <p className="text-sm mt-0.5" style={{ color: '#15803d' }}>Projected to exceed target by <span className="font-bold">{formatINR(Math.abs(gap))}</span></p>
 </div>
 </div>
 ) : (
 <div className="flex items-start gap-2">
 <span className="text-lg">📉</span>
 <div>
 <p className="font-semibold text-sm" style={{ color: '#b91c1c' }}>Shortfall Detected</p>
 <p className="text-xs mt-0.5" style={{ color: '#b91c1c' }}>
 You're <span className="font-bold">{formatINR(gap)}</span> short of your target
 <span className="ml-1" style={{ color: '#b91c1c' }}>({gapPct.toFixed(1)}% gap)</span>
 </p>
 </div>
 </div>
 )}
 </div>
 )}

 {/* Recommended SIP — enhanced card */}
 {recSip > 0 && !isOnTrack && (
 <div className="rounded-lg border px-4 py-3" style={{ backgroundColor: 'rgba(99,102,241,0.12)', borderColor: 'rgba(99,102,241,0.3)' }}>
 <div className="flex items-start gap-2">
 <span className="text-lg">💡</span>
 <div className="flex-1">
 <p className="text-sm font-semibold uppercase tracking-wide" style={{ color: '#4f46e5' }}>Recommended Monthly <JargonTip term="sip" inline>SIP</JargonTip></p>
 <p className="text-lg font-extrabold mt-0.5" style={{ color: '#4f46e5' }}>{formatINR(recSip)}<span className="text-xs font-normal" style={{ color: '#4f46e5' }}>/month</span></p>
 {suitableTypes.length > 0 && (
 <div className="flex flex-wrap gap-1 mt-2">
 {suitableTypes.map((t, j) => (
 <span key={j} className="rounded-full px-2 py-0.5 text-xs font-medium" style={{ color: '#4f46e5', backgroundColor: 'rgba(99,102,241,0.12)' }}>{t}</span>
 ))}
 </div>
 )}
 </div>
 </div>
 </div>
 )}

 {/* Suggestions — styled as action items */}
 {g.suggestions?.length > 0 && (
 <div className="border-t border-gray-100 pt-3">
 <p className="text-sm font-bold uppercase tracking-wider mb-2" style={{ color: 'var(--text-secondary)' }}>Action Items</p>
 <div className="space-y-1.5">
 {g.suggestions.map((s, j) => {
 const isWarning = s.includes('exceeds') || s.includes('shortfall') || s.includes('revising')
 const isPositive = s.includes('on track') || s.includes('exceed') || s.includes('surplus')
 const icon = isWarning ? '⚠️' : isPositive ? '✅' : '→'
 const textColorStyle = isWarning ? { color: '#92400e' } : isPositive ? { color: '#15803d' } : null
 return (
 <div key={j} className="flex items-start gap-2 rounded-md px-2 py-1.5 text-xs leading-relaxed" style={isWarning ? { backgroundColor: 'rgba(245,158,11,0.1)' } : isPositive ? { backgroundColor: 'rgba(22,163,74,0.1)' } : { backgroundColor: 'var(--page-bg)' }}>
 <span className="shrink-0 mt-0.5 text-xs">{icon}</span>
 <span style={textColorStyle || { color: 'var(--text-secondary)' }}>{s}</span>
 </div>
 )
 })}
 </div>
 </div>
 )}
 </div>
 </div>
 )
 })}
 </div>
 )
}

export function FundAssessments({ assessments }) {
 const [expanded, setExpanded] = useState({})
 if (!assessments?.length) return null
 const toggle = (i) => setExpanded((p) => ({ ...p, [i]: !p[i] }))
 const expandedCount = Object.values(expanded).filter(Boolean).length
 const expandAll = () => {
 const allExpanded = {}
 assessments.forEach((_, i) => { allExpanded[i] = true })
 setExpanded(allExpanded)
 }
 const collapseAll = () => setExpanded({})

 return (
 <div className="space-y-3">
 {/* Instructional header */}
 <div className="flex items-center justify-between">
 <p className="text-xs flex items-center gap-1.5" style={{ color: 'var(--text-secondary)' }}>
 <span className="inline-flex items-center justify-center w-4 h-4 rounded-full text-[9px] font-bold" style={{ color: '#4f46e5', backgroundColor: 'rgba(99,102,241,0.12)' }}>{assessments.length}</span>
 funds assessed — click any fund to expand its detailed analysis
 </p>
 <div className="flex gap-2">
 <button onClick={expandAll} className="text-sm font-medium transition-colors" style={{ color: '#4f46e5' }}>
 Expand All
 </button>
 {expandedCount > 0 && (
 <button onClick={collapseAll} className="text-sm font-medium transition-colors" style={{ color: 'var(--text-secondary)' }}>
 Collapse All
 </button>
 )}
 </div>
 </div>

 {assessments.map((f, i) => {
 const isOpen = expanded[i]
 const score = f.overall_score ?? f.score
 const scoreColorStyle = score >= 7 ? { color: '#15803d', backgroundColor: 'rgba(22,163,74,0.1)', borderColor: 'rgba(22,163,74,0.25)' } : score >= 4 ? { color: '#a16207', backgroundColor: 'rgba(234,179,8,0.1)', borderColor: 'rgba(234,179,8,0.25)' } : { color: '#b91c1c', backgroundColor: 'rgba(220,38,38,0.1)', borderColor: 'rgba(220,38,38,0.25)' }
 const riskColorStyle = f.risk_rating === 'Low' ? { color: '#15803d' } : f.risk_rating === 'Medium' ? { color: '#92400e' } : f.risk_rating === 'High' ? { color: '#c2410c' } : { color: '#b91c1c' }

 return (
 <div key={i} className={`rounded-xl border shadow-sm overflow-hidden transition-all ${isOpen ? 'ring-1' : ''}`} style={{ backgroundColor: 'var(--card-bg)', borderColor: isOpen ? 'rgba(99,102,241,0.3)' : 'var(--border-primary)', ...(isOpen ? { '--tw-ring-color': 'rgba(99,102,241,0.12)' } : {}) }}>
 <button onClick={() => toggle(i)} className="flex w-full items-center justify-between p-4 text-left group">
 <div className="flex items-center gap-3 min-w-0">
 <span className={`shrink-0 flex items-center justify-center w-7 h-7 rounded-lg text-xs font-bold transition-transform duration-200 ${isOpen ? 'rotate-180' : ''}`} style={isOpen ? { backgroundColor: 'rgba(99,102,241,0.12)', color: '#4f46e5' } : { backgroundColor: 'var(--card-bg)', color: 'var(--text-secondary)' }}>
 ▼
 </span>
 <div className="min-w-0">
 <span className="font-semibold" style={{ color: 'var(--text-primary)' }}><FundLink name={f.scheme_name ?? f.fund_name ?? f.name} schemeCode={f.scheme_code} /></span>
 <div className="flex items-center gap-2 mt-0.5">
 {f.risk_rating && <span className="text-xs font-medium" style={riskColorStyle}>{f.risk_rating} Risk</span>}
 {f.recommendation && <span className="text-xs truncate max-w-[200px]" style={{ color: 'var(--text-secondary)' }}>{f.recommendation}</span>}
 </div>
 </div>
 </div>
 <div className="flex items-center gap-2 shrink-0">
 {score != null && (
 <span className="rounded-lg border px-2.5 py-1 text-xs font-bold" style={scoreColorStyle}>
 {score}/10
 </span>
 )}
 </div>
 </button>
 {isOpen && (
 <div className="border-t px-5 pb-5 pt-4 text-sm space-y-3" style={{ borderColor: 'var(--border-primary)', backgroundColor: 'var(--page-bg)' }}>
 {/* Returns & Risk Metrics — always available from detailed_analysis */}
 {f.detailed_analysis && (
 <div className="grid gap-3 sm:grid-cols-2">
 {/* Returns */}
 {f.detailed_analysis.returns && (
 <div className="rounded-xl border p-4" style={{ backgroundColor: 'rgba(99,102,241,0.12)', borderColor: 'rgba(99,102,241,0.3)' }}>
 <p className="text-sm font-bold mb-2" style={{ color: '#4f46e5' }}>📈 Returns</p>
 <div className="grid grid-cols-3 gap-2">
 {[
 ['1Y', f.detailed_analysis.returns.return_1y],
 ['3Y', f.detailed_analysis.returns.return_3y ?? f.detailed_analysis.returns.cagr_3y],
 ['5Y', f.detailed_analysis.returns.return_5y ?? f.detailed_analysis.returns.cagr_5y],
 ].map(([label, val]) => val != null && (
 <div key={label} className="rounded-lg px-3 py-2 text-center" style={{ backgroundColor: 'var(--card-bg)' }}>
 <p className="text-xs font-semibold" style={{ color: 'var(--text-secondary)' }}>{label}</p>
 <p className="text-base font-black" style={{ color: val >= 0 ? '#15803d' : '#b91c1c' }}>
 {val >= 0 ? '+' : ''}{typeof val === 'number' ? val.toFixed(1) : val}%
 </p>
 </div>
 ))}
 </div>
 </div>
 )}
 {/* Risk Metrics */}
 {f.detailed_analysis.risk_metrics && (
 <div className="rounded-xl border p-4" style={{ backgroundColor: 'rgba(245,158,11,0.1)', borderColor: 'rgba(245,158,11,0.25)' }}>
 <p className="text-sm font-bold mb-2" style={{ color: '#92400e' }}>⚖️ Risk Metrics</p>
 <div className="space-y-1.5">
 {[
 ['standard deviation', 'Std Deviation', f.detailed_analysis.risk_metrics.std_deviation, '%'],
 ['sharpe ratio', 'Sharpe Ratio', f.detailed_analysis.risk_metrics.sharpe_ratio, ''],
 ['sortino ratio', 'Sortino Ratio', f.detailed_analysis.risk_metrics.sortino_ratio, ''],
 ['max drawdown', 'Max Drawdown', f.detailed_analysis.risk_metrics.max_drawdown, '%'],
 ['beta', 'Beta', f.detailed_analysis.risk_metrics.beta, ''],
 ].filter(([, , val]) => val != null).map(([jargonKey, label, val, unit]) => (
 <div key={label} className="flex items-center justify-between rounded-lg px-3 py-1.5" style={{ backgroundColor: 'var(--card-bg)' }}>
 <span className="text-xs font-semibold" style={{ color: 'var(--text-secondary)' }}><JargonTip term={jargonKey}>{label}</JargonTip></span>
 <span className="text-sm font-bold" style={{ color: 'var(--text-primary)' }}>{typeof val === 'number' ? val.toFixed(2) : val}{unit}</span>
 </div>
 ))}
 </div>
 {/* Advanced Risk Metrics — collapsible */}
 {(f.detailed_analysis.risk_metrics.var_95 != null || f.detailed_analysis.risk_metrics.cvar_95 != null || f.detailed_analysis.risk_metrics.calmar_ratio != null) && (
 <details className="mt-2">
 <summary className="cursor-pointer text-xs font-semibold" style={{ color: '#92400e' }}>▶ Advanced Risk Metrics</summary>
 <div className="mt-2 space-y-1.5">
 {[
 ['VaR (95%)', f.detailed_analysis.risk_metrics.var_95, '%', 'Maximum expected daily loss with 95% confidence'],
 ['VaR (99%)', f.detailed_analysis.risk_metrics.var_99, '%', 'Maximum expected daily loss with 99% confidence'],
 ['CVaR (95%)', f.detailed_analysis.risk_metrics.cvar_95, '%', 'Expected loss when VaR is breached (tail risk)'],
 ['CVaR (99%)', f.detailed_analysis.risk_metrics.cvar_99, '%', 'Expected loss in worst 1% of scenarios'],
 ['Calmar Ratio', f.detailed_analysis.risk_metrics.calmar_ratio, '', 'Return divided by max drawdown — higher is better'],
 ['Omega Ratio', f.detailed_analysis.risk_metrics.omega_ratio, '', 'Ratio of gains to losses — above 1.0 is good'],
 ['Ulcer Index', f.detailed_analysis.risk_metrics.ulcer_index, '', 'Measures drawdown duration and depth — lower is better'],
 ['Tail Risk', f.detailed_analysis.risk_metrics.tail_risk_ratio, '', 'How fat the tails are — higher means more extreme events'],
 ].filter(([, val]) => val != null).map(([label, val, unit, tip]) => (
 <div key={label} className="flex items-center justify-between rounded-lg px-3 py-1.5" style={{ backgroundColor: 'var(--card-bg)' }} title={tip}>
 <span className="text-xs font-semibold" style={{ color: 'var(--text-secondary)' }}>{label}</span>
 <span className="text-sm font-bold" style={{ color: 'var(--text-primary)' }}>{typeof val === 'number' ? val.toFixed(2) : val}{unit}</span>
 </div>
 ))}
 </div>
 </details>
 )}
 </div>
 )}
 </div>
 )}

 {f.future_outlook && (
 <div className="rounded-lg border px-4 py-3" style={{ backgroundColor: 'rgba(59,130,246,0.1)', borderColor: 'rgba(59,130,246,0.25)' }}>
 <p className="text-sm" style={{ color: '#1d4ed8' }}><span className="font-bold">📈 Outlook:</span> {f.future_outlook}</p>
 </div>
 )}
 {(f.pros?.length > 0 || f.cons?.length > 0) && (
 <div className="grid gap-3 sm:grid-cols-2">
 {f.pros?.length > 0 && (
 <div className="rounded-xl border p-4" style={{ backgroundColor: 'rgba(22,163,74,0.1)', borderColor: 'rgba(22,163,74,0.25)' }}>
 <p className="text-sm font-bold mb-2" style={{ color: '#15803d' }}>✅ Strengths</p>
 <ul className="space-y-1.5">
 {f.pros.map((p, j) => <li key={j} className="text-sm flex items-start gap-2" style={{ color: '#15803d' }}><span className="shrink-0 mt-0.5" style={{ color: '#15803d' }}>•</span>{p}</li>)}
 </ul>
 </div>
 )}
 {f.cons?.length > 0 && (
 <div className="rounded-xl border p-4" style={{ backgroundColor: 'rgba(220,38,38,0.1)', borderColor: 'rgba(220,38,38,0.25)' }}>
 <p className="text-sm font-bold mb-2" style={{ color: '#b91c1c' }}>⚠️ Concerns</p>
 <ul className="space-y-1.5">
 {f.cons.map((c, j) => <li key={j} className="text-sm flex items-start gap-2" style={{ color: '#b91c1c' }}><span className="shrink-0 mt-0.5" style={{ color: '#b91c1c' }}>•</span>{c}</li>)}
 </ul>
 </div>
 )}
 </div>
 )}
 {(f.manager_verdict || f.cost_verdict) && (
 <div className="grid gap-3 sm:grid-cols-2">
 {f.manager_verdict && (
 <div className="rounded-xl border p-4" style={{ backgroundColor: 'rgba(147,51,234,0.1)', borderColor: 'rgba(147,51,234,0.25)' }}>
 <p className="text-sm" style={{ color: '#7e22ce' }}><span className="font-bold">👤 Manager:</span> {f.manager_verdict}</p>
 </div>
 )}
 {f.cost_verdict && (
 <div className="rounded-xl border p-4" style={{ backgroundColor: 'rgba(20,184,166,0.1)', borderColor: 'rgba(20,184,166,0.25)' }}>
 <p className="text-sm" style={{ color: '#0f766e' }}><span className="font-bold">💰 Cost:</span> {f.cost_verdict}</p>
 </div>
 )}
 </div>
 )}
 {f.recommendation && (
 <div className="rounded-xl border px-4 py-3" style={{ backgroundColor: 'rgba(99,102,241,0.12)', borderColor: 'rgba(99,102,241,0.3)' }}>
 <p className="text-sm" style={{ color: '#4f46e5' }}><span className="font-bold">💡 Recommendation:</span> {f.recommendation}</p>
 </div>
 )}
 {/* Fallback when no data at all */}
 {!f.future_outlook && !f.pros?.length && !f.cons?.length && !f.manager_verdict && !f.cost_verdict && !f.detailed_analysis && (
 <div className="rounded-xl border px-4 py-3 text-center" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
 <p className="text-sm" style={{ color: 'var(--text-secondary)' }}>📊 Detailed AI assessment not available. Run analysis again or check API key configuration.</p>
 </div>
 )}
 </div>
 )}
 </div>
 )
 })}
 </div>
 )
}

export function CorrelationSection({ correlation }) {
 if (!correlation) return null
 const { high_correlation_pairs, low_correlation_pairs, assessment } = correlation

 // Only show pairs with meaningful correlation (>50% high or <30% low diversifiers)
 const significantHigh = (high_correlation_pairs ?? []).filter(p => (p.correlation ?? p.value ?? 0) > 0.5)
 const significantLow = (low_correlation_pairs ?? []).filter(p => (p.correlation ?? p.value ?? 0) < 0.3)

 // Sort high by correlation descending (worst first), cap at 5
 significantHigh.sort((a, b) => (b.correlation ?? b.value ?? 0) - (a.correlation ?? a.value ?? 0))
 const topHigh = significantHigh.slice(0, 5)
 const topLow = significantLow.slice(0, 3)

 return (
 <div className="space-y-4">
 <SEO path="/analysis" />
 {/* Beginner explainer */}
 <div className="rounded-lg border px-4 py-2.5" style={{ backgroundColor: 'rgba(59,130,246,0.1)', borderColor: 'rgba(59,130,246,0.25)' }}>
 <p className="text-xs leading-relaxed" style={{ color: '#1d4ed8' }}>
 <b>📖 What is correlation?</b> Correlation measures how similarly two funds move. <b>90%+ = they behave almost identically</b> — 
 holding both wastes money on fees without adding protection. <b>Below 30% = great diversifier</b> — when one fund drops, the other may hold steady.
 </p>
 </div>

 {/* High correlation warnings — only significant ones */}
 {topHigh.length > 0 ? (
 <div>
 <p className="text-sm font-bold mb-2" style={{ color: '#b91c1c' }}>⚠️ High Correlation Pairs — Consider Consolidating</p>
 <div className="grid gap-3 sm:grid-cols-2">
 {topHigh.map((p, i) => {
 const corr = ((p.correlation ?? p.value) * 100).toFixed(0)
 const severityStyle = corr >= 90 ? { borderColor: 'rgba(220,38,38,0.25)', backgroundColor: 'rgba(220,38,38,0.1)' } : corr >= 75 ? { borderColor: 'rgba(245,158,11,0.25)', backgroundColor: 'rgba(245,158,11,0.1)' } : { borderColor: 'rgba(234,179,8,0.25)', backgroundColor: 'rgba(234,179,8,0.1)' }
 const textColorStyle = corr >= 90 ? { color: '#b91c1c' } : corr >= 75 ? { color: '#92400e' } : { color: '#a16207' }
 return (
 <div key={i} className="rounded-xl border-2 p-3" style={severityStyle}>
 <div className="flex items-center justify-between mb-1.5">
 <span className={`rounded-full px-3 py-0.5 text-sm font-black ${corr >= 90 ? 'bg-red-600 text-white' : corr >= 75 ? 'bg-amber-500 text-white' : 'bg-yellow-500 text-white'}`}>
 {corr}%
 </span>
 <span className="text-xs font-bold" style={{ color: 'var(--text-secondary)' }}>{corr >= 90 ? '🔴 Very High' : corr >= 75 ? '🟠 High' : '🟡 Moderate'}</span>
 </div>
 <p className="text-sm font-bold leading-snug" style={textColorStyle}>
 {(p.fund1 ?? p.fund_a ?? '').split(' - ')[0]}
 </p>
 <p className="text-xs mb-1" style={textColorStyle}>↕ overlaps with</p>
 <p className="text-sm font-bold leading-snug" style={textColorStyle}>
 {(p.fund2 ?? p.fund_b ?? '').split(' - ')[0]}
 </p>
 {corr >= 75 && <p className="text-xs mt-2 italic" style={{ color: 'var(--text-secondary)' }}>💡 Consider selling one and moving proceeds to the better performer.</p>}
 </div>
 )
 })}
 </div>
 {significantHigh.length > 5 && (
 <p className="text-xs mt-2 italic" style={{ color: 'var(--text-secondary)' }}>+ {significantHigh.length - 5} more correlated pairs not shown.</p>
 )}
 </div>
 ) : (
 <div className="rounded-xl border px-4 py-3 text-center" style={{ backgroundColor: 'rgba(22,163,74,0.1)', borderColor: 'rgba(22,163,74,0.25)' }}>
 <p className="text-sm font-bold" style={{ color: '#15803d' }}>✅ No highly correlated fund pairs — good diversification!</p>
 </div>
 )}

 {/* Low correlation — great diversifiers */}
 {topLow.length > 0 && (
 <div>
 <p className="text-sm font-bold mb-2" style={{ color: '#15803d' }}>✅ Best Diversifiers (Low Correlation)</p>
 <div className="flex flex-wrap gap-2">
 {topLow.map((p, i) => (
 <div key={i} className="inline-flex items-center gap-2 rounded-lg border px-3 py-2" style={{ backgroundColor: 'rgba(22,163,74,0.1)', borderColor: 'rgba(22,163,74,0.25)' }}>
 <span className="rounded-full bg-green-600 text-white px-2 py-0.5 text-xs font-bold">{((p.correlation ?? p.value) * 100).toFixed(0)}%</span>
 <span className="text-xs font-semibold" style={{ color: '#15803d' }}>{(p.fund1 ?? p.fund_a ?? '').split(' - ')[0]}</span>
 <span className="text-xs" style={{ color: '#15803d' }}>+</span>
 <span className="text-xs font-semibold" style={{ color: '#15803d' }}>{(p.fund2 ?? p.fund_b ?? '').split(' - ')[0]}</span>
 </div>
 ))}
 </div>
 </div>
 )}

 {assessment && (
 <div className="rounded-xl border-2 px-5 py-4 flex items-start gap-3 shadow-sm" style={{ borderColor: 'rgba(220,38,38,0.25)', background: 'linear-gradient(to right, rgba(220,38,38,0.08), rgba(245,158,11,0.08))' }}>
 <span className="text-2xl shrink-0">🚨</span>
 <div>
 <p className="text-base font-extrabold leading-snug" style={{ color: '#b91c1c' }}>{assessment}</p>
 <p className="text-xs mt-1.5 font-medium" style={{ color: '#b91c1c' }}>Overlapping funds increase concentration risk without improving returns. Review the pairs above.</p>
 </div>
 </div>
 )}
 </div>
 )
}

export function EffectiveDiversification({ effective }) {
 if (!effective) return null
 const { actual_funds, effective_funds: eff, diversification_efficiency, assessment } = effective
 const isGood = diversification_efficiency >= 70
 const isMid = diversification_efficiency >= 50 && diversification_efficiency < 70
 const gradientBg = isGood ? 'from-emerald-500 to-teal-600' : isMid ? 'from-amber-400 to-orange-500' : 'from-red-500 to-rose-600'
 const barBg = isGood ? 'bg-emerald-300/40' : isMid ? 'bg-amber-300/40' : 'bg-red-300/40'
 const barFill = isGood ? 'bg-white' : isMid ? 'bg-white' : 'bg-white'
 const emoji = isGood ? '🎉' : isMid ? '🤔' : '⚠️'
 return (
 <div className={`rounded-2xl bg-gradient-to-br ${gradientBg} p-6 text-white shadow-lg`}>
 <div className="flex flex-wrap items-center gap-8">
 <div className="flex items-center gap-4">
 <div className="flex flex-col items-center">
 <span className="text-4xl font-extrabold drop-shadow">{actual_funds}</span>
 <span className="text-xs font-semibold text-white/80 uppercase tracking-wide">Funds Held</span>
 </div>
 <span className="text-3xl text-white/60 font-light">→</span>
 <div className="flex flex-col items-center">
 <span className="text-4xl font-extrabold drop-shadow">{typeof eff === 'number' ? eff.toFixed(1) : eff}</span>
 <span className="text-xs font-semibold text-white/80 uppercase tracking-wide">Truly Unique</span>
 </div>
 <span className="text-3xl ml-1">{emoji}</span>
 </div>
 <div className="flex-1 min-w-0 sm:min-w-[200px]">
 <div className="mb-2 flex items-center justify-between text-sm">
 <span className="font-semibold text-white/90 cursor-help" title="What % of your funds are truly unique? 100% = every fund adds value. 50% = half your funds are redundant.">Efficiency</span>
 <span className="text-2xl font-extrabold drop-shadow">{diversification_efficiency != null ? `${Number(diversification_efficiency).toFixed(0)}%` : '—'}</span>
 </div>
 <div className={`h-4 w-full rounded-full ${barBg}`}>
 <div className={`h-4 rounded-full ${barFill} transition-all duration-700 ease-out`} style={{ width: `${Math.min(diversification_efficiency ?? 0, 100)}%`, opacity: 0.9 }} />
 </div>
 </div>
 </div>
 {assessment && <p className="mt-4 text-sm font-medium text-white/85 leading-relaxed">{assessment}</p>}
 </div>
 )
}

export function RedundantFunds({ redundant }) {
 if (!redundant?.length) return null
 return (
 <div className="space-y-3">
 {redundant.map((r, i) => (
 <div key={i} className="rounded-xl border p-4 shadow-sm" style={{ backgroundColor: 'rgba(245,158,11,0.1)', borderColor: 'rgba(245,158,11,0.25)' }}>
 <div className="flex items-start gap-2">
 <span className="text-lg">⚠️</span>
 <div className="text-sm">
 <p className="font-semibold" style={{ color: '#92400e' }}>Consider removing <span style={{ color: '#b91c1c' }}>{r.fund_to_remove}</span></p>
 <p className="mt-1" style={{ color: '#92400e' }}><span className="underline decoration-dotted cursor-help" title="Correlation measures how closely two funds move together. 100% = identical behavior (truly redundant), 70%+ = very similar (likely redundant), below 50% = meaningfully different.">{((r.correlation ?? 0) * 100).toFixed(0)}% correlated</span> with <span className="font-semibold">{r.fund_to_keep}</span> which has better returns</p>
 {r.reason && <p className="mt-2" style={{ color: 'var(--text-secondary)' }}>{r.reason}</p>}
 </div>
 </div>
 </div>
 ))}
 </div>
 )
}

export function CostManagerInsights({ costAssessment, managerRisk }) {
 const hasCost = costAssessment && costAssessment !== 'AI analysis unavailable.' && costAssessment.length > 5
 const hasManager = managerRisk && managerRisk !== 'AI analysis unavailable.' && managerRisk.length > 5
 if (!hasCost && !hasManager) return (
 <div className="rounded-lg p-4 text-center" style={{ backgroundColor: 'var(--card-bg)' }}>
 <p className="text-sm" style={{ color: 'var(--text-secondary)' }}>Cost and manager insights are not available.</p>
 <p className="text-xs mt-1" style={{ color: 'var(--text-secondary)' }}>This requires expense ratio and fund manager data.</p>
 </div>
 )
 const hasManagerConcerns = hasManager && /concern|risk|caution|warning|⚠️|🔴|high|issue|concentration/i.test(managerRisk)
 return (
 <div className="grid gap-4 sm:grid-cols-2">
 {hasCost && (
 <div className="rounded-xl border p-5 shadow-sm" style={{ borderColor: 'var(--border-primary)', backgroundColor: 'var(--card-bg)' }}>
 <h4 className="mb-2 flex items-center gap-2 font-semibold" style={{ color: 'var(--text-primary)' }}>💰 Cost Assessment</h4>
 <div className="text-sm space-y-2" style={{ color: 'var(--text-secondary)' }}>
 {costAssessment.split('\n').filter(Boolean).map((p, i) => <p key={i}>{p}</p>)}
 </div>
 </div>
 )}
 {hasManager && (
 <div className="rounded-xl border p-5 shadow-sm" style={hasManagerConcerns ? { borderColor: 'rgba(245,158,11,0.25)', backgroundColor: 'rgba(245,158,11,0.1)' } : { borderColor: 'var(--border-primary)', backgroundColor: 'var(--card-bg)' }}>
 <h4 className="mb-2 flex items-center gap-2 font-semibold" style={{ color: 'var(--text-primary)' }}>{hasManagerConcerns ? '⚠️' : '👤'} Manager Risk</h4>
 <div className="text-sm space-y-2" style={hasManagerConcerns ? { color: '#92400e' } : { color: 'var(--text-secondary)' }}>
 {managerRisk.split('\n').filter(Boolean).map((p, i) => <p key={i}>{p}</p>)}
 </div>
 </div>
 )}
 </div>
 )
}

export function MarketIntelligence({ newsData, loading, onRefresh, newsCooldown }) {
 if (loading) return (
 <div className="flex items-center gap-3 p-4">
 <div className="h-5 w-5 animate-spin rounded-full border-2" style={{ borderColor: 'rgba(6,182,212,0.25)', borderTopColor: '#0e7490' }} />
 <span className="text-sm" style={{ color: '#0e7490' }}>Fetching market intelligence…</span>
 </div>
 )
 if (!newsData) return null

 const sentimentColorStyle = (score) => {
 if (score > 0.15) return { color: '#15803d', backgroundColor: 'rgba(22,163,74,0.1)', borderColor: 'rgba(22,163,74,0.25)' }
 if (score < -0.15) return { color: '#b91c1c', backgroundColor: 'rgba(220,38,38,0.1)', borderColor: 'rgba(220,38,38,0.25)' }
 return { color: '#92400e', backgroundColor: 'rgba(245,158,11,0.1)', borderColor: 'rgba(245,158,11,0.25)' }
 }
 const sentimentEmoji = (score) => score > 0.15 ? '🟢' : score < -0.15 ? '🔴' : '🟡'
 const impactBadgeStyle = (level) => {
 const map = { high: { backgroundColor: 'rgba(220,38,38,0.1)', color: '#b91c1c' }, medium: { backgroundColor: 'rgba(245,158,11,0.1)', color: '#92400e' }, low: null }
 return map[level] || map.low
 }

 return (
 <div className="space-y-4">
 {/* Overall market sentiment */}
 <div className="flex items-center justify-between">
 <div className="flex items-center gap-3">
 <span className="text-2xl">{sentimentEmoji(newsData.overall_sentiment)}</span>
 <div>
 <p className="text-lg font-bold" style={{ color: 'var(--text-primary)' }}>{newsData.overall_label}</p>
 <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>{newsData.staleness} • {newsData.total_items} news analyzed</p>
 {newsData.interpretation && <p className="mt-1 text-[10px]" style={{ color: 'var(--text-secondary)' }}>{newsData.interpretation}</p>}
 </div>
 </div>
 <button onClick={onRefresh} disabled={newsCooldown}
 className="rounded-lg border px-3 py-1.5 text-xs font-medium transition-colors disabled:opacity-50 disabled:cursor-not-allowed" style={{ color: '#0e7490', backgroundColor: 'rgba(6,182,212,0.1)', borderColor: 'rgba(6,182,212,0.25)' }}
 title={newsCooldown ? 'Please wait 2 minutes between refreshes' : 'Fetch latest news'}>
 🔄 {newsCooldown ? 'Wait…' : 'Refresh'}
 </button>
 </div>

 {newsData.is_stale && (
 <div className="rounded-lg border px-3 py-2 text-xs" style={{ color: '#92400e', backgroundColor: 'rgba(245,158,11,0.1)', borderColor: 'rgba(245,158,11,0.25)' }}>
 ⏰ News data is over 24 hours old. Click refresh for latest updates.
 </div>
 )}

 {/* Category cards */}
 <div className="grid gap-3 sm:grid-cols-2">
 {Object.values(newsData.categories || {}).map((cat) => (
 <div key={cat.category} className="rounded-xl border p-4" style={sentimentColorStyle(cat.avg_score)}>
 <div className="flex items-center justify-between mb-2">
 <h4 className="font-semibold text-sm">{cat.label}</h4>
 <span className="text-lg">{sentimentEmoji(cat.avg_score)}</span>
 </div>
 {cat.summary && <p className="text-xs mb-2 leading-relaxed">{cat.summary}</p>}
 <div className="flex gap-2 text-[10px] font-medium">
 <span className="rounded px-1.5 py-0.5" style={{ color: '#15803d', backgroundColor: 'rgba(22,163,74,0.1)' }}>+{cat.positive_count}</span>
 <span className="rounded px-1.5 py-0.5" style={{ color: '#b91c1c', backgroundColor: 'rgba(220,38,38,0.1)' }}>-{cat.negative_count}</span>
 <span className="rounded px-1.5 py-0.5" style={{ backgroundColor: 'var(--card-bg)', color: 'var(--text-secondary)' }}>~{cat.neutral_count}</span>
 </div>
 </div>
 ))}
 </div>

 {/* Top news items */}
 {newsData.display_news?.length > 0 && (
 <div>
 <h4 className="text-sm font-semibold mb-2" style={{ color: 'var(--text-secondary)' }}>📰 Key Headlines</h4>
 <div className="space-y-1.5 max-h-[300px] overflow-y-auto">
 {newsData.display_news.slice(0, 10).map((item, i) => {
 const isValidUrl = (url) => { try { return ['http:', 'https:'].includes(new URL(url).protocol) } catch { return false } }
 const Tag = isValidUrl(item.url) ? 'a' : 'div'
 const linkProps = Tag === 'a' ? { href: item.url, target: '_blank', rel: 'noopener noreferrer' } : {}
 return (
 <Tag key={i} {...linkProps}
 className="flex items-start gap-2 rounded-lg border px-3 py-2 transition-colors group" style={{ borderColor: 'var(--border-primary)', backgroundColor: 'var(--page-bg)' }}>
 <span className="mt-0.5">{sentimentEmoji(item.sentiment_score)}</span>
 <div className="flex-1 min-w-0">
 <p className="text-xs font-medium group-hover:text-cyan-700 truncate" style={{ color: 'var(--text-primary)' }}>{item.title}</p>
 <div className="flex items-center gap-2 mt-0.5">
 <span className="text-[10px]" style={{ color: 'var(--text-secondary)' }}>{item.source}</span>
 <span className={`text-[10px] rounded px-1 py-0.5`} style={item.impact_level === 'low' ? { backgroundColor: 'var(--card-bg)', color: 'var(--text-secondary)' } : (impactBadgeStyle(item.impact_level) || {})}>{item.impact_level}</span>
 </div>
 {item.event_types?.length > 0 && (
 <p className="mt-1 text-[10px]" style={{ color: 'var(--text-secondary)' }}>
 Events: {item.event_types.map(type => type.replace(/_/g, ' ')).join(', ')}
 </p>
 )}
 </div>
 </Tag>
 )
 })}
 </div>
 </div>
 )}
 </div>
 )
}

export { Section } from './Section'
