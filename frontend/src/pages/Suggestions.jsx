import { useState, useRef, useEffect } from 'react'
import { Link } from 'react-router-dom'
import { useSessionState } from '../lib/useSessionState'
import { useAuth } from '../lib/AuthContext'
import api from '../lib/api'
import SEO from '../components/SEO'
import { trackSuggestionsView, trackFunnelStep, bumpSessionEngagement } from '../lib/analytics'
import MetricCard from '../components/MetricCard'
import Tooltip from '../components/Tooltip'
import FundLink from '../components/FundLink'
import JargonTip from '../components/JargonTip'
import MarketDisclaimer from '../components/MarketDisclaimer'
import ReviewGate from '../components/ReviewGate'
import SEBIDisclaimer from '../components/SEBIDisclaimer'
import ScoringEngineNote from '../components/ScoringEngineNote'
import RetirementCalculator from '../components/RetirementCalculator'
import PaywallGate from '../components/PaywallGate'
import { isPaywallEnabled, canRunSuggestions, recordSuggestions } from '../lib/usageTracker'
import { shouldShowReviewGate } from '../lib/reviewGate'
import { getWeakestFundPresentation } from '../lib/suggestionPresentation'

const verdictLabel = (verdict) => (
 {
  'Strong Buy': 'Highest score band',
  Buy: 'Positive score band',
  Hold: 'Neutral score band',
  Underweight: 'Caution score band',
  Avoid: 'Lowest score band',
 }[verdict] || verdict
)

const dmStyles = `
.dm-badge-default { background-color: var(--card-bg); color: var(--text-secondary); }
.dm-text-secondary { color: var(--text-secondary); }
.dm-text-tertiary { color: var(--text-secondary); }
.dm-bg-card { background-color: var(--card-bg); }
`
const formatINR = (num) => {
 if (num == null) return '—'
 const n = Number(num)
 const s = Math.abs(n).toFixed(0)
 const lastThree = s.slice(-3)
 const rest = s.slice(0, -3)
 const formatted = rest ? rest.replace(/\B(?=(\d{2})+(?!\d))/g, ',') + ',' + lastThree : lastThree
 return `₹${n < 0 ? '-' : ''}${formatted}`
}

function Section({ title, tooltip, children }) {
 return (
 <section className="rounded-2xl border p-6 shadow-sm" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
 <div className="mb-4 flex items-center gap-2">
 <h3 className="text-lg font-bold" style={{ color: 'var(--text-primary)' }}>{title}</h3>
 {tooltip && <Tooltip text={tooltip} />}
 </div>
 {children}
 </section>
 )
}

const actionColors = {
 increase: { badge: 'bg-green-500 text-white', border: 'border-l-green-500', bgStyle: { background: 'linear-gradient(to right, rgba(22,163,74,0.08), var(--card-bg))' }, icon: '📈' },
 decrease: { badge: 'bg-amber-500 text-white', border: 'border-l-amber-500', bgStyle: { background: 'linear-gradient(to right, rgba(245,158,11,0.08), var(--card-bg))' }, icon: '📉' },
 remove: { badge: 'bg-red-500 text-white', border: 'border-l-red-500', bgStyle: { background: 'linear-gradient(to right, rgba(220,38,38,0.08), var(--card-bg))' }, icon: '🚫' },
 exit: { badge: 'bg-red-500 text-white', border: 'border-l-red-500', bgStyle: { background: 'linear-gradient(to right, rgba(220,38,38,0.08), var(--card-bg))' }, icon: '🚪' },
 add: { badge: 'bg-blue-500 text-white', border: 'border-l-blue-500', bgStyle: { background: 'linear-gradient(to right, rgba(59,130,246,0.08), var(--card-bg))' }, icon: '➕' },
 consolidate: { badge: 'bg-purple-500 text-white', border: 'border-l-purple-500', bgStyle: { background: 'linear-gradient(to right, rgba(147,51,234,0.08), var(--card-bg))' }, icon: '🔄' },
}
const defaultAction = { badge: 'dm-badge-default', border: 'border-l-gray-400', bgStyle: { backgroundColor: 'var(--card-bg)' }, icon: '📋' }

function RebalancingCards({ items }) {
 if (!items?.length) return (
 <div className="rounded-2xl border-2 border-dashed py-8 text-center" style={{ borderColor: 'rgba(22,163,74,0.4)', backgroundColor: 'var(--page-bg)' }}>
 <span className="text-3xl">✅</span>
 <p className="mt-2 font-bold" style={{ color: '#15803d' }}>No rebalancing needed!</p>
 <p className="text-sm" style={{ color: '#16a34a' }}>Your portfolio allocation looks good as-is.</p>
 </div>
 )

 const priorityStyle = (p) =>
 p === 'high' ? { dot: 'bg-red-500', textStyle: { color: '#b91c1c' }, textClass: 'font-bold', label: '🔴 High' } :
 p === 'medium' ? { dot: 'bg-amber-500', textStyle: { color: '#92400e' }, textClass: 'font-semibold', label: '🟡 Medium' } :
 { dot: 'bg-gray-400', textStyle: { color: 'var(--text-secondary)' }, textClass: '', label: '🟢 Low' }

 return (
 <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
 {items.map((item, i) => {
 const action = (item.action ?? '').toLowerCase()
 const ac = actionColors[action] ?? defaultAction
 const ps = priorityStyle(item.priority)
 return (
 <div key={i} className={`rounded-2xl border-l-4 border ${ac.border} p-5 shadow-md hover:shadow-lg transition-all`} style={{ borderColor: 'var(--border-primary)', ...ac.bgStyle }}>
 {/* Action badge + priority */}
 <div className="flex items-center justify-between mb-3">
 <span className={`rounded-full px-3 py-1 text-xs font-bold uppercase tracking-wide shadow-sm ${ac.badge}`}>
 {ac.icon} {item.action}
 </span>
 {item.priority && (
 <span className={`text-xs ${ps.textClass}`} style={ps.textStyle}>{ps.label}</span>
 )}
 </div>

 {/* Fund name */}
 <h4 className="text-base font-bold leading-snug mb-3" style={{ color: 'var(--text-primary)' }}>
 <FundLink name={item.fund ?? item.fund_name ?? item.name} schemeCode={item.scheme_code} />
 </h4>

 {/* Allocation comparison */}
 <div className="flex items-center gap-3 mb-3">
 {item.current_allocation && (
 <div className="flex-1 rounded-xl border px-3 py-2 text-center" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
 <p className="text-[10px] font-semibold text-gray-400 uppercase tracking-wide">Current</p>
 <p className="text-sm font-extrabold" style={{ color: 'var(--text-primary)' }}>{item.current_allocation}</p>
 </div>
 )}
 {item.current_allocation && item.recommended_allocation && (
 <span className="text-gray-400 text-lg font-bold">→</span>
 )}
 {item.recommended_allocation && (
 <div className="flex-1 rounded-xl border-2 px-3 py-2 text-center" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'rgba(99,102,241,0.3)' }}>
 <p className="text-[10px] font-semibold uppercase tracking-wide" style={{ color: 'rgba(99,102,241,0.7)' }}>Target</p>
 <p className="text-sm font-extrabold" style={{ color: 'var(--accent)' }}>{item.recommended_allocation}</p>
 </div>
 )}
 </div>

 {/* Investment type tag */}
 {item.investment_type && (
 <span className="inline-block rounded-lg px-2 py-0.5 text-xs font-bold mb-2"
 style={item.investment_type === 'SIP' ? { backgroundColor: 'rgba(59,130,246,0.1)', color: '#1d4ed8' } : { backgroundColor: 'var(--card-bg)', color: 'var(--text-secondary)' }}>
 {item.investment_type === 'SIP' ? '🔁 SIP' : '💰 Lumpsum'}
 </span>
 )}

 {/* Reason */}
 {item.reason && (
 <p className="mt-2 text-xs leading-relaxed bg-white/60 rounded-lg px-3 py-2 border border-gray-100" style={{ color: 'var(--text-secondary)' }}>
 💡 {item.reason}
 </p>
 )}
 </div>
 )
 })}
 </div>
 )
}

function NewFundCards({ funds }) {
 if (!funds?.length) return (
 <div className="rounded-2xl border-2 border-dashed py-8 text-center" style={{ borderColor: 'rgba(22,163,74,0.4)', backgroundColor: 'var(--page-bg)' }}>
 <span className="text-3xl">✅</span>
 <p className="mt-2 font-bold" style={{ color: '#15803d' }}>Your portfolio has good category coverage!</p>
 <p className="text-sm mt-1" style={{ color: '#16a34a' }}>No critical gaps detected across major fund categories.</p>
 </div>
 )

 const catEmoji = (c) => {
 const cl = (c || '').toLowerCase()
 if (cl.includes('large')) return '🏛️'
 if (cl.includes('mid')) return '📊'
 if (cl.includes('small')) return '🚀'
 if (cl.includes('flexi')) return '🔀'
 if (cl.includes('elss') || cl.includes('tax')) return '🧾'
 if (cl.includes('index') || cl.includes('passive')) return '📈'
 if (cl.includes('hybrid') || cl.includes('balance')) return '⚖️'
 if (cl.includes('diversif')) return '🎯'
 if (cl.includes('debt') || cl.includes('liquid')) return '🏦'
 if (cl.includes('gold') || cl.includes('commodity')) return '🥇'
 if (cl.includes('international') || cl.includes('global')) return '🌍'
 return '📋'
 }

 const catColor = (c) => {
 const cl = (c || '').toLowerCase()
 if (cl.includes('large')) return { borderStyle: { borderColor: 'rgba(59,130,246,0.35)' }, bgStyle: { background: 'linear-gradient(to bottom right, rgba(59,130,246,0.08), rgba(59,130,246,0.04))' }, tag: 'bg-blue-600 text-white' }
 if (cl.includes('mid')) return { borderStyle: { borderColor: 'rgba(139,92,246,0.35)' }, bgStyle: { background: 'linear-gradient(to bottom right, rgba(139,92,246,0.08), rgba(139,92,246,0.04))' }, tag: 'bg-violet-600 text-white' }
 if (cl.includes('small')) return { borderStyle: { borderColor: 'rgba(249,115,22,0.35)' }, bgStyle: { background: 'linear-gradient(to bottom right, rgba(249,115,22,0.08), rgba(249,115,22,0.04))' }, tag: 'bg-orange-600 text-white' }
 if (cl.includes('flexi') || cl.includes('multi')) return { borderStyle: { borderColor: 'rgba(6,182,212,0.35)' }, bgStyle: { background: 'linear-gradient(to bottom right, rgba(6,182,212,0.08), rgba(6,182,212,0.04))' }, tag: 'bg-cyan-600 text-white' }
 if (cl.includes('elss') || cl.includes('tax')) return { borderStyle: { borderColor: 'rgba(16,185,129,0.35)' }, bgStyle: { background: 'linear-gradient(to bottom right, rgba(16,185,129,0.08), rgba(16,185,129,0.04))' }, tag: 'bg-emerald-600 text-white' }
 if (cl.includes('index')) return { borderStyle: { borderColor: 'rgba(99,102,241,0.35)' }, bgStyle: { background: 'linear-gradient(to bottom right, rgba(99,102,241,0.08), rgba(99,102,241,0.04))' }, tag: 'bg-indigo-600 text-white' }
 if (cl.includes('hybrid')) return { borderStyle: { borderColor: 'rgba(20,184,166,0.35)' }, bgStyle: { background: 'linear-gradient(to bottom right, rgba(20,184,166,0.08), rgba(20,184,166,0.04))' }, tag: 'bg-teal-600 text-white' }
 return { borderStyle: { borderColor: 'var(--border-primary)' }, bgStyle: { background: 'linear-gradient(to bottom right, var(--card-bg), var(--page-bg))' }, tag: 'bg-gray-600 text-white' }
 }

 const verdictStyle = (v) =>
 ['Excellent', 'Strong Buy'].includes(v) ? 'bg-green-500 text-white' :
 ['Good', 'Buy'].includes(v) ? 'bg-emerald-500 text-white' :
 ['Average', 'Hold'].includes(v) ? 'bg-amber-500 text-white' :
 'bg-red-500 text-white'

 const scoreColorStyle = (s) => s >= 7 ? { color: '#16a34a' } : s >= 5 ? { color: '#d97706' } : { color: '#dc2626' }
 const scoreBgStyle = (s) => s >= 7 ? { backgroundColor: 'rgba(22,163,74,0.1)', borderColor: 'rgba(22,163,74,0.25)' } : s >= 5 ? { backgroundColor: 'rgba(245,158,11,0.1)', borderColor: 'rgba(245,158,11,0.25)' } : { backgroundColor: 'rgba(220,38,38,0.1)', borderColor: 'rgba(220,38,38,0.25)' }

 return (
 <div className="grid gap-4 sm:grid-cols-2">
 {funds.map((f, i) => {
 const cc = catColor(f.category)
 return (
 <div key={i} className={`rounded-2xl border-2 shadow-md hover:shadow-xl transition-all overflow-hidden`} style={{ ...cc.borderStyle, ...cc.bgStyle }}>
 {/* Category header strip */}
 {f.category && (
 <div className="flex items-center justify-between px-4 py-2 border-b" style={{ borderColor: 'var(--border-primary)' }}>
 <span className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-bold tracking-wide ${cc.tag}`}>
 {catEmoji(f.category)} {f.category}
 </span>
 <div className="flex items-center gap-1.5">
 {f.peer_tier && (
 <span className="rounded-full border px-2.5 py-0.5 text-xs font-bold" style={{ borderColor: 'var(--border-primary)', color: 'var(--text-primary)' }}>{f.peer_tier}</span>
 )}
 {f.verdict && (
 <span className={`rounded-full px-2.5 py-0.5 text-xs font-bold ${verdictStyle(f.verdict)}`}>{verdictLabel(f.verdict)}</span>
 )}
 </div>
 </div>
 )}

 <div className="p-4">
 {/* Fund name + ML score */}
 <div className="flex items-start gap-3 mb-3">
 <div className="min-w-0 flex-1">
 <h4 className="text-base font-extrabold leading-snug" style={{ color: 'var(--text-primary)' }}>
 <FundLink name={f.fund_name ?? f.name} schemeCode={f.scheme_code} />
 </h4>
 </div>
 {f.ml_score != null && (
 <div className="shrink-0 rounded-xl border-2 px-3 py-1.5 text-center" style={scoreBgStyle(f.ml_score)}>
 <p className="text-[9px] font-bold text-gray-400 uppercase">ML</p>
 <p className="text-xl font-black leading-none" style={scoreColorStyle(f.ml_score)}>{f.ml_score}</p>
 </div>
 )}
 </div>

 {/* Performance pills */}
 {(f.return_1y_pct != null || f.return_3y_pct != null || f.return_5y_pct != null) && (
 <div className="flex flex-wrap gap-2 mb-3">
 {f.return_1y_pct != null && (
 <div className="rounded-xl px-3 py-1.5 text-sm font-bold"
 style={f.return_1y_pct >= 0 ? { backgroundColor: 'rgba(22,163,74,0.1)', color: '#15803d' } : { backgroundColor: 'rgba(220,38,38,0.1)', color: '#dc2626' }}>
 1Y: {f.return_1y_pct >= 0 ? '+' : ''}{Number(f.return_1y_pct).toFixed(1)}%
 </div>
 )}
 {f.return_3y_pct != null && (
 <div className="rounded-xl px-3 py-1.5 text-sm font-bold"
 style={f.return_3y_pct >= 0 ? { backgroundColor: 'rgba(22,163,74,0.1)', color: '#15803d' } : { backgroundColor: 'rgba(220,38,38,0.1)', color: '#dc2626' }}>
 3Y: {f.return_3y_pct >= 0 ? '+' : ''}{Number(f.return_3y_pct).toFixed(1)}%
 </div>
 )}
 {f.return_5y_pct != null && (
 <div className="rounded-xl px-3 py-1.5 text-sm font-bold"
 style={f.return_5y_pct >= 0 ? { backgroundColor: 'rgba(22,163,74,0.1)', color: '#15803d' } : { backgroundColor: 'rgba(220,38,38,0.1)', color: '#dc2626' }}>
 5Y: {f.return_5y_pct >= 0 ? '+' : ''}{Number(f.return_5y_pct).toFixed(1)}%
 </div>
 )}
 </div>
 )}

 {/* Score breakdown */}
 {f.returns_score != null && (
 <div className="grid grid-cols-3 gap-2 mb-3">
 {[['Returns', f.returns_score], ['Risk', f.risk_score], ['Consistency', f.consistency_score]].map(([label, score]) => {
 if (score == null) return null
 const pct = Math.min((score / 10) * 100, 100)
 const barColor = score >= 7 ? 'bg-green-500' : score >= 5 ? 'bg-amber-500' : 'bg-red-500'
 return (
 <div key={label} className="rounded-lg border px-2 py-1.5" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
 <div className="flex items-center justify-between mb-1">
 <span className="text-[10px] font-bold text-gray-400 uppercase">{label}</span>
 <span className="text-xs font-black" style={scoreColorStyle(score)}>{score}</span>
 </div>
 <div className="h-1.5 rounded-full overflow-hidden" style={{ backgroundColor: 'var(--card-bg)' }}>
 <div className={`h-full rounded-full ${barColor}`} style={{ width: `${pct}%` }} />
 </div>
 </div>
 )
 })}
 </div>
 )}

 {/* Reason */}
 {f.reason && (
 <p className="text-xs leading-relaxed bg-white/60 rounded-lg px-3 py-2 border border-white/80" style={{ color: 'var(--text-secondary)' }}>
 💡 {f.reason}
 </p>
 )}

 {/* Expected improvement */}
 {(f.portfolio_improvement || f.expected_improvement) && (
 <p className="mt-2 text-xs font-semibold italic" style={{ color: 'var(--accent)' }}>
 ✨ {f.portfolio_improvement || f.expected_improvement}
 </p>
 )}

 {/* Alternatives */}
 {f.alternatives?.length > 0 && (
 <div className="mt-3 pt-3 border-t border-gray-200/60">
 <p className="text-[10px] font-bold text-gray-400 uppercase tracking-wider mb-2">🔗 Also Consider</p>
 <div className="flex flex-wrap gap-1.5">
 {f.alternatives.map((alt, j) => (
 <div key={j} className="inline-flex items-center gap-1.5 rounded-lg border border-gray-200 px-2.5 py-1 shadow-sm" style={{ backgroundColor: 'var(--card-bg)' }}>
 <FundLink name={alt.fund_name} schemeCode={alt.scheme_code} className="text-[11px] font-semibold max-w-[150px] truncate block" style={{ color: 'var(--text-secondary)' }}/>
 {alt.ml_score != null && (
 <span className="text-xs font-black" style={scoreColorStyle(alt.ml_score)}>{alt.ml_score}</span>
 )}
 </div>
 ))}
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

function SIPOptimization({ items, context, rebalancing }) {
 const ctx = context || {}
 const salary = ctx.monthly_salary ?? 0
 const commitment = ctx.monthly_commitment ?? 0
 const currentTotal = ctx.current_total_sip ?? items?.reduce((s, x) => s + (x.current_sip ?? 0), 0) ?? 0
 const suggestedTotal = ctx.suggested_total_sip ?? items?.reduce((s, x) => s + (x.monthly_amount ?? x.suggested_sip ?? 0), 0) ?? 0
 const surplus = ctx.sip_surplus ?? 0
 const goalSipNeeded = ctx.goal_sip_needed ?? 0
 const salaryPct = ctx.salary_pct_invested ?? 0
 const commitUtilPct = ctx.commitment_utilization_pct ?? 0
 const remainingBudget = ctx.remaining_budget ?? 0
 const newFundSips = ctx.new_fund_sips ?? []
 const idealPlan = ctx.ideal_sip_plan ?? []
 const idealPlanRisk = ctx.ideal_plan_risk_profile ?? 'moderate'
 const recommendedAllocation = ctx.recommended_allocation ?? []
 const droppedFunds = ctx.dropped_funds ?? []
 const regularPlanSwitch = ctx.regular_plan_switch ?? []

 const utilizationColorStyle = commitUtilPct >= 90 ? { color: '#16a34a' } : commitUtilPct >= 60 ? { color: '#d97706' } : { color: '#dc2626' }
 const utilizationBar = commitUtilPct >= 90 ? 'bg-green-500' : commitUtilPct >= 60 ? 'bg-amber-500' : 'bg-red-500'

 const totalNewFundSip = newFundSips.reduce((s, x) => s + (x.suggested_sip ?? 0), 0)

 return (
 <div className="space-y-5">
 {/* Budget overview cards */}
 {(salary > 0 || commitment > 0) && (
 <div className="rounded-xl border p-4" style={{ borderColor: 'rgba(99,102,241,0.2)', backgroundColor: 'var(--page-bg)' }}>
 <p className="text-sm font-bold uppercase tracking-wider mb-3" style={{ color: 'var(--accent)' }}>📊 Your <JargonTip term="sip" inline>SIP</JargonTip> Budget Overview</p>
 <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
 <div className="rounded-lg p-3 shadow-sm border border-gray-100" style={{ backgroundColor: 'var(--card-bg)' }}>
 <p className="text-xs uppercase" style={{ color: 'var(--text-secondary)' }}>Monthly Salary</p>
 <p className="text-base font-bold mt-0.5" style={{ color: 'var(--text-primary)' }}>{formatINR(salary)}</p>
 </div>
 <div className="rounded-lg p-3 shadow-sm border border-gray-100" style={{ backgroundColor: 'var(--card-bg)' }}>
 <p className="text-xs uppercase" style={{ color: 'var(--text-secondary)' }}>Committed Budget</p>
 <p className="text-base font-bold mt-0.5" style={{ color: 'var(--text-primary)' }}>{formatINR(commitment)}</p>
 <p className="text-[9px]" style={{ color: 'var(--text-secondary)' }}>{salary > 0 ? `${(commitment / salary * 100).toFixed(0)}% of salary` : ''}</p>
 </div>
 <div className="rounded-lg p-3 shadow-sm border border-gray-100" style={{ backgroundColor: 'var(--card-bg)' }}>
 <p className="text-xs uppercase" style={{ color: 'var(--text-secondary)' }}>Currently Invested</p>
 <p className="text-base font-bold mt-0.5" style={{ color: 'var(--text-primary)' }}>{formatINR(currentTotal)}</p>
 <p className="text-[9px]" style={{ color: 'var(--text-secondary)' }}>{salaryPct > 0 ? `${salaryPct}% of salary` : ''}</p>
 </div>
 <div className="rounded-lg p-3 shadow-sm border" style={{ borderColor: surplus > 0 ? 'rgba(22,163,74,0.25)' : 'var(--border-primary)', backgroundColor: 'var(--card-bg)' }}>
 <p className="text-xs uppercase" style={{ color: 'var(--text-secondary)' }}>Unused Budget</p>
 <p className="text-base font-bold mt-0.5" style={{ color: surplus > 0 ? '#16a34a' : 'var(--text-primary)' }}>{formatINR(surplus)}</p>
 {surplus > 0 && <p className="text-[9px] text-green-500">Available to deploy</p>}
 </div>
 </div>

 {/* Commitment utilization bar */}
 {commitment > 0 && (
 <div className="mt-3">
 <div className="flex items-center justify-between mb-1">
 <span className="text-xs" style={{ color: 'var(--text-secondary)' }}>Budget Utilization</span>
 <span className="text-sm font-bold" style={utilizationColorStyle}>{commitUtilPct.toFixed(0)}%</span>
 </div>
 <div className="h-2 w-full rounded-full overflow-hidden" style={{ backgroundColor: 'var(--card-bg)' }}>
 <div className={`h-full rounded-full ${utilizationBar} transition-all`} style={{ width: `${Math.min(commitUtilPct, 100)}%` }} />
 </div>
 </div>
 )}

 {/* Goal-driven SIP insight */}
 {goalSipNeeded > 0 && goalSipNeeded > currentTotal && (
 <div className="mt-3 rounded-lg border px-3 py-2 flex items-start gap-2" style={{ backgroundColor: 'var(--page-bg)', borderColor: 'rgba(245,158,11,0.2)' }}>
 <span className="text-sm">🎯</span>
 <div>
 <p className="text-sm font-semibold" style={{ color: '#92400e' }}>Goal-based SIP Recommendation</p>
 <p className="text-xs mt-0.5" style={{ color: '#a16207' }}>
 Your goals require <span className="font-bold">{formatINR(goalSipNeeded)}</span>/month in SIPs.
 {goalSipNeeded <= commitment
 ? <span className="" style={{ color: '#15803d' }}> This is within your committed budget.</span>
 : <span className="" style={{ color: '#dc2626' }}> This exceeds your budget by <span className="font-bold">{formatINR(goalSipNeeded - commitment)}</span>. Consider extending timelines or revising targets.</span>
 }
 </p>
 </div>
 </div>
 )}
 </div>
 )}

 {/* ═══ EXPLAINER: Three Ways to Invest Your Budget ═══ */}
 {(recommendedAllocation.length > 0 || items?.length > 0 || idealPlan.length > 0) && commitment > 0 && (
 <div className="rounded-2xl border-2 p-5 shadow-sm" style={{ borderColor: 'var(--border-primary)', background: 'linear-gradient(to right, var(--card-bg), var(--page-bg))' }}>
 <p className="text-base font-extrabold mb-2" style={{ color: 'var(--text-primary)' }}>📖 Understanding Your Three SIP Plans</p>
 <p className="text-sm leading-relaxed mb-3" style={{ color: 'var(--text-secondary)' }}>
 We've built <strong>three different ways</strong> to allocate your <strong>{formatINR(commitment)}/month</strong> budget. Pick the one that suits you best:
 </p>
 <div className="grid gap-3 sm:grid-cols-3">
 <a href="#plan-a" onClick={e => { e.preventDefault(); document.getElementById('plan-a')?.scrollIntoView({ behavior: 'smooth', block: 'start' }) }}
 className="rounded-xl border p-3 cursor-pointer hover:shadow-md transition-all hover:scale-[1.02] ring-2 ring-emerald-400 dark:ring-emerald-600" style={{ borderColor: 'var(--border-primary)', backgroundColor: 'var(--page-bg)' }}>
 <p className="text-sm font-extrabold mb-1" style={{ color: 'var(--text-primary)' }}>🎯 Plan A — Fresh Start ⭐</p>
 <p className="text-xs leading-relaxed" style={{ color: 'var(--text-secondary)' }}>
 If you were starting from scratch — a brand new portfolio built
 entirely from the <strong>top-scoring funds</strong> across all categories.
 </p>
 <span className="inline-block mt-1.5 text-xs font-semibold " style={{ color: '#047857' }}>Jump to Plan A ↓</span>
 </a>
 <a href="#plan-b" onClick={e => { e.preventDefault(); document.getElementById('plan-b')?.scrollIntoView({ behavior: 'smooth', block: 'start' }) }}
 className="rounded-xl border p-3 cursor-pointer hover:shadow-md transition-all hover:scale-[1.02]" style={{ borderColor: 'var(--border-primary)', backgroundColor: 'var(--page-bg)' }}>
 <p className="text-sm font-extrabold mb-1" style={{ color: 'var(--text-primary)' }}>💰 Plan B — Recommended Allocation</p>
 <p className="text-xs leading-relaxed" style={{ color: 'var(--text-secondary)' }}>
 Combines your <strong>best existing holdings</strong> + fills gaps with <strong>top new funds</strong>.
 Drops weak/overlapping funds. Best of both worlds.
 </p>
 <span className="inline-block mt-1.5 text-xs font-semibold " style={{ color: '#1d4ed8' }}>Jump to Plan B ↓</span>
 </a>
 <a href="#plan-c" onClick={e => { e.preventDefault(); document.getElementById('plan-c')?.scrollIntoView({ behavior: 'smooth', block: 'start' }) }}
 className="rounded-xl border p-3 cursor-pointer hover:shadow-md transition-all hover:scale-[1.02]" style={{ borderColor: 'var(--border-primary)', backgroundColor: 'var(--card-bg)' }}>
 <p className="text-sm font-extrabold mb-1" style={{ color: 'var(--text-primary)' }}>🔄 Plan C — Rebalance Existing</p>
 <p className="text-xs leading-relaxed" style={{ color: 'var(--text-secondary)' }}>
 Only adjusts your <strong>current active SIPs</strong> — no new funds added.
 Just redistributes amounts based on ML scores.
 </p>
 <span className="inline-block mt-1.5 text-xs font-semibold" style={{ color: 'var(--text-secondary)' }}>Jump to Plan C ↓</span>
 </a>
 </div>
 </div>
 )}

 {/* ★ PLAN C: Ideal SIP Plan — Fresh optimal composition (SHOWN FIRST) */}
 {idealPlan.length > 0 && (
 <div id="plan-a" className="scroll-mt-20">
 <div className="rounded-2xl border-2 p-6 shadow-lg overflow-hidden relative" style={{ borderColor: 'rgba(16,185,129,0.3)', background: 'linear-gradient(to bottom right, rgba(16,185,129,0.06), rgba(20,184,166,0.06))' }}>
 <div className="absolute -top-4 -right-4 text-7xl opacity-10 select-none">🎯</div>

 {/* Header */}
 <div className="flex items-center justify-between mb-2 flex-wrap gap-2">
 <div className="flex items-center gap-3">
 <span className="text-2xl">🎯</span>
 <div>
 <p className="text-lg font-extrabold" style={{ color: '#047857' }}>Plan A — Fresh Start Portfolio ⭐</p>
 <p className="text-sm" style={{ color: '#059669' }}>If you were starting from scratch with <strong>{formatINR(commitment)}/month</strong></p>
 </div>
 </div>
 <span className="rounded-full border px-4 py-1.5 text-sm font-bold capitalize" style={{ backgroundColor: 'rgba(16,185,129,0.1)', borderColor: 'rgba(16,185,129,0.25)', color: '#047857' }}>
 {idealPlanRisk} profile
 </span>
 </div>
 <p className="text-sm mb-5 leading-relaxed" style={{ color: 'var(--text-secondary)' }}>
 This <strong>ignores your current portfolio</strong> entirely. It shows what an optimal brand-new portfolio would look like
 for your <strong>{idealPlanRisk}</strong> risk profile — the <strong>top-scoring fund</strong> from each category across the available fund universe.
 </p>

 {/* Allocation table */}
 <div className="overflow-x-auto rounded-xl border shadow-sm mb-5" style={{ borderColor: 'rgba(16,185,129,0.2)' }}>
 <table className="w-full text-left text-sm">
 <thead>
 <tr className="text-sm font-semibold" style={{ backgroundColor: 'rgba(16,185,129,0.12)', color: '#047857' }}>
 <th className="py-3 px-4">Category</th>
 <th className="py-3 px-4">Recommended Fund</th>
 <th className="py-3 px-4 text-center">Allocation</th>
 <th className="py-3 px-4 text-right">Monthly SIP</th>
 <th className="py-3 px-4 text-center">Score</th>
 <th className="py-3 px-4 text-center">Returns</th>
 </tr>
 </thead>
 <tbody>
 {idealPlan.map((row, i) => {
 const catIcon = CATEGORY_ICONS[row.category] || '📁'
 const localScoreStyle = (row.ml_score ?? 0) >= 7 ? { color: '#15803d', backgroundColor: 'rgba(22,163,74,0.1)' } : (row.ml_score ?? 0) >= 5 ? { color: '#a16207', backgroundColor: 'rgba(245,158,11,0.1)' } : { color: '#b91c1c', backgroundColor: 'rgba(220,38,38,0.1)' }
 return (
 <tr key={i} className="border-t hover:opacity-80 transition-colors" style={{ borderColor: 'rgba(16,185,129,0.15)' }}>
 <td className="py-3 px-4">
 <div className="flex items-center gap-2">
 <span className="text-base">{catIcon}</span>
 <span className="font-bold" style={{ color: 'var(--text-primary)' }}>{row.category}</span>
 </div>
 </td>
 <td className="py-3 px-4">
 <FundLink name={row.fund_name} schemeCode={row.scheme_code} className="font-semibold text-sm leading-snug block" style={{ color: 'var(--text-primary)' }}/>
 {row.alternative && (
 <span className="text-xs mt-0.5 block" style={{ color: 'var(--text-secondary)' }}>Alt: {row.alternative.fund_name?.split(' ').slice(0, 4).join(' ')}… ({row.alternative.ml_score}/10)</span>
 )}
 </td>
 <td className="py-3 px-4 text-center">
 <div className="inline-flex flex-col items-center">
 <span className="text-base font-extrabold" style={{ color: '#047857' }}>{row.allocation_pct}%</span>
 <div className="w-16 h-1.5 rounded-full mt-1 overflow-hidden" style={{ backgroundColor: 'var(--card-bg)' }}>
 <div className="h-full rounded-full bg-emerald-500" style={{ width: `${row.allocation_pct * 2.5}%` }} />
 </div>
 </div>
 </td>
 <td className="py-3 px-4 text-right">
 <span className="text-base font-extrabold" style={{ color: 'var(--text-primary)' }}>{formatINR(row.sip_amount)}</span>
 </td>
 <td className="py-3 px-4 text-center">
 {row.ml_score != null && (
 <span className="inline-flex items-center gap-1 rounded-lg px-2.5 py-1 text-sm font-bold" style={localScoreStyle}>
 ⚡ {row.ml_score}
 </span>
 )}
 </td>
 <td className="py-3 px-4 text-center">
 <div className="flex flex-col items-center gap-0.5">
 {row.return_1y_pct != null && (
 <span className="text-xs font-bold" style={{ color: row.return_1y_pct >= 0 ? '#15803d' : '#dc2626' }}>
 1Y: {row.return_1y_pct >= 0 ? '↑' : '↓'}{Math.abs(row.return_1y_pct).toFixed(2)}%
 </span>
 )}
 {row.return_3y_pct != null && (
 <span className="text-xs font-bold" style={{ color: row.return_3y_pct >= 0 ? '#15803d' : '#dc2626' }}>
 3Y: {row.return_3y_pct >= 0 ? '↑' : '↓'}{Math.abs(row.return_3y_pct).toFixed(2)}%
 </span>
 )}
 {row.return_5y_pct != null && (
 <span className="text-xs font-bold" style={{ color: row.return_5y_pct >= 0 ? '#15803d' : '#dc2626' }}>
 5Y: {row.return_5y_pct >= 0 ? '↑' : '↓'}{Math.abs(row.return_5y_pct).toFixed(2)}%
 </span>
 )}
 </div>
 </td>
 </tr>
 )
 })}
 </tbody>
 <tfoot>
 <tr className="border-t-2 font-bold" style={{ borderTopWidth: '2px', borderTopColor: 'rgba(16,185,129,0.3)', backgroundColor: 'rgba(16,185,129,0.12)' }}>
 <td className="py-3 px-4 text-sm" style={{ color: '#047857' }} colSpan={2}>Total Ideal SIP</td>
 <td className="py-3 px-4 text-center text-base font-extrabold" style={{ color: '#047857' }}>100%</td>
 <td className="py-3 px-4 text-right text-base font-extrabold" style={{ color: '#047857' }}>
 {formatINR(idealPlan.reduce((s, r) => s + (r.sip_amount ?? 0), 0))}
 </td>
 <td className="py-3 px-4" colSpan={2}></td>
 </tr>
 </tfoot>
 </table>
 </div>

 {/* Visual allocation bar */}
 <div className="mb-4">
 <p className="text-xs font-bold uppercase tracking-wide mb-2" style={{ color: '#047857' }}>📊 Visual Allocation Split</p>
 <div className="flex h-6 rounded-full overflow-hidden shadow-inner border" style={{ borderColor: 'rgba(16,185,129,0.3)' }}>
 {idealPlan.map((row, i) => {
 const colors = ['bg-indigo-500', 'bg-emerald-500', 'bg-amber-500', 'bg-purple-500', 'bg-blue-500', 'bg-pink-500', 'bg-teal-500', 'bg-orange-500', 'bg-cyan-500', 'bg-red-400']
 return (
 <div key={i} className={`${colors[i % colors.length]} relative group`} style={{ width: `${row.allocation_pct}%` }}
 title={`${row.category}: ${row.allocation_pct}%`}>
 {row.allocation_pct >= 10 && (
 <span className="absolute inset-0 flex items-center justify-center text-xs font-bold text-white">{row.allocation_pct}%</span>
 )}
 </div>
 )
 })}
 </div>
 <div className="flex flex-wrap gap-3 mt-2">
 {idealPlan.map((row, i) => {
 const dotColors = ['bg-indigo-500', 'bg-emerald-500', 'bg-amber-500', 'bg-purple-500', 'bg-blue-500', 'bg-pink-500', 'bg-teal-500', 'bg-orange-500', 'bg-cyan-500', 'bg-red-400']
 return (
 <div key={i} className="flex items-center gap-1.5">
 <div className={`w-3 h-3 rounded-full ${dotColors[i % dotColors.length]}`} />
 <span className="text-xs font-semibold" style={{ color: 'var(--text-secondary)' }}>{row.category} ({row.allocation_pct}%)</span>
 </div>
 )
 })}
 </div>
 </div>

 <div className="rounded-xl border px-4 py-3" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'rgba(16,185,129,0.2)' }}>
 <p className="text-sm leading-relaxed" style={{ color: 'var(--text-secondary)' }}>
 💡 <strong>How to use this plan:</strong> Compare it with Plans B and C below. If you're starting from scratch or want to restructure entirely,
 this gives you the best category-wise diversification for your risk profile. All funds shown are <strong>Direct Plan, Growth</strong> options with the highest ML scores.
 </p>
 </div>
 </div>
 </div>
 )}

 {/* ★ PLAN B: RECOMMENDED ALLOCATION — "Where Your ₹X Should Go" */}
 {recommendedAllocation.length > 0 && (
 <div id="plan-b" className="scroll-mt-20">
 <div className="rounded-2xl border-2 shadow-xl overflow-hidden relative" style={{ borderColor: 'rgba(59,130,246,0.35)', background: 'linear-gradient(to bottom right, rgba(59,130,246,0.06), rgba(99,102,241,0.06), rgba(147,51,234,0.06))' }}>
 <div className="absolute -top-6 -right-6 text-8xl opacity-[0.07] select-none">💰</div>

 {/* Hero header */}
 <div className="bg-gradient-to-r from-blue-600 via-indigo-600 to-purple-600 px-6 py-5 relative overflow-hidden">
 <div className="absolute inset-0 opacity-15">
 <div className="absolute -top-8 -right-8 w-36 h-36 rounded-full bg-white/20 animate-pulse" />
 </div>
 <div className="relative flex items-center justify-between">
 <div className="flex items-center gap-3">
 <span className="text-3xl">💰</span>
 <div>
 <h3 className="text-xl font-extrabold text-white tracking-tight">💰 Plan B — Where Your {formatINR(commitment)} Should Go</h3>
 <p className="text-blue-100 text-sm font-medium mt-0.5">
 Keeps your best existing funds + adds top new picks to fill gaps
 </p>
 </div>
 </div>
 <div className="text-right hidden sm:block">
 <div className="text-2xl font-black text-white">{recommendedAllocation.length}</div>
 <p className="text-blue-200 text-xs font-bold">FUNDS</p>
 </div>
 </div>
 </div>

 {/* Allocation table */}
 <div className="p-3 sm:p-6">
 <div className="overflow-x-auto rounded-xl border shadow-sm mb-5" style={{ borderColor: 'rgba(59,130,246,0.25)' }}>
 <table className="w-full text-left">
 <thead>
 <tr className="" style={{ backgroundColor: 'rgba(59,130,246,0.12)', color: '#1d4ed8' }}>
 <th className="py-3 px-4 text-sm font-bold">Fund</th>
 <th className="py-3 px-4 text-sm font-bold text-center">Action</th>
 <th className="py-3 px-4 text-sm font-bold text-right">Current SIP</th>
 <th className="py-3 px-4 text-sm font-bold text-right">Recommended SIP</th>
 <th className="py-3 px-4 text-sm font-bold text-center">Score</th>
 <th className="py-3 px-4 text-sm font-bold text-center">Returns</th>
 </tr>
 </thead>
 <tbody>
 {recommendedAllocation.map((row, i) => {
 const actionConfig = {
 new: { label: '✨ NEW', bgStyle: { backgroundColor: 'rgba(16,185,129,0.1)', color: '#047857', borderColor: 'rgba(16,185,129,0.25)' } },
 increase: { label: '↑ INCREASE', bgStyle: { backgroundColor: 'rgba(59,130,246,0.1)', color: '#1d4ed8', borderColor: 'rgba(59,130,246,0.25)' } },
 decrease: { label: '↓ DECREASE', bgStyle: { backgroundColor: 'rgba(245,158,11,0.1)', color: '#92400e', borderColor: 'rgba(245,158,11,0.25)' } },
 keep: { label: '✓ KEEP', bgStyle: { backgroundColor: 'var(--card-bg)', color: 'var(--text-secondary)', borderColor: 'var(--border-primary)' } },
 }
 const ac = actionConfig[row.action] || actionConfig.keep
 const catIcon = CATEGORY_ICONS[row.category] || '📁'
 const localScoreStyle2 = (row.ml_score ?? 0) >= 7 ? { color: '#15803d', backgroundColor: 'rgba(22,163,74,0.1)' } : (row.ml_score ?? 0) >= 5 ? { color: '#a16207', backgroundColor: 'rgba(245,158,11,0.1)' } : { color: '#b91c1c', backgroundColor: 'rgba(220,38,38,0.1)' }
 const sipDiff = (row.recommended_sip ?? 0) - (row.current_sip ?? 0)
 const rowBgStyle = row.action === 'new' ? { backgroundColor: 'var(--page-bg)' } : sipDiff > 0 ? { backgroundColor: 'var(--page-bg)' } : sipDiff < 0 ? { backgroundColor: 'var(--page-bg)' } : {}

 return (
 <tr key={i} className={`border-t hover:opacity-80 transition-colors`} style={{ borderColor: 'rgba(59,130,246,0.15)', ...rowBgStyle }}>
 <td className="py-3.5 px-4">
 <div className="flex items-center gap-2">
 <span className="text-base">{catIcon}</span>
 <div className="min-w-0">
 <FundLink name={row.fund_name} schemeCode={row.scheme_code} className="font-bold text-sm block leading-snug" style={{ color: 'var(--text-primary)' }}/>
 <span className="text-xs text-gray-400 font-medium">{row.category}</span>
 </div>
 </div>
 </td>
 <td className="py-3.5 px-4 text-center">
 <span className="inline-block rounded-full border px-3 py-1 text-xs font-extrabold" style={ac.bgStyle}>{ac.label}</span>
 </td>
 <td className="py-3.5 px-4 text-right">
 <span className="text-sm font-semibold" style={{ color: 'var(--text-secondary)' }}>{row.current_sip ? formatINR(row.current_sip) : '—'}</span>
 </td>
 <td className="py-3.5 px-4 text-right">
 <span className="text-base font-extrabold" style={{ color: 'var(--text-primary)' }}>{formatINR(row.recommended_sip)}</span>
 {sipDiff !== 0 && row.action !== 'new' && (
 <span className="block text-xs font-bold mt-0.5" style={{ color: sipDiff > 0 ? '#16a34a' : '#ef4444' }}>
 {sipDiff > 0 ? '+' : ''}{formatINR(sipDiff)}
 </span>
 )}
 </td>
 <td className="py-3.5 px-4 text-center">
 {row.ml_score != null && (
 <span className="inline-flex items-center gap-1 rounded-lg px-2.5 py-1 text-sm font-bold" style={localScoreStyle2}>
 ⚡ {row.ml_score}
 </span>
 )}
 </td>
 <td className="py-3.5 px-4 text-center">
 <div className="flex flex-col items-center gap-0.5">
 {row.return_1y_pct != null && (
 <span className="text-xs font-bold" style={{ color: row.return_1y_pct >= 0 ? '#15803d' : '#dc2626' }}>
 1Y: {row.return_1y_pct >= 0 ? '↑' : '↓'}{Math.abs(row.return_1y_pct).toFixed(2)}%
 </span>
 )}
 {row.return_3y_pct != null && (
 <span className="text-xs font-bold" style={{ color: row.return_3y_pct >= 0 ? '#15803d' : '#dc2626' }}>
 3Y: {row.return_3y_pct >= 0 ? '↑' : '↓'}{Math.abs(row.return_3y_pct).toFixed(2)}%
 </span>
 )}
 {row.return_5y_pct != null && (
 <span className="text-xs font-bold" style={{ color: row.return_5y_pct >= 0 ? '#15803d' : '#dc2626' }}>
 5Y: {row.return_5y_pct >= 0 ? '↑' : '↓'}{Math.abs(row.return_5y_pct).toFixed(2)}%
 </span>
 )}
 </div>
 </td>
 </tr>
 )
 })}
 </tbody>
 <tfoot>
 <tr className="border-t-2 " style={{ borderTopWidth: '2px', borderTopColor: 'rgba(59,130,246,0.35)', backgroundColor: 'rgba(59,130,246,0.12)' }}>
 <td className="py-3.5 px-4 text-base font-extrabold" style={{ color: '#1d4ed8' }} colSpan={2}>Total Monthly SIP</td>
 <td className="py-3.5 px-4 text-right text-sm font-semibold" style={{ color: 'var(--text-secondary)' }}>{formatINR(currentTotal)}</td>
 <td className="py-3.5 px-4 text-right text-lg font-black" style={{ color: '#1d4ed8' }}>
 {formatINR(recommendedAllocation.reduce((s, r) => s + (r.recommended_sip ?? 0), 0))}
 </td>
 <td className="py-3.5 px-4" colSpan={2}></td>
 </tr>
 </tfoot>
 </table>
 </div>

 {/* Visual allocation bar */}
 <div className="mb-4">
 <p className="text-xs font-bold uppercase tracking-wide mb-2" style={{ color: '#1d4ed8' }}>📊 Visual Split of Your {formatINR(commitment)}</p>
 <div className="flex h-7 rounded-full overflow-hidden shadow-inner border" style={{ borderColor: 'rgba(59,130,246,0.25)' }}>
 {recommendedAllocation.map((row, i) => {
 const total = recommendedAllocation.reduce((s, r) => s + (r.recommended_sip ?? 0), 0) || 1
 const pct = ((row.recommended_sip ?? 0) / total * 100)
 const colors = ['bg-blue-500', 'bg-indigo-500', 'bg-emerald-500', 'bg-purple-500', 'bg-amber-500', 'bg-pink-500', 'bg-teal-500', 'bg-orange-500', 'bg-cyan-500', 'bg-red-400', 'bg-lime-500', 'bg-fuchsia-500']
 return (
 <div key={i} className={`${colors[i % colors.length]} relative group transition-all hover:brightness-110`}
 style={{ width: `${pct}%` }}
 title={`${row.fund_name}: ${formatINR(row.recommended_sip)} (${pct.toFixed(0)}%)`}>
 {pct >= 12 && (
 <span className="absolute inset-0 flex items-center justify-center text-xs font-bold text-white truncate px-1">
 {formatINR(row.recommended_sip)}
 </span>
 )}
 </div>
 )
 })}
 </div>
 <div className="flex flex-wrap gap-x-4 gap-y-1.5 mt-2.5">
 {recommendedAllocation.map((row, i) => {
 const colors = ['bg-blue-500', 'bg-indigo-500', 'bg-emerald-500', 'bg-purple-500', 'bg-amber-500', 'bg-pink-500', 'bg-teal-500', 'bg-orange-500', 'bg-cyan-500', 'bg-red-400', 'bg-lime-500', 'bg-fuchsia-500']
 const total = recommendedAllocation.reduce((s, r) => s + (r.recommended_sip ?? 0), 0) || 1
 const pct = ((row.recommended_sip ?? 0) / total * 100).toFixed(0)
 return (
 <div key={i} className="flex items-center gap-1.5">
 <div className={`w-3 h-3 rounded-full ${colors[i % colors.length]}`} />
 <span className="text-xs font-semibold" style={{ color: 'var(--text-secondary)' }}>
 {row.fund_name?.split(' ').slice(0, 3).join(' ')} — {formatINR(row.recommended_sip)} ({pct}%)
 </span>
 </div>
 )
 })}
 </div>
 </div>

 {/* Dropped funds */}
 {droppedFunds.length > 0 && (
 <div className="rounded-xl border px-5 py-4 mb-4" style={{ backgroundColor: 'var(--page-bg)', borderColor: 'rgba(220,38,38,0.25)' }}>
 <p className="text-sm font-extrabold mb-2" style={{ color: '#b91c1c' }}>🚫 Funds Removed from Allocation</p>
 <div className="space-y-1.5">
 {droppedFunds.map((df, i) => (
 <div key={i} className="flex items-center gap-2 text-sm">
 <span className="text-red-400">✕</span>
 <span className="font-bold" style={{ color: 'var(--text-primary)' }}>{df.fund_name?.split(' ').slice(0, 5).join(' ')}</span>
 <span className="text-xs font-medium" style={{ color: '#dc2626' }}>— {df.reason} (Score: {df.ml_score}/10)</span>
 </div>
 ))}
 </div>
 </div>
 )}

 {/* Regular → Direct Plan switch alert */}
 {regularPlanSwitch.length > 0 && (
 <div className="rounded-xl border px-5 py-4 mb-4" style={{ backgroundColor: 'var(--page-bg)', borderColor: 'rgba(245,158,11,0.25)' }}>
 <p className="text-sm font-extrabold mb-1" style={{ color: '#92400e' }}>
 💡 Switch {regularPlanSwitch.length} fund{regularPlanSwitch.length > 1 ? 's' : ''} to Direct Plan — Save ~₹{Math.round(regularPlanSwitch.reduce((s, r) => s + (r.invested_amount || 0) * 0.007, 0)).toLocaleString('en-IN')}/year
 </p>
 <p className="text-xs mb-3" style={{ color: 'var(--text-secondary)' }}>
 Regular Plans charge 0.5-1% more in expense ratio. Same fund, same returns — switch to Direct on your broker (Groww/Zerodha/Kuvera).
 </p>
 <div className="space-y-1.5">
 {regularPlanSwitch.map((rp, i) => (
 <div key={i} className="flex items-start gap-2 text-sm">
 <span className="text-amber-500 mt-0.5">→</span>
 <div>
 <span className="font-bold" style={{ color: 'var(--text-primary)' }}>{rp.fund_name?.split(' ').slice(0, 6).join(' ')}</span>
 {rp.expense_ratio && <span className="text-xs ml-1" style={{ color: '#d97706' }}>(ER: {rp.expense_ratio}%)</span>}
 </div>
 </div>
 ))}
 </div>
 </div>
 )}

 <div className="rounded-xl border px-5 py-3" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'rgba(59,130,246,0.2)' }}>
 <p className="text-sm leading-relaxed" style={{ color: 'var(--text-secondary)' }}>
 💡 <strong>How this works:</strong> We analyzed every fund's score (returns, risk, consistency), checked for overlap &amp; redundancy,
 and allocated your <strong>{formatINR(commitment)}/month</strong> proportionally by performance.
 Weak or redundant funds are dropped; missing category gaps are filled with top-ranked funds from the available fund universe.
 All amounts are in <strong>Direct Plan, Growth</strong> options.
 </p>
 </div>
 </div>
 </div>
 </div>
 )}

 {/* ═══ REBALANCING ACTIONS — Holdings to adjust ═══ */}
 {rebalancing?.length > 0 && (
 <div>
 <div className="mb-3">
 <div className="flex items-center gap-2 mb-1">
 <span className="text-lg">⚖️</span>
 <p className="text-base font-extrabold" style={{ color: 'var(--text-primary)' }}>Portfolio Rebalancing Actions</p>
 </div>
 <p className="text-sm ml-7" style={{ color: 'var(--text-secondary)' }}>
 Specific actions for your <strong>holdings</strong> — exit weak funds, consolidate overlapping ones, or adjust allocation weights.
 </p>
 </div>
 <div className="rounded-xl border px-4 py-3 mb-4" style={{ backgroundColor: 'var(--page-bg)', borderColor: 'rgba(245,158,11,0.25)' }}>
 <p className="text-sm leading-relaxed" style={{ color: '#92400e' }}>
 ⚠️ <strong>"Decrease" or "Exit" = Redeem (sell) units</strong> from that fund.
 <strong>"Consolidate" = Sell</strong> one fund and reinvest into a similar, better-performing one.
 Always check for exit loads and tax implications (STCG/LTCG) before redeeming.
 </p>
 </div>
 <RebalancingCards items={rebalancing} />
 {rebalancing.length > 0 && (
 <div className="mt-4 rounded-xl border px-5 py-4" style={{ borderColor: 'rgba(99,102,241,0.2)', backgroundColor: 'var(--page-bg)' }}>
 <p className="text-sm font-bold mb-2" style={{ color: 'var(--accent)' }}>📋 How to act on these suggestions</p>
 <ol className="text-sm space-y-1.5 list-decimal list-inside leading-relaxed" style={{ color: 'var(--text-secondary)' }}>
 <li><strong>High priority</strong> items should be addressed first.</li>
 <li><strong>Increase/Add</strong> suggestions: Start a new SIP or increase existing SIP via your broker (Groww/Zerodha/Kuvera).</li>
 <li><strong>Decrease/Remove</strong> suggestions: Consider redeeming after checking for exit loads and tax implications (short-term gains are taxed higher).</li>
 <li><strong>Consolidate</strong> suggestions: Switch from multiple similar funds to fewer, better-performing ones.</li>
 </ol>
 </div>
 )}
 </div>
 )}

 {/* PLAN C: Existing Fund SIP Reallocation */}
 {items?.length > 0 ? (
 <div id="plan-c" className="scroll-mt-20">
 <div className="mb-3">
 <div className="flex items-center gap-2 mb-1">
 <span className="text-lg">🔄</span>
 <p className="text-base font-extrabold" style={{ color: 'var(--text-primary)' }}>Plan C — Rebalance Your Current SIPs</p>
 </div>
 <p className="text-sm ml-7" style={{ color: 'var(--text-secondary)' }}>
 These are <strong>only your active SIPs</strong> from your portfolio — not new suggestions.
 We're showing how to redistribute amounts between them based on ML performance scores.
 </p>
 </div>
 <div className="overflow-x-auto rounded-xl border border-gray-200 shadow-sm">
 <table className="w-full text-left text-sm" style={{ minWidth: '640px' }}>
 <thead>
 <tr className="text-sm font-semibold" style={{ backgroundColor: 'var(--page-bg)', color: 'var(--text-secondary)' }}>
 <th className="py-3 px-4 min-w-[180px]">Fund</th>
 <th className="py-3 px-4 text-right min-w-[100px]">Current SIP</th>
 <th className="py-3 px-4 text-center min-w-[40px]">→</th>
 <th className="py-3 px-4 text-right min-w-[110px]">Suggested SIP</th>
 <th className="py-3 px-4 text-center min-w-[100px]">Change</th>
 <th className="py-3 px-4 min-w-[160px]">Rationale</th>
 </tr>
 </thead>
 <tbody>
 {items.map((r, i) => {
 const current = r.current_sip ?? 0
 const suggested = r.monthly_amount ?? r.suggested_sip ?? 0
 const diff = suggested - current
 const diffPct = current > 0 ? ((diff / current) * 100).toFixed(0) : null
 return (
 <tr key={i} className="border-t border-gray-100 transition-colors" style={{ borderColor: 'var(--border-primary)', backgroundColor: diff > 0 ? 'rgba(22,163,74,0.04)' : diff < 0 ? 'rgba(220,38,38,0.04)' : undefined }}>
 <td className="py-3 px-4">
 <FundLink name={r.fund ?? r.fund_name ?? r.name} schemeCode={r.scheme_code} className="font-semibold block leading-snug" style={{ color: 'var(--text-primary)' }}/>
 </td>
 <td className="py-3 px-4 text-right">
 <span className="font-mono text-sm" style={{ color: 'var(--text-secondary)' }}>{formatINR(current)}</span>
 </td>
 <td className="py-3 px-4 text-center text-gray-500 text-lg">→</td>
 <td className="py-3 px-4 text-right">
 <span className="font-mono text-sm font-bold" style={{ color: 'var(--text-primary)' }}>{formatINR(suggested)}</span>
 </td>
 <td className="py-3 px-4 text-center">
 {diff > 0 ? (
 <div className="inline-flex flex-col items-center">
 <span className="rounded-full border px-2.5 py-1 text-xs font-bold" style={{ backgroundColor: 'rgba(22,163,74,0.1)', borderColor: 'rgba(22,163,74,0.25)', color: '#15803d' }}>
 ▲ +{formatINR(diff)}
 </span>
 {diffPct && <span className="text-xs text-green-500 mt-0.5">+{diffPct}%</span>}
 </div>
 ) : diff < 0 ? (
 <div className="inline-flex flex-col items-center">
 <span className="rounded-full border px-2.5 py-1 text-xs font-bold" style={{ backgroundColor: 'rgba(220,38,38,0.1)', borderColor: 'rgba(220,38,38,0.25)', color: '#b91c1c' }}>
 ▼ {formatINR(diff)}
 </span>
 {diffPct && <span className="text-xs text-red-400 mt-0.5">{diffPct}%</span>}
 </div>
 ) : (
 <span className="rounded-full px-2.5 py-1 text-xs font-bold" style={{ backgroundColor: 'var(--card-bg)', color: 'var(--text-secondary)' }}>= Same</span>
 )}
 </td>
 <td className="py-3 px-4 text-xs max-w-[280px] leading-relaxed" style={{ color: 'var(--text-secondary)' }}>{r.reason ?? r.rationale ?? '—'}</td>
 </tr>
 )
 })}
 </tbody>
 <tfoot>
 <tr className="border-t-2 border-gray-200 font-bold" style={{ backgroundColor: 'var(--page-bg)' }}>
 <td className="py-3 px-4 text-sm" style={{ color: 'var(--text-secondary)' }}>Total (Existing Funds)</td>
 <td className="py-3 px-4 text-right font-mono text-sm" style={{ color: 'var(--text-secondary)' }}>{formatINR(currentTotal)}</td>
 <td className="py-3 px-4 text-center text-gray-500 text-lg">→</td>
 <td className="py-3 px-4 text-right font-mono text-sm" style={{ color: 'var(--text-primary)' }}>{formatINR(suggestedTotal)}</td>
 <td className="py-3 px-4 text-center">
 {suggestedTotal !== currentTotal && (
 <span className="rounded-full px-2.5 py-1 text-xs font-bold" style={suggestedTotal > currentTotal ? { backgroundColor: 'rgba(22,163,74,0.1)', color: '#15803d' } : { backgroundColor: 'rgba(245,158,11,0.1)', color: '#92400e' }}>
 {suggestedTotal > currentTotal ? '▲ +' : '▼ '}{formatINR(Math.abs(suggestedTotal - currentTotal))}
 </span>
 )}
 </td>
 <td className="py-3 px-4"></td>
 </tr>
 </tfoot>
 </table>
 </div>
 </div>
 ) : (
 <div className="rounded-lg border px-4 py-3 flex items-start gap-2" style={{ backgroundColor: 'var(--page-bg)', borderColor: 'rgba(22,163,74,0.2)' }}>
 <span>✅</span>
 <p className="text-sm" style={{ color: '#15803d' }}>Your current SIP allocation looks well-balanced based on our analysis. No changes recommended.</p>
 </div>
 )}

 {/* New Fund SIP Suggestions (part of Plan B) */}
 {newFundSips.length > 0 && (
 <div>
 <div className="mb-3">
 <div className="flex items-center gap-2 mb-1">
 <span className="text-lg">🆕</span>
 <p className="text-base font-extrabold" style={{ color: 'var(--text-primary)' }}>New Funds to Start SIPs In</p>
 </div>
 <p className="text-sm ml-7" style={{ color: 'var(--text-secondary)' }}>
 Your current SIPs don't use your full budget. These are <strong>top-scoring funds from our universe</strong> to invest the leftover amount.
 </p>
 </div>
 {remainingBudget > 0 && (
 <div className="rounded-lg border px-4 py-2.5 mb-3 flex items-center gap-2" style={{ backgroundColor: 'var(--page-bg)', borderColor: 'rgba(59,130,246,0.25)' }}>
 <span className="text-sm">💰</span>
 <p className="text-sm" style={{ color: '#1d4ed8' }}>
 You have <span className="font-bold">{formatINR(remainingBudget)}</span> of unused monthly budget.
 Here's how to put it to work:
 </p>
 </div>
 )}
 <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
 {newFundSips.map((f, i) => {
 const peerTier = f.peer_tier
 const verdictClrStyle = peerTier === 'Top Tier' ? { backgroundColor: 'rgba(22,163,74,0.1)', color: '#15803d', borderColor: 'rgba(22,163,74,0.25)' } :
 peerTier === 'Above Peers' ? { backgroundColor: 'rgba(59,130,246,0.1)', color: '#1d4ed8', borderColor: 'rgba(59,130,246,0.25)' } :
 peerTier === 'Around Average' ? { backgroundColor: 'rgba(234,179,8,0.1)', color: '#a16207', borderColor: 'rgba(234,179,8,0.25)' } :
 { backgroundColor: 'rgba(220,38,38,0.1)', color: '#b91c1c', borderColor: 'rgba(220,38,38,0.25)' }
 return (
 <div key={i} className="rounded-xl border border-gray-200 shadow-sm overflow-hidden hover:shadow-md transition-shadow" style={{ backgroundColor: 'var(--card-bg)' }}>
 {/* Category header */}
 <div className="border-b px-4 py-2.5 flex items-center justify-between" style={{ background: 'linear-gradient(to right, rgba(59,130,246,0.06), rgba(99,102,241,0.06))', borderColor: 'var(--border-primary)' }}>
 <span className="text-sm font-bold uppercase" style={{ color: 'var(--accent)' }}>{f.category}</span>
 <div className="flex items-center gap-1.5">
 {peerTier && <span className="rounded-full px-2 py-0.5 text-xs font-bold border" style={verdictClrStyle}>{peerTier}</span>}
 {f.verdict && <span className="text-xs font-semibold" style={{ color: 'var(--text-secondary)' }}>{verdictLabel(f.verdict)}</span>}
 </div>
 </div>
 {/* Fund details */}
 <div className="px-4 py-3.5">
 <FundLink name={f.fund_name} schemeCode={f.scheme_code} className="font-bold text-sm leading-snug block mb-2" style={{ color: 'var(--text-primary)' }}/>
 {/* SIP amount - prominent */}
 <div className="rounded-lg border p-3 mb-3 text-center" style={{ backgroundColor: 'var(--page-bg)', borderColor: 'rgba(22,163,74,0.25)' }}>
 <p className="text-sm uppercase font-semibold" style={{ color: '#16a34a' }}>Suggested Monthly <JargonTip term="sip" inline>SIP</JargonTip></p>
 <p className="text-2xl font-extrabold mt-0.5" style={{ color: '#15803d' }}>{formatINR(f.suggested_sip)}</p>
 <p className="text-xs text-green-500 mt-0.5">per month</p>
 </div>
 {/* ML Score + Returns */}
 <div className="flex items-center gap-2 mb-2">
 {f.ml_score != null && (
 <span className="inline-flex items-center gap-1 rounded-lg px-2 py-0.5 text-sm font-bold" style={{ backgroundColor: 'rgba(99,102,241,0.12)', color: 'var(--accent)' }}>
 ⚡ {Number(f.ml_score).toFixed(1)}/10
 </span>
 )}
 {f.peer_rank && f.peer_count && (
 <span className="text-xs font-semibold" style={{ color: 'var(--text-secondary)' }}>#{f.peer_rank} of {f.peer_count}</span>
 )}
 {f.data_confidence && (
 <span className="text-xs font-semibold" style={{ color: 'var(--text-secondary)' }}>{f.data_confidence} confidence</span>
 )}
 {f.return_1y_pct != null && (
 <span className="text-sm font-bold" style={{ color: f.return_1y_pct >= 0 ? '#15803d' : '#b91c1c' }}>
 1Y: {f.return_1y_pct >= 0 ? '↑' : '↓'}{Math.abs(f.return_1y_pct).toFixed(1)}%
 </span>
 )}
 {f.return_3y_pct != null && (
 <span className="text-sm font-bold" style={{ color: f.return_3y_pct >= 0 ? '#15803d' : '#b91c1c' }}>
 3Y: {f.return_3y_pct >= 0 ? '↑' : '↓'}{Math.abs(f.return_3y_pct).toFixed(1)}%
 </span>
 )}
 {f.return_5y_pct != null && (
 <span className="text-sm font-bold" style={{ color: f.return_5y_pct >= 0 ? '#15803d' : '#b91c1c' }}>
 5Y: {f.return_5y_pct >= 0 ? '↑' : '↓'}{Math.abs(f.return_5y_pct).toFixed(1)}%
 </span>
 )}
 </div>
 {/* Score breakdown */}
 {(f.returns_score != null || f.risk_score != null || f.consistency_score != null) && (
 <div className="space-y-1 mt-2">
 {[['Returns', f.returns_score], ['Risk', f.risk_score], ['Consistency', f.consistency_score]].map(([label, score]) => score != null && (
 <div key={label} className="flex items-center gap-1.5">
 <span className="text-xs w-16 shrink-0" style={{ color: 'var(--text-secondary)' }}>{label}</span>
 <div className="h-1.5 flex-1 rounded-full overflow-hidden" style={{ backgroundColor: 'var(--card-bg)' }}>
 <div className={`h-full rounded-full ${score >= 7 ? 'bg-green-500' : score >= 5 ? 'bg-amber-500' : 'bg-red-500'}`}
 style={{ width: `${Math.min((score / 10) * 100, 100)}%` }} />
 </div>
 <span className="text-xs font-bold w-7 text-right" style={{ color: score >= 7 ? '#15803d' : score >= 5 ? '#d97706' : '#dc2626' }}>{Number(score).toFixed(1)}</span>
 </div>
 ))}
 </div>
 )}
 {/* Reason */}
 <p className="text-xs mt-2 leading-relaxed" style={{ color: 'var(--text-secondary)' }}>{f.reason}</p>
 </div>
 </div>
 )
 })}
 </div>
 {/* New fund total */}
 <div className="mt-3 rounded-lg border px-4 py-3 flex items-center justify-between" style={{ backgroundColor: 'var(--page-bg)', borderColor: 'rgba(59,130,246,0.25)' }}>
 <span className="text-sm font-semibold" style={{ color: '#1d4ed8' }}>Total New Fund SIPs</span>
 <span className="text-lg font-extrabold" style={{ color: '#1d4ed8' }}>{formatINR(totalNewFundSip)}<span className="text-xs font-normal text-blue-500">/month</span></span>
 </div>
 </div>
 )}

 {/* Grand Total Summary */}
 <div className="rounded-xl border-2 p-4" style={{ borderColor: 'rgba(99,102,241,0.3)', background: 'linear-gradient(to right, rgba(99,102,241,0.06), rgba(147,51,234,0.06))' }}>
 <p className="text-sm font-bold uppercase tracking-wider mb-3" style={{ color: 'var(--accent)' }}>📋 SIP Allocation Summary</p>
 <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
 <div className="rounded-lg p-3 text-center" style={{ backgroundColor: 'var(--card-bg)' }}>
 <p className="text-xs uppercase" style={{ color: 'var(--text-secondary)' }}>Current SIPs</p>
 <p className="text-lg font-bold mt-0.5" style={{ color: 'var(--text-secondary)' }}>{formatINR(currentTotal)}</p>
 </div>
 <div className="rounded-lg p-3 text-center" style={{ backgroundColor: 'var(--card-bg)' }}>
 <p className="text-xs uppercase" style={{ color: 'rgba(99,102,241,0.7)' }}>Optimized Existing</p>
 <p className="text-lg font-bold mt-0.5" style={{ color: 'var(--accent)' }}>{formatINR(suggestedTotal)}</p>
 </div>
 {totalNewFundSip > 0 && (
 <div className="rounded-lg p-3 text-center" style={{ backgroundColor: 'var(--card-bg)' }}>
 <p className="text-xs uppercase" style={{ color: 'rgba(59,130,246,0.7)' }}>+ New Fund SIPs</p>
 <p className="text-lg font-bold mt-0.5" style={{ color: '#1d4ed8' }}>{formatINR(totalNewFundSip)}</p>
 <p className="text-xs text-gray-400 mt-0.5">from remaining budget</p>
 </div>
 )}
 <div className="rounded-lg p-3 text-center border-2" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'rgba(99,102,241,0.35)' }}>
 <p className="text-sm uppercase font-bold" style={{ color: 'rgba(99,102,241,0.7)' }}>Grand Total</p>
 <p className="text-xl font-extrabold mt-0.5" style={{ color: 'var(--accent)' }}>{formatINR(commitment > 0 ? Math.min(suggestedTotal + totalNewFundSip, commitment) : suggestedTotal + totalNewFundSip)}</p>
 {commitment > 0 && (
 <p className="text-xs mt-0.5" style={{ color: 'var(--text-secondary)' }}>of {formatINR(commitment)} budget</p>
 )}
 </div>
 </div>
 </div>

 </div>
 )
}

const CATEGORY_ICONS = {
 'Large Cap': '🏛️',
 'Mid Cap': '📊',
 'Small Cap': '🚀',
 'Flexi Cap': '🔀',
 'Multi Cap': '🎯',
 'ELSS (Tax Saver)': '🧾',
 'Value / Contra': '💎',
 'Focused': '🔍',
 'Index / Passive': '📈',
 'Broad Equity Index': '📈',
 'Sectoral / Thematic': '🏭',
 'Hybrid / Balanced': '⚖️',
 'Aggressive Hybrid': '⚡',
 'International / Global': '🌍',
 'Gold / Commodity': '🥇',
 'Debt / Short Duration': '🏦',
 'Debt / Corporate Bond': '📃',
 'Debt / Banking & PSU': '🏛️',
 'Liquid / Overnight': '💧',
 'Liquid / Money Market': '💧',
 'Short Duration': '📄',
 'Medium Duration': '📆',
 'Long Duration': '🗓️',
 'Floater': '🌊',
 'Target Maturity': '🎯',
 'Corporate Bond': '📃',
 'Gilt': '🏛️',
 'Credit Risk': '⚠️',
 'Dynamic Bond': '🔄',
 'Conservative Hybrid': '🛡️',
 'Multi Asset Allocation': '🧩',
 'Retirement / Solution': '🏖️',
}

function TopPicks({ picks }) {
 if (!picks || Object.keys(picks).length === 0) return null
 const categories = Object.entries(picks).filter(([, funds]) => funds?.length > 0)
 if (!categories.length) return null

 const peerTierColorStyle = (tier) =>
 tier === 'Top Tier' ? { color: '#15803d' } :
 tier === 'Above Peers' ? { color: '#1d4ed8' } :
 tier === 'Around Average' ? { color: '#d97706' } : { color: 'var(--text-secondary)' }

 return (
 <div className="space-y-3">
 <div className="flex items-center justify-between">
 <p className="text-sm" style={{ color: 'var(--text-secondary)' }}>🤖 Top #1 pick from each category — scroll horizontally to browse.</p>
 <Link to="/top-funds" className="inline-flex items-center gap-1 rounded-lg bg-indigo-600 px-4 py-2 text-sm font-semibold text-white shadow hover:bg-indigo-700 transition-colors shrink-0">
 View All Rankings →
 </Link>
 </div>
 <div className="flex gap-3 overflow-x-auto pb-3 scrollbar-thin scrollbar-thumb-gray-300 scrollbar-track-transparent" style={{ scrollbarWidth: 'thin' }}>
 {categories.map(([cat, funds]) => {
 const f = funds[0]
 if (!f) return null
 return (
 <div key={cat} className="flex-shrink-0 w-72 rounded-2xl border-2 border-gray-200 shadow-sm hover:shadow-md hover:border-indigo-300 transition-all overflow-hidden" style={{ backgroundColor: 'var(--card-bg)' }}>
 <div className="flex items-center gap-2 px-4 py-2.5 border-b" style={{ background: 'linear-gradient(to right, rgba(99,102,241,0.06), rgba(147,51,234,0.06))', borderColor: 'var(--border-primary)' }}>
 <span className="text-lg">{CATEGORY_ICONS[cat] ?? '📋'}</span>
 <span className="font-bold text-sm truncate" style={{ color: 'var(--text-primary)' }}>{cat}</span>
 <span className="ml-auto text-xs text-gray-400">{funds.length} picks</span>
 </div>
 <div className="px-4 py-3">
 <div className="flex items-start gap-2 mb-2">
 <span className="text-lg">🥇</span>
 <FundLink name={f.scheme_name} schemeCode={f.scheme_code} className="text-sm font-bold leading-snug" style={{ color: 'var(--text-primary)' }}/>
 </div>
 <div className="flex items-center gap-2 mb-1">
 <span className="inline-flex items-center gap-0.5 rounded-lg px-2 py-1 text-sm font-extrabold" style={{ backgroundColor: 'rgba(99,102,241,0.12)', color: 'var(--accent)' }}>
 ⚡ {Number(f.ml_score).toFixed(1)}<span className="text-indigo-500 text-xs font-medium">/10</span>
 </span>
 {f.peer_tier && <span className="text-xs font-bold" style={peerTierColorStyle(f.peer_tier)}>{f.peer_tier}</span>}
 {f.verdict && <span className="text-xs" style={{ color: 'var(--text-secondary)' }}>{verdictLabel(f.verdict)}</span>}
 {f.data_confidence && <span className="text-xs" style={{ color: 'var(--text-secondary)' }}>{f.data_confidence} confidence</span>}
 {f.return_1y_pct != null && (
 <span className="text-xs font-bold" style={{ color: f.return_1y_pct >= 0 ? '#15803d' : '#dc2626' }}>
 1Y: {f.return_1y_pct >= 0 ? '+' : ''}{Number(f.return_1y_pct).toFixed(1)}%
 </span>
 )}
 {f.return_5y_pct != null && (
 <span className="text-xs font-bold" style={{ color: f.return_5y_pct >= 0 ? '#15803d' : '#dc2626' }}>
 5Y: {f.return_5y_pct >= 0 ? '+' : ''}{Number(f.return_5y_pct).toFixed(1)}%
 </span>
 )}
 </div>
 </div>
 </div>
 )
 })}
 </div>
 </div>
 )
}

function GoalProgress({ goals }) {
 if (!goals?.length) return (
 <div className="rounded-2xl border border-dashed border-gray-300 p-8 text-center" style={{ backgroundColor: 'var(--page-bg)' }}>
 <span className="text-4xl mb-3 block">🎯</span>
 <p className="text-lg font-bold mb-1" style={{ color: 'var(--text-primary)' }}>No Goals Set Yet</p>
 <p className="text-sm" style={{ color: 'var(--text-secondary)' }}>Add your financial goals in <strong>Profile</strong> to see how your portfolio is tracking toward them.</p>
 </div>
 )

 const GOAL_META = {
 wealth_building: { label: 'Wealth Building', icon: '💰', gradientStyle: { background: 'linear-gradient(to bottom right, rgba(99,102,241,0.06), rgba(147,51,234,0.06))' }, borderStyle: { borderColor: 'rgba(99,102,241,0.25)' }, bar: 'from-indigo-500 to-purple-500', accentStyle: { color: 'var(--accent)' }, badgeStyle: { backgroundColor: 'rgba(99,102,241,0.12)', color: 'var(--accent)' } },
 retirement: { label: 'Retirement', icon: '🏖️', gradientStyle: { background: 'linear-gradient(to bottom right, rgba(147,51,234,0.06), rgba(192,38,211,0.06))' }, borderStyle: { borderColor: 'rgba(147,51,234,0.25)' }, bar: 'from-purple-500 to-fuchsia-500', accentStyle: { color: '#7e22ce' }, badgeStyle: { backgroundColor: 'rgba(147,51,234,0.1)', color: '#7e22ce' } },
 emergency: { label: 'Emergency Fund', icon: '🛡️', gradientStyle: { background: 'linear-gradient(to bottom right, rgba(16,185,129,0.06), rgba(22,163,74,0.06))' }, borderStyle: { borderColor: 'rgba(16,185,129,0.25)' }, bar: 'from-emerald-500 to-green-500', accentStyle: { color: '#047857' }, badgeStyle: { backgroundColor: 'rgba(16,185,129,0.1)', color: '#047857' } },
 education: { label: 'Education', icon: '🎓', gradientStyle: { background: 'linear-gradient(to bottom right, rgba(59,130,246,0.06), rgba(6,182,212,0.06))' }, borderStyle: { borderColor: 'rgba(59,130,246,0.25)' }, bar: 'from-blue-500 to-cyan-500', accentStyle: { color: '#1d4ed8' }, badgeStyle: { backgroundColor: 'rgba(59,130,246,0.1)', color: '#1d4ed8' } },
 house: { label: 'House Purchase', icon: '🏠', gradientStyle: { background: 'linear-gradient(to bottom right, rgba(245,158,11,0.06), rgba(234,179,8,0.06))' }, borderStyle: { borderColor: 'rgba(245,158,11,0.25)' }, bar: 'from-amber-500 to-yellow-500', accentStyle: { color: '#92400e' }, badgeStyle: { backgroundColor: 'rgba(245,158,11,0.1)', color: '#92400e' } },
 tax_saving: { label: 'Tax Saving', icon: '📋', gradientStyle: { background: 'linear-gradient(to bottom right, rgba(22,163,74,0.06), rgba(20,184,166,0.06))' }, borderStyle: { borderColor: 'rgba(22,163,74,0.25)' }, bar: 'from-green-500 to-teal-500', accentStyle: { color: '#15803d' }, badgeStyle: { backgroundColor: 'rgba(22,163,74,0.1)', color: '#15803d' } },
 wedding: { label: 'Wedding', icon: '💍', gradientStyle: { background: 'linear-gradient(to bottom right, rgba(236,72,153,0.06), rgba(244,63,94,0.06))' }, borderStyle: { borderColor: 'rgba(236,72,153,0.25)' }, bar: 'from-pink-500 to-rose-500', accentStyle: { color: '#be185d' }, badgeStyle: { backgroundColor: 'rgba(236,72,153,0.1)', color: '#be185d' } },
 car: { label: 'Car Purchase', icon: '🚗', gradientStyle: { background: 'linear-gradient(to bottom right, rgba(14,165,233,0.06), rgba(59,130,246,0.06))' }, borderStyle: { borderColor: 'rgba(14,165,233,0.25)' }, bar: 'from-sky-500 to-blue-500', accentStyle: { color: '#0369a1' }, badgeStyle: { backgroundColor: 'rgba(14,165,233,0.1)', color: '#0369a1' } },
 vacation: { label: 'Vacation', icon: '✈️', gradientStyle: { background: 'linear-gradient(to bottom right, rgba(249,115,22,0.06), rgba(220,38,38,0.06))' }, borderStyle: { borderColor: 'rgba(249,115,22,0.25)' }, bar: 'from-orange-500 to-red-500', accentStyle: { color: '#c2410c' }, badgeStyle: { backgroundColor: 'rgba(249,115,22,0.1)', color: '#c2410c' } },
 children: { label: "Children's Future", icon: '👶', gradientStyle: { background: 'linear-gradient(to bottom right, rgba(20,184,166,0.06), rgba(6,182,212,0.06))' }, borderStyle: { borderColor: 'rgba(20,184,166,0.25)' }, bar: 'from-teal-500 to-cyan-500', accentStyle: { color: '#0f766e' }, badgeStyle: { backgroundColor: 'rgba(20,184,166,0.1)', color: '#0f766e' } },
 }
 const fallbackMeta = { label: '', icon: '🎯', gradientStyle: { background: 'linear-gradient(to bottom right, var(--card-bg), var(--page-bg))' }, borderStyle: { borderColor: 'var(--border-primary)' }, bar: 'from-gray-500 to-slate-500', accentStyle: { color: 'var(--text-secondary)' }, badgeStyle: { backgroundColor: 'var(--card-bg)', color: 'var(--text-secondary)' } }

 return (
 <div className="grid gap-5 sm:grid-cols-2">
 {goals.map((g, i) => {
 const key = (g.goal_type ?? g.goal ?? g.name ?? '').toLowerCase()
 const meta = GOAL_META[key] || { ...fallbackMeta, label: key.replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase()) }
 const target = g.target_amount ?? g.target ?? 0
 const projected = g.projected_value ?? g.projected ?? 0
 const pct = target > 0 ? Math.min((projected / target) * 100, 100) : 0
 const gap = target - projected
 const statusEmoji = pct >= 90 ? '🟢' : pct >= 60 ? '🟡' : pct >= 30 ? '🟠' : '🔴'
 const statusLabel = pct >= 90 ? 'On Track' : pct >= 60 ? 'Almost There' : pct >= 30 ? 'Needs Attention' : 'Behind Schedule'

 return (
 <div key={i} className={`rounded-2xl border p-6 shadow-md relative overflow-hidden transition-transform hover:scale-[1.01]`} style={{ ...meta.borderStyle, ...meta.gradientStyle }}>
 <div className="absolute -top-3 -right-3 text-6xl opacity-10 select-none">{meta.icon}</div>

 {/* Header */}
 <div className="flex items-center justify-between mb-4">
 <div className="flex items-center gap-3">
 <span className="text-2xl">{meta.icon}</span>
 <h4 className="text-lg font-bold" style={{ color: 'var(--text-primary)' }}>{meta.label || g.goal_type}</h4>
 </div>
 <span className="inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-sm font-bold" style={meta.badgeStyle}>
 {statusEmoji} {statusLabel}
 </span>
 </div>

 {/* Progress bar */}
 <div className="mb-4">
 <div className="flex items-center justify-between mb-1.5">
 <span className="text-sm font-semibold" style={{ color: 'var(--text-secondary)' }}>Progress</span>
 <span className="text-lg font-black" style={meta.accentStyle}>{pct.toFixed(0)}%</span>
 </div>
 <div className="h-3.5 w-full rounded-full overflow-hidden shadow-inner" style={{ backgroundColor: 'var(--card-bg)' }}>
 <div className={`h-full rounded-full bg-gradient-to-r ${meta.bar} transition-all duration-700 ease-out`} style={{ width: `${pct}%` }} />
 </div>
 </div>

 {/* Stats */}
 <div className="grid grid-cols-2 gap-3 mb-3">
 <div className="rounded-xl border px-4 py-3 text-center" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
 <p className="text-xs font-semibold uppercase mb-0.5" style={{ color: 'var(--text-secondary)' }}>Projected</p>
 <p className="text-base font-black" style={{ color: 'var(--text-primary)' }}>{formatINR(projected)}</p>
 </div>
 <div className="rounded-xl border px-4 py-3 text-center" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
 <p className="text-xs font-semibold uppercase mb-0.5" style={{ color: 'var(--text-secondary)' }}>Target</p>
 <p className="text-base font-black" style={{ color: 'var(--text-primary)' }}>{formatINR(target)}</p>
 </div>
 </div>

 {/* Gap & timeline */}
 <div className="flex items-center justify-between text-sm">
 {gap > 0 && (
 <span className="font-semibold" style={{ color: '#dc2626' }}>📉 Gap: {formatINR(gap)}</span>
 )}
 {gap <= 0 && (
 <span className="font-semibold" style={{ color: '#16a34a' }}>✅ Fully on track!</span>
 )}
 {g.projected_date && (
 <span className="font-semibold" style={{ color: 'var(--text-secondary)' }}>📅 {g.projected_date}</span>
 )}
 </div>

 {/* Suggestions */}
 {g.suggestions?.length > 0 && (
 <div className="mt-4 rounded-xl border px-4 py-3" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
 <p className="text-xs font-bold uppercase tracking-wide mb-2" style={{ color: 'var(--text-secondary)' }}>💡 How to close the gap</p>
 <ul className="space-y-1.5">
 {g.suggestions.map((a, j) => (
 <li key={j} className="flex items-start gap-2 text-sm" style={{ color: 'var(--text-secondary)' }}>
 <span className="shrink-0 mt-0.5">→</span>
 <span>{a}</span>
 </li>
 ))}
 </ul>
 </div>
 )}
 </div>
 )
 })}
 </div>
 )
}

export default function Suggestions() {
 const [data, setData] = useSessionState('suggestions_data', null)
 const [loading, setLoading] = useState(false)
 const [error, setError] = useState(null)
 const [loadingStep, setLoadingStep] = useState(0)
 const [elapsedSec, setElapsedSec] = useState(0)
 const [showReviewGate, setShowReviewGate] = useState(false)
 const [showPaywall, setShowPaywall] = useState(false)
 const { user } = useAuth()

 // Clear stale cached data on mount — ensure it belongs to current user
 useEffect(() => {
 const cachedUserId = sessionStorage.getItem('suggestions_user_id')
 const currentId = user?.uid || user?.id || 'guest'
 if (cachedUserId && cachedUserId !== currentId) {
 setData(null)
 sessionStorage.removeItem('suggestions_user_id')
 // Also clear analysis data to prevent cross-user leaks
 sessionStorage.removeItem('analysis_data')
 sessionStorage.removeItem('analysis_mlData')
 sessionStorage.removeItem('analysis_newsData')
 }
 }, [user, setData])

 // Tax Regime Comparison (F17)
 const [taxRegime, setTaxRegime] = useState(null)
 const [taxForm, setTaxForm] = useState({ annual_income: 1200000, elss_investment: 150000, other_80c: 0, hra: 0, home_loan_interest: 0, nps_80ccd: 50000 })
 const runTaxCompare = async () => {
 try {
 const res = await api.post('/analysis/tax-regime-comparison', taxForm)
 setTaxRegime(res.data)
 } catch (err) {
 console.error('Tax comparison failed:', err)
 }
 }
 const timerRef = useRef(null)

 const PIPELINE_STEPS = [
 { icon: '📂', label: 'Loading Portfolio', detail: 'Fetching your saved holdings and fund data', tip: '💡 Review imported holdings before saving them to your account' },
 { icon: '📊', label: 'Calculating Returns & Risk', detail: 'Computing NAV returns, Sharpe ratio, volatility metrics', tip: '💡 Sharpe ratio measures risk-adjusted performance' },
 { icon: '⚙️', label: 'Peer-Aware Fund Scoring', detail: 'Scoring funds against comparable category, plan, and option peers', tip: '💡 Missing inputs reduce score confidence instead of being treated as zero' },
 { icon: '🔬', label: 'Portfolio Optimization', detail: 'Mean-variance optimization to find optimal Sharpe allocation', tip: '💡 Markowitz optimization finds the best risk-return balance' },
 { icon: '🔗', label: 'Similarity & Correlation', detail: 'Detecting redundant fund pairs via cosine similarity', tip: '💡 Overlapping funds waste fees without adding diversification' },
 { icon: '🏆', label: 'Top Fund Picks', detail: 'Ranking the best funds in each category for you', tip: '💡 Results are cached — subsequent runs will be much faster' },
 { icon: '🎯', label: 'Goal Alignment', detail: 'Projecting portfolio growth against your financial goals', tip: '💡 SIP compounding is the key to long-term wealth' },
 { icon: '💡', label: 'AI Enhancement', detail: 'Groq/Gemini generating personalized insights', tip: '💡 AI explains the ML results in plain language' },
 { icon: '✨', label: 'Building Recommendations', detail: 'Merging ML + AI into actionable suggestions', tip: '💡 Every recommendation is backed by quantitative data' },
 ]

 const fetchSuggestions = async () => {
 setLoading(true)
 setLoadingStep(0)
 setError(null)
 setElapsedSec(0)
 // Elapsed timer
 timerRef.current = setInterval(() => setElapsedSec(s => s + 1), 1000)
 // Animate through steps
 const interval = setInterval(() => {
 setLoadingStep(prev => {
 if (prev < PIPELINE_STEPS.length - 1) return prev + 1
 return prev
 })
 }, 2800)
 try {
 // Note: we no longer clear the global top-picks cache on refresh.
 // That cache scores 1700+ funds and takes ~5min to rebuild — clearing it
 // punishes ALL users, not just the one who clicked refresh.
 const res = await api.post('/analysis/suggestions')
 setData(res.data)
 // Tag cached data with current user so we can detect stale data later
 sessionStorage.setItem('suggestions_user_id', user?.uid || user?.id || 'guest')
 trackSuggestionsView(res.data?.new_fund_suggestions?.length ?? 0)
 trackFunnelStep('suggestions_viewed', { count: res.data?.new_fund_suggestions?.length ?? 0 })
 bumpSessionEngagement()
 } catch (err) {
 const msg = err.response?.data?.detail || err.response?.data?.message || ''
 if (err.response?.status === 404 || /no holdings/i.test(msg)) {
 setError('NO_HOLDINGS')
 } else if (err.response?.status === 429) {
 setError('Rate limited — please wait a minute and try again.')
 } else {
 console.error('Suggestions error:', err.response?.status, msg)
 setError(msg || 'Unable to load suggestions. Please try again later.')
 }
 } finally {
 clearInterval(interval)
 clearInterval(timerRef.current)
 setLoading(false)
 setLoadingStep(0)
 }
 }

 const fmtTime = (s) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`

 const handleGetRecommendations = (forceRefresh = false) => {
 // Paywall check (behind feature flag)
 if (!forceRefresh && isPaywallEnabled() && !canRunSuggestions()) {
 setShowPaywall(true)
 return
 }
 if (!forceRefresh && shouldShowReviewGate()) {
 setShowReviewGate(true)
 } else {
 if (isPaywallEnabled()) recordSuggestions()
 fetchSuggestions()
 }
 }

 return (
 <div className="space-y-6">
 <style>{dmStyles}</style>
 <SEO path="/suggestions" />
 {showReviewGate && (
 <ReviewGate
 trigger="suggestions"
 onComplete={() => { setShowReviewGate(false); if (isPaywallEnabled()) recordSuggestions(); fetchSuggestions() }}
 />
 )}
 {showPaywall && (
 <PaywallGate
 feature="suggestions"
 onUnlock={() => { setShowPaywall(false); recordSuggestions(); fetchSuggestions() }}
 onSkip={() => { setShowPaywall(false); recordSuggestions(); fetchSuggestions() }}
 />
 )}
 <div className="flex flex-wrap items-center justify-between gap-4">
 <div>
 <h1 className="text-3xl font-bold" style={{ color: 'var(--text-primary)' }}>AI Insights</h1>
 <p className="mt-1" style={{ color: 'var(--text-secondary)' }}>Personalized recommendations to optimize your portfolio.</p>
 </div>
 <div className="flex items-center gap-2">
 <button onClick={() => handleGetRecommendations(false)} disabled={loading}
 className="rounded-lg bg-indigo-600 px-5 py-2.5 text-sm font-semibold text-white shadow hover:bg-indigo-700 disabled:opacity-50">
 {loading ? 'Generating…' : 'Get Recommendations'}
 </button>
 </div>
 </div>

 <MarketDisclaimer />

 {!data && !loading && !error && (
 <div className="rounded-2xl border-2 border-dashed p-10 text-center space-y-4" style={{ borderColor: 'var(--border-primary)', backgroundColor: 'var(--card-bg)' }}>
 <p className="text-5xl">🤖</p>
 <h2 className="text-xl font-bold" style={{ color: 'var(--text-primary)' }}>Get Personalized Recommendations</h2>
 <p className="text-sm max-w-xl mx-auto" style={{ color: 'var(--text-secondary)' }}>
 Click <strong>"Get Recommendations"</strong> to run our ML pipeline. We'll analyze your portfolio against 1,900+ funds and give you:
 </p>
 <div className="grid gap-3 sm:grid-cols-2 md:grid-cols-4 max-w-3xl mx-auto text-left">
 <div className="rounded-xl border p-3" style={{ borderColor: 'var(--border-primary)', backgroundColor: 'var(--page-bg)' }}>
 <p className="text-lg mb-1">🔄</p>
 <p className="text-sm font-semibold" style={{ color: 'var(--text-primary)' }}>Rebalancing</p>
 <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>Which funds to increase, decrease, or exit</p>
 </div>
 <div className="rounded-xl border p-3" style={{ borderColor: 'var(--border-primary)', backgroundColor: 'var(--page-bg)' }}>
 <p className="text-lg mb-1">🏆</p>
 <p className="text-sm font-semibold" style={{ color: 'var(--text-primary)' }}>Top Picks</p>
 <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>Best funds in each category, ranked by ML</p>
 </div>
 <div className="rounded-xl border p-3" style={{ borderColor: 'var(--border-primary)', backgroundColor: 'var(--page-bg)' }}>
 <p className="text-lg mb-1">💰</p>
 <p className="text-sm font-semibold" style={{ color: 'var(--text-primary)' }}>SIP Optimization</p>
 <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>Optimal monthly SIP split across your funds</p>
 </div>
 <div className="rounded-xl border p-3" style={{ borderColor: 'var(--border-primary)', backgroundColor: 'var(--page-bg)' }}>
 <p className="text-lg mb-1">🎯</p>
 <p className="text-sm font-semibold" style={{ color: 'var(--text-primary)' }}>Goal Tracking</p>
 <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>Progress toward your financial goals</p>
 </div>
 </div>
 <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>
 ⏱️ First run takes 1-2 minutes (scoring 1,900+ funds). Subsequent runs are cached & instant.
 </p>
 <button onClick={() => handleGetRecommendations(false)} disabled={loading}
 className="rounded-xl bg-indigo-600 px-8 py-3 text-sm font-bold text-white shadow-lg hover:bg-indigo-700 disabled:opacity-50 transition-all">
 🚀 Get Recommendations
 </button>
 </div>
 )}

 {loading && (
 <div className="rounded-2xl border-2 shadow-xl overflow-hidden" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'rgba(99,102,241,0.3)' }}>
 {/* Hero header */}
 <div className="bg-gradient-to-r from-indigo-600 via-purple-600 to-pink-500 px-8 py-6 relative overflow-hidden">
 <div className="absolute inset-0 opacity-20">
 <div className="absolute -top-10 -right-10 w-40 h-40 rounded-full bg-white/20 animate-pulse" />
 <div className="absolute -bottom-8 -left-8 w-32 h-32 rounded-full bg-white/15 animate-pulse" style={{ animationDelay: '1s' }} />
 </div>
 <div className="relative flex items-center gap-4">
 <div className="relative">
 <div className="h-14 w-14 rounded-full border-[3px] border-white/30 border-t-white animate-spin" />
 <span className="absolute inset-0 flex items-center justify-center text-2xl">🧠</span>
 </div>
 <div className="flex-1">
 <h3 className="font-extrabold text-white text-xl tracking-tight">ML Pipeline Running</h3>
 <p className="text-white/80 text-sm font-medium mt-0.5">Analyzing 1,900+ funds with ML models &amp; AI</p>
 </div>
 <div className="text-right">
 <div className="text-3xl font-black text-white tabular-nums">{fmtTime(elapsedSec)}</div>
 <p className="text-white/60 text-xs font-medium">elapsed</p>
 </div>
 </div>
 </div>

 {/* Pipeline steps */}
 <div className="px-4 sm:px-8 py-6 space-y-2">
 {PIPELINE_STEPS.map((step, i) => {
 const isDone = i < loadingStep
 const isActive = i === loadingStep
 return (
 <div key={i} className={`flex items-center gap-4 rounded-xl px-4 py-3 transition-all duration-500 ${
 isActive ? 'border-2 shadow-md scale-[1.01]' : isDone ? 'border' : 'border border-transparent opacity-40'
 }`} style={isActive ? { background: 'linear-gradient(to right, rgba(99,102,241,0.06), rgba(147,51,234,0.06))', borderColor: 'rgba(99,102,241,0.35)' } : isDone ? { backgroundColor: 'var(--page-bg)', borderColor: 'rgba(22,163,74,0.2)' } : {}}>
 <div className={`shrink-0 w-10 h-10 rounded-xl flex items-center justify-center text-lg transition-all ${
 isDone ? 'shadow-sm' : isActive ? 'animate-pulse shadow-md' : ''
 }`} style={isDone ? { backgroundColor: 'rgba(22,163,74,0.1)' } : isActive ? { backgroundColor: 'rgba(99,102,241,0.12)' } : { backgroundColor: 'var(--card-bg)' }}>
 {isDone ? '✅' : step.icon}
 </div>
 <div className="min-w-0 flex-1">
 <p className={`font-bold transition-colors ${
 isActive ? 'text-base' : isDone ? 'text-sm' : 'text-sm'
 }`} style={isActive ? { color: 'var(--accent)' } : isDone ? { color: '#15803d' } : { color: 'var(--text-secondary)' }}>{step.label}</p>
 {(isActive || isDone) && (
 <p className={`text-sm leading-snug mt-0.5 ${isActive ? 'text-indigo-400 font-medium' : 'text-gray-400'}`}>{step.detail}</p>
 )}
 {isActive && step.tip && (
 <p className="text-xs text-purple-500 font-medium mt-1 italic">{step.tip}</p>
 )}
 </div>
 {isActive && (
 <div className="shrink-0 flex gap-1">
 <div className="w-2 h-2 rounded-full bg-indigo-500 animate-bounce" style={{ animationDelay: '0ms' }} />
 <div className="w-2 h-2 rounded-full bg-purple-500 animate-bounce" style={{ animationDelay: '150ms' }} />
 <div className="w-2 h-2 rounded-full bg-pink-500 animate-bounce" style={{ animationDelay: '300ms' }} />
 </div>
 )}
 </div>
 )
 })}
 </div>

 {/* Progress bar + info */}
 <div className="px-4 sm:px-8 pb-6">
 <div className="flex items-center justify-between mb-2">
 <span className="text-sm font-bold" style={{ color: 'var(--text-secondary)' }}>Step {loadingStep + 1} of {PIPELINE_STEPS.length}</span>
 <span className="text-sm font-extrabold text-indigo-400">{Math.round(((loadingStep + 1) / PIPELINE_STEPS.length) * 100)}%</span>
 </div>
 <div className="h-3 w-full rounded-full overflow-hidden shadow-inner" style={{ backgroundColor: 'var(--card-bg)' }}>
 <div
 className="h-full rounded-full bg-gradient-to-r from-indigo-500 via-purple-500 to-pink-500 transition-all duration-700 ease-out relative"
 style={{ width: `${((loadingStep + 1) / PIPELINE_STEPS.length) * 100}%` }}
 >
 <div className="absolute inset-0 bg-white/20 animate-pulse rounded-full" />
 </div>
 </div>
 <p className="text-sm text-gray-400 text-center mt-3 font-medium">
 ☕ First run scores 1,900+ funds — this takes 1-2 minutes. Subsequent runs are <strong className="text-indigo-400">cached &amp; instant</strong>.
 </p>
 </div>
 </div>
 )}

 {error && error === 'NO_HOLDINGS' ? (
 <div className="rounded-2xl border-2 border-dashed p-10 text-center space-y-4" style={{ borderColor: 'var(--border-primary)', backgroundColor: 'var(--card-bg)' }}>
 <p className="text-5xl">📂</p>
 <h2 className="text-xl font-bold" style={{ color: 'var(--text-primary)' }}>No Holdings Found</h2>
 <p className="text-sm max-w-md mx-auto" style={{ color: 'var(--text-secondary)' }}>
 You need to add mutual fund holdings to your portfolio before we can generate recommendations. Our AI analyzes your actual portfolio to give personalized advice.
 </p>
 <a href="/portfolio"
 className="inline-block rounded-xl bg-indigo-600 px-8 py-3 text-sm font-bold text-white shadow-lg hover:bg-indigo-700 transition-all">
 📂 Go to Portfolio → Add Funds
 </a>
 </div>
 ) : error ? (
 <div className="rounded-lg border border p-4 text-sm" style={{ borderColor: 'rgba(220,38,38,0.25)', backgroundColor: 'var(--page-bg)', color: '#b91c1c' }}>{error}</div>
 ) : null}

 {data && !loading && (
 <div className="space-y-6">
 {/* AI Summary */}
 {(data.summary || data.summary_data) && (
 <Section title="Portfolio Intelligence" tooltip="AI & ML-driven portfolio health assessment with key metrics, optimization potential, and action items.">
 <ScoringEngineNote className="mb-3" />
 {data.summary_data ? (() => {
 const sd = data.summary_data
 const ps = sd.portfolio_score
 const opt = sd.optimization
 const red = sd.redundancy
 const actions = sd.ai_actions

 if (sd.no_holdings) {
  const riskProfile = data.sip_context?.ideal_plan_risk_profile || 'moderate'
  return (
   <div className="rounded-2xl border p-6" style={{ borderColor: 'rgba(99,102,241,0.3)', backgroundColor: 'var(--page-bg)' }}>
    <div className="flex items-start gap-3">
     <span className="text-3xl">🌱</span>
     <div>
      <h4 className="text-lg font-bold" style={{ color: 'var(--text-primary)' }}>Fresh Start Plan</h4>
      <p className="mt-1 text-sm leading-relaxed" style={{ color: 'var(--text-secondary)' }}>{data.summary}</p>
     </div>
    </div>
    <div className="mt-5 grid gap-3 sm:grid-cols-3">
     <div className="rounded-xl border p-4" style={{ borderColor: 'var(--border-primary)', backgroundColor: 'var(--card-bg)' }}>
      <p className="text-sm font-bold" style={{ color: 'var(--text-primary)' }}>1. Confirm your profile</p>
      <p className="mt-1 text-xs capitalize" style={{ color: 'var(--text-secondary)' }}>{riskProfile} risk profile</p>
     </div>
     <div className="rounded-xl border p-4" style={{ borderColor: 'var(--border-primary)', backgroundColor: 'var(--card-bg)' }}>
      <p className="text-sm font-bold" style={{ color: 'var(--text-primary)' }}>2. Review the starter SIP</p>
      <p className="mt-1 text-xs" style={{ color: 'var(--text-secondary)' }}>Use the allocation below as an educational starting point.</p>
     </div>
     <div className="rounded-xl border p-4" style={{ borderColor: 'var(--border-primary)', backgroundColor: 'var(--card-bg)' }}>
      <p className="text-sm font-bold" style={{ color: 'var(--text-primary)' }}>3. Add your first holding</p>
      <Link to="/portfolio" className="mt-1 inline-block text-xs font-semibold" style={{ color: 'var(--accent)' }}>Open Portfolio →</Link>
     </div>
    </div>
   </div>
  )
 }

 const scoreColor = (s) => s >= 7 ? { color: '#16a34a' } : s >= 5 ? { color: '#d97706' } : { color: '#dc2626' }
 const scoreBg = (s) => s >= 7 ? { background: 'linear-gradient(to bottom right, rgba(22,163,74,0.06), rgba(16,185,129,0.06))', borderColor: 'rgba(22,163,74,0.3)' } : s >= 5 ? { background: 'linear-gradient(to bottom right, rgba(245,158,11,0.06), rgba(234,179,8,0.06))', borderColor: 'rgba(245,158,11,0.3)' } : { background: 'linear-gradient(to bottom right, rgba(220,38,38,0.06), rgba(249,115,22,0.06))', borderColor: 'rgba(220,38,38,0.3)' }
 const scoreGlow = () => 'shadow-sm'
 const healthEmoji = (s) => s >= 8 ? '🟢' : s >= 7 ? '✅' : s >= 5 ? '🟡' : s >= 3 ? '🟠' : '🔴'
 const healthLabel = (s) => s >= 8 ? 'Excellent' : s >= 7 ? 'Healthy' : s >= 5 ? 'Moderate' : s >= 3 ? 'Below Average' : 'Needs Attention'
 const weakest = getWeakestFundPresentation(ps?.worst_score)

 return (
 <div className="space-y-5">
 {/* Hero Score Row */}
 {ps && (
 <div className="grid gap-4 sm:grid-cols-3 items-stretch">
 {/* Portfolio Health — Hero Card */}
 <div className={`rounded-2xl border-2 p-6 text-center shadow-lg ${scoreGlow(ps.avg)} relative overflow-hidden flex flex-col justify-center`} style={scoreBg(ps.avg)}>
 <div className="absolute -top-4 -right-4 text-6xl opacity-10 select-none">{healthEmoji(ps.avg)}</div>
 <p className="text-sm font-bold uppercase tracking-widest mb-1" style={{ color: 'var(--text-secondary)' }}>
 <JargonTip term="portfolio health" inline>Portfolio Health</JargonTip>
 </p>
 <div className="flex items-baseline justify-center gap-1">
 <span className="text-5xl font-black" style={scoreColor(ps.avg)}>{ps.avg}</span>
 <span className="text-xl font-bold" style={{ color: 'var(--text-secondary)' }}>/10</span>
 </div>
 <div className="mt-2 flex items-center justify-center gap-2">
 <span className="text-lg">{healthEmoji(ps.avg)}</span>
 <span className="text-sm font-extrabold" style={scoreColor(ps.avg)}>{healthLabel(ps.avg)}</span>
 </div>
 <p className="text-sm mt-2" style={{ color: 'var(--text-secondary)' }}>across <span className="font-bold">{ps.fund_count}</span> funds</p>
 <div className="mt-3 mx-auto w-4/5 h-2.5 rounded-full overflow-hidden" style={{ backgroundColor: 'var(--card-bg)' }}>
 <div className={`h-full rounded-full transition-all ${ps.avg >= 7 ? 'bg-green-500' : ps.avg >= 5 ? 'bg-amber-500' : 'bg-red-500'}`}
 style={{ width: `${(ps.avg / 10) * 100}%` }} />
 </div>
 </div>

 {/* Best Performer — Highlight Card */}
 <div className="rounded-2xl border p-6 shadow-md relative overflow-hidden flex flex-col" style={{ borderColor: 'rgba(22,163,74,0.25)', background: 'linear-gradient(to bottom right, rgba(22,163,74,0.06), rgba(16,185,129,0.06))' }}>
 <div className="absolute -top-2 -right-2 text-5xl opacity-10 select-none">🏆</div>
 <div className="flex items-center gap-2 mb-3">
 <span className="text-xl">🏆</span>
 <p className="text-sm font-bold uppercase tracking-widest " style={{ color: '#15803d' }}>Top Performer</p>
 </div>
 <p className="text-base font-bold leading-snug mb-3 flex-1" title={ps.best_fund} style={{ color: 'var(--text-primary)' }}>{ps.best_fund}</p>
 <div className="flex items-baseline gap-2">
 <span className="inline-flex items-center gap-1 rounded-xl px-4 py-2" style={{ backgroundColor: 'rgba(22,163,74,0.1)' }}>
 <span className="text-2xl font-black" style={{ color: '#15803d' }}>{ps.best_score}</span>
 <span className="text-sm font-bold text-green-500">/10</span>
 </span>
 <span className="text-sm font-semibold ml-1" style={{ color: '#16a34a' }}>⚡ ML Score</span>
 </div>
 </div>

 {/* Weakest fund — action follows the same 4.5 replacement threshold as the backend */}
 <div className="rounded-2xl border p-6 shadow-md relative overflow-hidden flex flex-col" style={{ borderColor: weakest.borderColor, background: weakest.background }}>
 <div className="absolute -top-2 -right-2 text-5xl opacity-10 select-none">{weakest.icon}</div>
 <div className="flex items-center gap-2 mb-3">
 <span className="text-xl">{weakest.icon}</span>
 <p className="text-sm font-bold uppercase tracking-widest " style={{ color: weakest.color }}>{weakest.label}</p>
 </div>
 <p className="text-base font-bold leading-snug mb-3 flex-1" title={ps.worst_fund} style={{ color: 'var(--text-primary)' }}>{ps.worst_fund}</p>
 <div className="flex items-baseline gap-2">
 <span className="inline-flex items-center gap-1 rounded-xl px-4 py-2" style={{ backgroundColor: weakest.badgeBackground }}>
 <span className="text-2xl font-black" style={{ color: weakest.scoreColor }}>{ps.worst_score}</span>
 <span className={`text-sm font-bold ${weakest.scoreClass}`}>/10</span>
 </span>
 <span className="text-sm font-semibold ml-1" style={{ color: weakest.color }}>{weakest.action}</span>
 </div>
 </div>
 </div>
 )}

 {/* Optimization + Redundancy Row */}
 {(opt || red) && (
 <div className={`grid gap-4 ${opt && red ? 'sm:grid-cols-2' : ''} items-stretch`}>
 {/* Sharpe Optimization */}
 {opt && (
 <div className="rounded-2xl border p-6 shadow-md overflow-hidden relative flex flex-col" style={{ borderColor: 'rgba(99,102,241,0.25)', background: 'linear-gradient(to bottom right, rgba(99,102,241,0.06), rgba(147,51,234,0.06))' }}>
 <div className="absolute -top-3 -right-3 text-6xl opacity-10 select-none">📐</div>
 <div className="flex items-center gap-2 mb-2">
 <span className="text-xl">📐</span>
 <p className="text-sm font-bold uppercase tracking-widest " style={{ color: 'var(--accent)' }}>
 <JargonTip term="sharpe ratio" inline>Optimization Potential</JargonTip>
 </p>
 </div>
 <p className="text-sm mb-4 leading-relaxed" style={{ color: 'var(--text-secondary)' }}>
 How much more return you could earn <strong>per unit of risk</strong> by rebalancing. Higher is better — above 1.0 is good, above 2.0 is excellent.
 </p>
 {/* Sharpe comparison */}
 <div className="flex items-stretch gap-3 mb-4 flex-1">
 <div className="flex-1 bg-white/70 rounded-xl px-4 py-4 text-center border border-gray-200 flex flex-col justify-center">
 <p className="text-sm font-semibold uppercase mb-1" style={{ color: 'var(--text-secondary)' }}>Your Portfolio</p>
 <p className="text-3xl font-black" style={{ color: 'var(--text-secondary)' }}>{opt.current_sharpe}</p>
 <p className="text-xs mt-1" style={{ color: 'var(--text-secondary)' }}>risk-adjusted score</p>
 </div>
 <div className="flex flex-col items-center justify-center gap-1 px-1">
 <span className="text-indigo-400 text-3xl font-bold">→</span>
 <span className="rounded-full border px-3 py-1 text-sm font-extrabold" style={{ backgroundColor: 'rgba(22,163,74,0.1)', borderColor: 'rgba(22,163,74,0.25)', color: '#15803d' }}>
 +{opt.improvement}
 </span>
 </div>
 <div className="flex-1 rounded-xl px-4 py-4 text-center border flex flex-col justify-center" style={{ backgroundColor: 'rgba(99,102,241,0.1)', borderColor: 'rgba(99,102,241,0.25)' }}>
 <p className="text-sm font-semibold text-indigo-400 uppercase mb-1">After Rebalance</p>
 <p className="text-3xl font-black" style={{ color: 'var(--accent)' }}>{opt.optimal_sharpe}</p>
 <p className="text-xs text-indigo-500 mt-1">achievable score</p>
 </div>
 </div>
 {/* What this means */}
 <div className="space-y-2 mt-auto">
 <p className="text-xs font-semibold text-indigo-400 uppercase tracking-wide mb-1">What changes after rebalancing?</p>
 <div className="flex items-center justify-between rounded-lg border px-4 py-2.5" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'rgba(22,163,74,0.2)' }}>
 <span className="text-sm font-semibold" style={{ color: 'var(--text-secondary)' }}>📈 Your annual return could be</span>
 <span className="text-base font-extrabold" style={{ color: '#15803d' }}>~{opt.expected_return}% / year</span>
 </div>
 <div className="flex items-center justify-between rounded-lg border px-4 py-2.5" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'rgba(245,158,11,0.2)' }}>
 <span className="text-sm font-semibold" style={{ color: 'var(--text-secondary)' }}>⚖️ With portfolio volatility of</span>
 <span className="text-base font-extrabold" style={{ color: '#d97706' }}>~{opt.expected_risk}%</span>
 </div>
 <p className="text-xs mt-1" style={{ color: 'var(--text-secondary)' }}>💡 Lower volatility = smoother ride. See "Rebalancing" section below for specific changes.</p>
 </div>
 </div>
 )}

 {/* Redundancy Alert */}
 {red && (
 <div className="rounded-2xl border p-6 shadow-md overflow-hidden relative flex flex-col" style={{ borderColor: 'rgba(245,158,11,0.25)', background: 'linear-gradient(to bottom right, rgba(245,158,11,0.06), rgba(234,179,8,0.06))' }}>
 <div className="absolute -top-3 -right-3 text-6xl opacity-10 select-none">🔄</div>
 <div className="flex items-center gap-2 mb-2">
 <span className="text-xl">🔄</span>
 <p className="text-sm font-bold uppercase tracking-widest " style={{ color: '#92400e' }}>
 <JargonTip term="correlation" inline>Redundant Holdings</JargonTip>
 </p>
 </div>
 <p className="text-sm mb-4 leading-relaxed" style={{ color: 'var(--text-secondary)' }}>
 These fund pairs invest in <strong>very similar stocks</strong>. Holding both means you pay double fees for nearly the same returns — consider keeping just one from each pair.
 </p>
 <div className="flex items-center gap-3 mb-4">
 <span className="inline-flex items-center gap-2 rounded-xl px-5 py-3 border" style={{ backgroundColor: 'rgba(245,158,11,0.1)', borderColor: 'rgba(245,158,11,0.25)' }}>
 <span className="text-3xl font-black" style={{ color: '#92400e' }}>{red.count}</span>
 <span className="text-sm font-bold" style={{ color: '#d97706' }}>pair{red.count > 1 ? 's' : ''} found</span>
 </span>
 <span className="text-sm" style={{ color: 'var(--text-secondary)' }}>&gt;85% overlap in holdings</span>
 </div>
 {red.pairs?.length > 0 && (
 <div className="space-y-2 flex-1">
 {red.pairs.slice(0, 3).map((p, i) => (
 <div key={i} className="flex items-center gap-2 rounded-xl border px-4 py-3" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'rgba(245,158,11,0.2)' }}>
 <span className="text-sm font-bold truncate flex-1 min-w-0" title={p.fund_a} style={{ color: 'var(--text-primary)' }}>{p.fund_a}</span>
 <span className="text-amber-400 text-xl shrink-0">↔</span>
 <span className="text-sm font-bold truncate flex-1 min-w-0" title={p.fund_b} style={{ color: 'var(--text-primary)' }}>{p.fund_b}</span>
 <span className="shrink-0 rounded-full px-3 py-1 text-sm font-extrabold" style={{ backgroundColor: 'rgba(245,158,11,0.15)', color: '#92400e' }}>{p.similarity}%</span>
 </div>
 ))}
 <p className="text-xs mt-1" style={{ color: 'var(--text-secondary)' }}>The % shows how similar their stock picks are. Above 85% means near-identical.</p>
 </div>
 )}
 <p className="text-sm mt-3" style={{ color: 'var(--text-secondary)' }}>💡 Keep the one with better score or lower expense ratio. You won't lose diversification.</p>
 </div>
 )}
 </div>
 )}

 {/* AI Action Items */}
 {actions?.length > 0 && (
 <div className="rounded-2xl border p-6 shadow-md overflow-hidden relative" style={{ borderColor: 'rgba(147,51,234,0.25)', background: 'linear-gradient(to bottom right, rgba(147,51,234,0.06), rgba(192,38,211,0.06))' }}>
 <div className="absolute -top-3 -right-3 text-6xl opacity-10 select-none">🤖</div>
 <div className="flex items-center gap-2 mb-5">
 <span className="text-xl">🤖</span>
 <p className="text-base font-bold" style={{ color: '#7e22ce' }}>AI Action Items</p>
 <span className="ml-auto rounded-full px-3 py-1 text-sm font-extrabold" style={{ backgroundColor: 'rgba(147,51,234,0.15)', color: '#7e22ce' }}>{actions.length} items</span>
 </div>
 <div className="space-y-2.5">
 {actions.map((a, i) => (
 <div key={i} className="flex items-start gap-3 rounded-xl border px-5 py-3.5 text-sm hover:opacity-80 transition-colors" style={{ color: 'var(--text-primary)', backgroundColor: 'var(--card-bg)', borderColor: 'rgba(147,51,234,0.2)' }}>
 <span className="shrink-0 w-8 h-8 rounded-full flex items-center justify-center text-sm font-extrabold mt-0.5" style={{ backgroundColor: 'rgba(147,51,234,0.15)', color: '#7e22ce' }}>{i + 1}</span>
 <span className="leading-relaxed">{a}</span>
 </div>
 ))}
 </div>
 </div>
 )}

 {/* Action Plan — 3-step cards */}
 <div className="rounded-2xl border p-6 shadow-md overflow-hidden relative" style={{ borderColor: 'rgba(16,185,129,0.25)', background: 'linear-gradient(to right, rgba(16,185,129,0.06), rgba(20,184,166,0.06))' }}>
 <div className="absolute -top-3 -right-3 text-6xl opacity-10 select-none">📋</div>
 <div className="flex items-center gap-2 mb-5">
 <span className="text-xl">📋</span>
 <p className="text-base font-bold" style={{ color: '#047857' }}>Your Action Plan</p>
 </div>
 <div className="grid gap-4 sm:grid-cols-3 items-stretch">
 {[
 {
 step: 1, icon: weakest.icon, title: weakest.planTitle,
 body: ps?.worst_fund
  ? weakest.needsSwitch
   ? `Check "${ps.worst_fund.split(' ').slice(0, 3).join(' ')}…" in Explorer → consider switching to a top pick`
   : `Track "${ps.worst_fund.split(' ').slice(0, 3).join(' ')}…" in Explorer → no switch is indicated above the 4.5/10 replacement threshold`
  : 'Review your lowest-scoring fund against its category peers',
 colorStyle: { borderColor: weakest.borderColor, background: weakest.background },
 textColorStyle: { color: weakest.color },
 },
 {
 step: 2, icon: '💰', title: 'Optimize SIP',
 body: 'Scroll down to SIP Optimization → apply the suggested monthly allocation changes for better returns',
 colorStyle: { borderColor: 'rgba(99,102,241,0.25)', background: 'linear-gradient(to bottom right, rgba(99,102,241,0.06), rgba(59,130,246,0.06))' },
 textColorStyle: { color: 'var(--accent)' },
 },
 {
 step: 3, icon: '🔗', title: 'Reduce Redundancy',
 body: red?.count > 0 ? `Consolidate ${red.count} overlapping pair(s) — you're paying double fees for similar exposure` : 'Your funds have low overlap — good diversification! ✅',
 colorStyle: { borderColor: 'rgba(245,158,11,0.25)', background: 'linear-gradient(to bottom right, rgba(245,158,11,0.06), rgba(234,179,8,0.06))' },
 textColorStyle: { color: '#92400e' },
 },
 ].map((s) => (
 <div key={s.step} className={`rounded-xl border p-5 shadow-sm flex flex-col`} style={s.colorStyle}>
 <div className="flex items-center gap-2 mb-3">
 <span className="w-8 h-8 rounded-full border flex items-center justify-center text-base shadow-sm">{s.icon}</span>
 <span className="text-sm font-extrabold" style={s.textColorStyle}>Step {s.step}</span>
 </div>
 <p className="text-base font-bold mb-2" style={{ color: 'var(--text-primary)' }}>{s.title}</p>
 <p className="text-sm leading-relaxed flex-1" style={{ color: 'var(--text-secondary)' }}>{s.body}</p>
 </div>
 ))}
 </div>
 </div>
 </div>
 )
 })() : (
 <p className="leading-relaxed" style={{ color: 'var(--text-secondary)' }}>{data.summary}</p>
 )}
 </Section>
 )}


 {/* Top Fund Picks */}
 {data.top_picks && Object.keys(data.top_picks).length > 0 && (
 <Section title="Top Fund Picks by Category" tooltip="ML-scored recommendations from popular funds across Large Cap, Mid Cap, Small Cap, Flexi Cap, ELSS, Index, and Hybrid categories. Scored using historical NAV performance, risk metrics, and consistency.">
 <TopPicks picks={data.top_picks} />
 </Section>
 )}

 {/* New Fund Suggestions */}
 {!data.summary_data?.no_holdings && (
 <Section title="🎯 Fill Portfolio Gaps" tooltip="ML-scored fund recommendations to cover categories missing from your portfolio — like Large Cap, ELSS, Index, or Hybrid. These help diversify and reduce concentration risk.">
 <NewFundCards funds={data.new_fund_suggestions} />
 </Section>
 )}

 {/* SIP Optimization */}
 <Section title={<><JargonTip term="sip" inline>SIP</JargonTip> Optimization</>} tooltip="ML-driven SIP allocation optimized for your salary, committed budget, and financial goals. Shows how to redistribute your monthly SIPs for maximum impact.">
 <SIPOptimization items={data.sip_optimization} context={data.sip_context} rebalancing={data.rebalancing} />
 </Section>

 {/* Goal Progress Tracker */}
 <Section title="Goal Progress Tracker" tooltip="Tracks progress toward each financial goal with projected timelines.">
 <GoalProgress goals={data.goal_progress} />
 </Section>

 {/* Retirement Calculator */}
 <Section title="🏖️ Retirement Calculator" tooltip="Find out how much corpus you need to retire comfortably. Uses inflation-adjusted projections with your current savings and SIP rate.">
 <RetirementCalculator />
 </Section>

 {/* Behavioral Insights */}
 {data.behavioral_insights && data.behavioral_insights.insights?.length > 0 && (
 <Section title="🧠 Behavioral Insights" tooltip="Detects common investor biases like over-concentration, recency bias, herd mentality, and loss aversion that might be affecting your investment decisions.">
 <div className="mb-3 flex items-center gap-3">
 <span className="text-sm text-gray-400">Behavioral Score</span>
 <span className="rounded-full px-3 py-1 text-sm font-bold ${
 "
 style={
 data.behavioral_insights.overall_behavioral_score >= 7 ? { backgroundColor: 'rgba(22,163,74,0.1)', color: '#15803d' } :
 data.behavioral_insights.overall_behavioral_score >= 4 ? { backgroundColor: 'rgba(245,158,11,0.1)', color: '#92400e' } :
 { backgroundColor: 'rgba(220,38,38,0.1)', color: '#b91c1c' }
 }>
 {data.behavioral_insights.overall_behavioral_score?.toFixed?.(1) ?? '—'}/10
 </span>
 </div>
 {data.behavioral_insights.summary && (
 <p className="mb-4 text-sm leading-relaxed" style={{ color: 'var(--text-secondary)' }}>{data.behavioral_insights.summary}</p>
 )}
 <div className="grid gap-3 sm:grid-cols-2">
 {data.behavioral_insights.insights.map((insight, i) => (
 <div key={i} className="rounded-xl border p-4 ${
 "
 style={
 insight.severity === 'high' ? { borderColor: 'rgba(220,38,38,0.25)', backgroundColor: 'var(--page-bg)' } :
 insight.severity === 'medium' ? { borderColor: 'rgba(245,158,11,0.25)', backgroundColor: 'var(--page-bg)' } :
 { borderColor: 'rgba(59,130,246,0.25)', backgroundColor: 'var(--page-bg)' }
 }>
 <div className="mb-1 flex items-center gap-2">
 <span className="text-lg">{insight.severity === 'high' ? '🚨' : insight.severity === 'medium' ? '⚠️' : 'ℹ️'}</span>
 <span className="font-semibold" style={{ color: 'var(--text-primary)' }}>{insight.bias_type || insight.type || 'Insight'}</span>
 </div>
 <p className="text-sm" style={{ color: 'var(--text-secondary)' }}>{insight.description || insight.message}</p>
 {insight.suggestion && (
 <p className="mt-2 text-xs font-medium text-gray-400">💡 {insight.suggestion}</p>
 )}
 </div>
 ))}
 </div>
 </Section>
 )}

 {/* Tax Insights */}
 {data.tax_insights && (data.tax_insights.alerts?.length > 0 || data.tax_insights.projection) && (
 <Section title="💰 Tax Optimization" tooltip="Tax-smart insights based on current Indian tax rules. Shows LTCG/STCG alerts, holding period optimization, and tax-loss harvesting opportunities.">
 {data.tax_insights.alerts?.length > 0 && (
 <div className="mb-4 space-y-2">
 <h4 className="text-sm font-bold" style={{ color: 'var(--text-secondary)' }}>Tax Alerts</h4>
 {data.tax_insights.alerts.map((alert, i) => (
 <div key={i} className="flex items-start gap-3 rounded-lg border p-3 ${
 "
 style={
 alert.severity === 'Action' ? { borderColor: 'rgba(220,38,38,0.25)', backgroundColor: 'var(--page-bg)' } :
 alert.severity === 'Warning' ? { borderColor: 'rgba(245,158,11,0.25)', backgroundColor: 'var(--page-bg)' } :
 { borderColor: 'rgba(59,130,246,0.25)', backgroundColor: 'var(--page-bg)' }
 }>
 <span className="mt-0.5 text-lg">{alert.severity === 'Action' ? '🔴' : alert.severity === 'Warning' ? '🟡' : '🔵'}</span>
 <div>
 <p className="text-sm font-medium" style={{ color: 'var(--text-primary)' }}>{alert.fund_name || alert.scheme_name}</p>
 <p className="text-sm" style={{ color: 'var(--text-secondary)' }}>{alert.message}</p>
 {alert.potential_saving > 0 && (
 <p className="mt-1 text-xs font-bold " style={{ color: '#15803d' }}>Potential saving: {formatINR(alert.potential_saving)}</p>
 )}
 {alert.days_remaining > 0 && (
 <p className="mt-0.5 text-xs text-gray-400">{alert.days_remaining} days remaining</p>
 )}
 </div>
 </div>
 ))}
 </div>
 )}
 {data.tax_insights.projection && (
 <div className="rounded-xl p-4" style={{ background: 'linear-gradient(to right, rgba(99,102,241,0.06), rgba(147,51,234,0.06))' }}>
 <h4 className="mb-3 text-sm font-bold" style={{ color: 'var(--accent)' }}>Tax Projection (current rules)</h4>
 <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
 <div>
 <p className="text-xs text-gray-400">Estimated LTCG Tax</p>
 <p className="text-lg font-bold " style={{ color: 'var(--accent)' }}>{formatINR(data.tax_insights.projection.estimated_ltcg_tax)}</p>
 </div>
 <div>
 <p className="text-xs text-gray-400">Estimated STCG Tax</p>
 <p className="text-lg font-bold " style={{ color: '#d97706' }}>{formatINR(data.tax_insights.projection.estimated_stcg_tax)}</p>
 </div>
 <div>
 <p className="text-xs text-gray-400">LTCG Exemption Used</p>
 <p className="text-lg font-bold " style={{ color: '#15803d' }}>{formatINR(data.tax_insights.projection.ltcg_exemption_used)}</p>
 </div>
 <div>
 <p className="text-xs text-gray-400">Total Tax Estimate</p>
 <p className="text-lg font-bold " style={{ color: '#dc2626' }}>{formatINR(data.tax_insights.projection.total_estimated_tax)}</p>
 </div>
 </div>
 {data.tax_insights.projection.recommendations?.length > 0 && (
 <div className="mt-3 border-t pt-3" style={{ borderColor: 'rgba(99,102,241,0.25)' }}>
 <p className="mb-1 text-xs font-bold" style={{ color: 'var(--text-secondary)' }}>Recommendations</p>
 <ul className="list-disc pl-4 text-xs" style={{ color: 'var(--text-secondary)' }}>
 {data.tax_insights.projection.recommendations.map((r, i) => (
 <li key={i}>{r}</li>
 ))}
 </ul>
 </div>
 )}
 </div>
 )}
 {data.tax_insights.harvesting_opportunities?.length > 0 && (
 <div className="mt-4">
 <h4 className="mb-2 text-sm font-bold" style={{ color: 'var(--text-secondary)' }}>🌾 Tax-Loss Harvesting Opportunities</h4>
 {data.tax_insights.harvesting_opportunities.map((h, i) => (
 <div key={i} className="mb-2 rounded-lg border p-3" style={{ borderColor: 'rgba(22,163,74,0.25)', backgroundColor: 'var(--page-bg)' }}>
 <p className="text-sm font-medium" style={{ color: 'var(--text-primary)' }}>{h.fund_name}</p>
 <p className="text-sm" style={{ color: 'var(--text-secondary)' }}>{h.message || h.description}</p>
 {h.tax_saving > 0 && <p className="text-xs font-bold " style={{ color: '#15803d' }}>Estimated saving: {formatINR(h.tax_saving)}</p>}
 </div>
 ))}
 </div>
 )}
 </Section>
 )}

 {/* Tax Regime Comparison (F17) */}
 <details className="mt-6">
 <summary className="text-lg font-semibold cursor-pointer" style={{ color: 'var(--text-primary)' }}>💼 Tax Regime Comparison</summary>
 <div className="mt-3 p-4 border rounded-lg" style={{ borderColor: 'var(--border-primary)', backgroundColor: 'var(--card-bg)' }}>
 <div className="grid grid-cols-2 md:grid-cols-3 gap-3 mb-3">
 {[["annual_income","Annual Income"],["elss_investment","ELSS Investment"],["other_80c","Other 80C"],["hra","HRA"],["home_loan_interest","Home Loan Interest"],["nps_80ccd","NPS (80CCD)"]].map(([k,l]) => (
 <div key={k}><label className="text-xs" style={{ color: 'var(--text-secondary)' }}>{l}</label>
 <input type="number" value={taxForm[k]} onChange={e => setTaxForm({...taxForm, [k]: +e.target.value})}
 aria-label={l} className="w-full p-2 border rounded" style={{ borderColor: 'var(--border-primary)', backgroundColor: 'var(--card-bg)', color: 'var(--text-primary)' }} /></div>
 ))}
 </div>
 <button onClick={runTaxCompare} className="bg-blue-600 text-white px-4 py-2 rounded hover:bg-blue-700">Compare Regimes</button>
 {taxRegime && (
 <div className="mt-4">
 <div className="grid grid-cols-2 gap-4 mb-3">
 <div className="p-4 rounded-lg border-2" style={taxRegime.recommendation === 'old' ? { borderColor: '#22c55e', backgroundColor: 'var(--page-bg)' } : { borderColor: 'var(--border-primary)', backgroundColor: 'var(--page-bg)' }}>
 <h4 className="font-bold" style={{ color: 'var(--text-primary)' }}>Old Regime</h4>
 <p className="text-2xl font-bold" style={{ color: 'var(--text-primary)' }}>₹{(taxRegime.old_regime?.tax ?? 0).toLocaleString('en-IN')}</p>
 <p className="text-sm" style={{ color: 'var(--text-secondary)' }}>Effective rate: {taxRegime.old_regime?.effective_rate}%</p>
 </div>
 <div className="p-4 rounded-lg border-2" style={taxRegime.recommendation === 'new' ? { borderColor: '#22c55e', backgroundColor: 'var(--page-bg)' } : { borderColor: 'var(--border-primary)', backgroundColor: 'var(--page-bg)' }}>
 <h4 className="font-bold" style={{ color: 'var(--text-primary)' }}>New Regime</h4>
 <p className="text-2xl font-bold" style={{ color: 'var(--text-primary)' }}>₹{(taxRegime.new_regime?.tax ?? 0).toLocaleString('en-IN')}</p>
 <p className="text-sm" style={{ color: 'var(--text-secondary)' }}>Effective rate: {taxRegime.new_regime?.effective_rate}%</p>
 </div>
 </div>
 <p className="text-sm p-3 rounded-lg" style={{ backgroundColor: 'var(--page-bg)', color: 'var(--text-primary)' }}>💡 {taxRegime.tip}</p>
 </div>
 )}
 </div>
 </details>

 <MarketDisclaimer compact />
 <SEBIDisclaimer compact />
 </div>
 )}
 </div>
 )
}
