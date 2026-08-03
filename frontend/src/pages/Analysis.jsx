import { useState, useEffect, useRef, useCallback, lazy, Suspense } from 'react'
import { useSessionState } from '../lib/useSessionState'
import { useAuth } from '../lib/AuthContext'
import {
 ResponsiveContainer, ScatterChart, Scatter, XAxis, YAxis, CartesianGrid,
 Tooltip as RTooltip, Legend, RadarChart, Radar, PolarGrid,
 PolarAngleAxis, PolarRadiusAxis,
} from 'recharts'
import api from '../lib/api'
import { trackAnalysisRun, trackSectionView, trackValueMoment, trackFunnelStep, bumpSessionEngagement } from '../lib/analytics'
import FundLink from '../components/FundLink'
import JargonTip from '../components/JargonTip'
import MarketDisclaimer from '../components/MarketDisclaimer'
import SEBIDisclaimer from '../components/SEBIDisclaimer'
import SEO from '../components/SEO'
import { COLORS } from '../components/analysis/analysisUtils'
import { Section } from '../components/analysis/Section'
import ReviewGate from '../components/ReviewGate'
import { shouldShowReviewGate } from '../lib/reviewGate'
import PaywallGate from '../components/PaywallGate'
import { isPaywallEnabled, canRunAnalysis, recordAnalysis } from '../lib/usageTracker'
import { exportReportPDF, exportTableCSV } from '../lib/exporters'
import { useToast } from '../lib/ToastContext'
import ScoringEngineNote from '../components/ScoringEngineNote'
import ForwardScenarioGrid from '../components/analysis/ForwardScenarioGrid'

// Lazy-loaded chart components
const SectorPie = lazy(() => import('../components/analysis/AnalysisCharts').then(m => ({ default: m.SectorPie })))
const MarketCapBar = lazy(() => import('../components/analysis/AnalysisCharts').then(m => ({ default: m.MarketCapBar })))
const RiskReturnScatter = lazy(() => import('../components/analysis/AnalysisCharts').then(m => ({ default: m.RiskReturnScatter })))
const CorrelationMatrix = lazy(() => import('../components/analysis/AnalysisCharts').then(m => ({ default: m.CorrelationMatrix })))
const DrawdownChart = lazy(() => import('../components/analysis/AnalysisCharts').then(m => ({ default: m.DrawdownChart })))
const RollingReturnsChart = lazy(() => import('../components/analysis/AnalysisCharts').then(m => ({ default: m.RollingReturnsChart })))

// Lazy-loaded section components
const GaugeScore = lazy(() => import('../components/analysis/AnalysisSections').then(m => ({ default: m.GaugeScore })))
const OverlapTable = lazy(() => import('../components/analysis/AnalysisSections').then(m => ({ default: m.OverlapTable })))
const GoalCards = lazy(() => import('../components/analysis/AnalysisSections').then(m => ({ default: m.GoalCards })))
const FundAssessments = lazy(() => import('../components/analysis/AnalysisSections').then(m => ({ default: m.FundAssessments })))
const CorrelationSection = lazy(() => import('../components/analysis/AnalysisSections').then(m => ({ default: m.CorrelationSection })))
const EffectiveDiversification = lazy(() => import('../components/analysis/AnalysisSections').then(m => ({ default: m.EffectiveDiversification })))
const RedundantFunds = lazy(() => import('../components/analysis/AnalysisSections').then(m => ({ default: m.RedundantFunds })))
const CostManagerInsights = lazy(() => import('../components/analysis/AnalysisSections').then(m => ({ default: m.CostManagerInsights })))
const MarketIntelligence = lazy(() => import('../components/analysis/AnalysisSections').then(m => ({ default: m.MarketIntelligence })))

const LazyFallback = <div className="animate-pulse rounded-xl h-32" style={{ backgroundColor: 'var(--card-bg)' }} />

const healthScoreBandLabel = (recommendation) => ({
 'Strong Buy': 'Highest score band',
 Buy: 'High score band',
 Hold: 'Middle score band',
 Underweight: 'Lower score band',
 Avoid: 'Lowest score band',
}[recommendation] || 'Score unavailable')

export default function Analysis() {
 const { success: toastSuccess, error: toastError } = useToast()
 const { user, profile, guestId } = useAuth()
 const showToastMsg = (msg, type) => (type === 'error' ? toastError(msg) : toastSuccess(msg))
 const cacheOwner = user?.uid || user?.id || profile?.id || guestId || localStorage.getItem('guestId') || 'guest'
 const [data, setData] = useSessionState('analysis_data', null, cacheOwner)
 const [loading, setLoading] = useState(false)
 const [error, setError] = useState(null)
 const [mlData, setMlData] = useSessionState('analysis_mlData', null, cacheOwner)
 const [mlLoading, setMlLoading] = useState(false)
 const [mlError, setMlError] = useState(null)
 const [anomalyModal, setAnomalyModal] = useState(null) // { fundName, anomalies[] }
 const [newsData, setNewsData] = useSessionState('analysis_newsData', null, cacheOwner)
 const [newsLoading, setNewsLoading] = useState(false)
 const [newsCooldown, setNewsCooldown] = useState(false)
 const [showReviewGate, setShowReviewGate] = useState(false)
 const [showPaywall, setShowPaywall] = useState(false)

 useEffect(() => {
 ['analysis_data', 'analysis_mlData', 'analysis_newsData', 'analysis_user_id']
 .forEach((key) => sessionStorage.removeItem(key))
 }, [])

 // What-If Simulator (F06)
 const [whatIf, setWhatIf] = useState(null)
 const [whatIfForm, setWhatIfForm] = useState({ action: 'add_sip', amount: 5000, duration_years: 5 })
 const [whatIfLoading, setWhatIfLoading] = useState(false)

 // SWP & Retirement calculators removed from UI (kept in backend for later)

 // Factor Analysis (F19)
 const [factors, setFactors] = useState(null)
 const [factorsLoading, setFactorsLoading] = useState(false)
 const fetchFactors = async () => {
 setFactorsLoading(true)
 try { const res = await api.post('/analysis/factor-analysis'); setFactors(res.data) }
 catch { setFactors({ error: 'Could not load factor analysis.' }) }
 finally { setFactorsLoading(false) }
 }

 // Portfolio DNA (i21)
 const [dna, setDna] = useState(null)
 const [dnaLoading, setDnaLoading] = useState(false)
 const fetchDNA = async () => {
 setDnaLoading(true)
 try { const res = await api.post('/analysis/portfolio-dna'); setDna(res.data) }
 catch { setDna({ error: 'Could not load portfolio DNA.' }) }
 finally { setDnaLoading(false) }
 }

 // Tax Regime Comparison
 const [taxRegime, setTaxRegime] = useState(null)
 const [taxRegimeLoading, setTaxRegimeLoading] = useState(false)
 const [taxRegimeForm, setTaxRegimeForm] = useState({ annual_income: 1200000, elss_investment: 150000, other_80c: 0, hra: 0, home_loan_interest: 0 })
 const runTaxRegime = async () => {
 setTaxRegimeLoading(true)
 try { const res = await api.post('/analysis/tax-regime-comparison', taxRegimeForm); setTaxRegime(res.data) }
 catch { setTaxRegime({ error: 'Could not compare tax regimes.' }) }
 finally { setTaxRegimeLoading(false) }
 }

 // Capital Gains
 const [capitalGains, setCapitalGains] = useState(null)
 const [capitalGainsErr, setCapitalGainsErr] = useState(null)
 const [capitalGainsLoading, setCapitalGainsLoading] = useState(false)
 const fetchCapitalGains = async () => {
 setCapitalGainsLoading(true)
 try { setCapitalGainsErr(null); const res = await api.post('/analysis/capital-gains', { fy: '2025-26' }); setCapitalGains(res.data) }
 catch (err) { setCapitalGainsErr(err.response?.data?.detail || 'Failed to load capital gains') }
 finally { setCapitalGainsLoading(false) }
 }

 // Exit Load
 const [exitLoad, setExitLoad] = useState(null)
 const [exitLoadErr, setExitLoadErr] = useState(null)
 const [exitLoadLoading, setExitLoadLoading] = useState(false)
 const fetchExitLoad = async () => {
 setExitLoadLoading(true)
 try { setExitLoadErr(null); const res = await api.post('/analysis/exit-load'); setExitLoad(res.data) }
 catch (err) { setExitLoadErr(err.response?.data?.detail || 'Failed to load exit load data') }
 finally { setExitLoadLoading(false) }
 }

 // Portfolio Health Check
 const [healthData, setHealthData] = useState(null)
 const [healthLoading, setHealthLoading] = useState(false)
 const fetchHealth = async () => {
 setHealthLoading(true)
 try { const res = await api.post('/analysis/portfolio-health'); setHealthData(res.data) }
 catch { setHealthData({ error: 'Could not run health check. Add holdings first.' }) }
 finally { setHealthLoading(false) }
 }

 const runWhatIf = async () => {
 setWhatIfLoading(true)
 try {
 const res = await api.post('/analysis/what-if', whatIfForm)
 setWhatIf(res.data)
 } catch (err) { /* handled by UI */ } finally { setWhatIfLoading(false) }
 }

 // Progress tracking
 const [aiProgress, setAiProgress] = useState({ pct: 0, step: '', detail: '', done: false })
 const [mlProgress, setMlProgress] = useState({ pct: 0, step: '', detail: '', done: false })
 const [completedSteps, setCompletedSteps] = useState([])
 const [mlCompletedSteps, setMlCompletedSteps] = useState([])

 // Track active EventSource connections for cleanup
 const activeSSERef = useRef([])

 // Cleanup all SSE connections on unmount
 useEffect(() => {
 return () => {
 activeSSERef.current.forEach(es => { try { es.close() } catch (_) { /* ignore */ } })
 activeSSERef.current = []
 }
 }, [])

 const listenSSE = (url, onProgress, onResult, onError, stepsRef, authParam = '') => {
 return new Promise(async (resolve) => {
 const apiBase = import.meta.env.VITE_API_BASE_URL || '/api'
 const evtSource = new EventSource(`${apiBase}${url}${authParam}`)
 activeSSERef.current.push(evtSource)
 let lastStep = ''

 // Timeout: close if no data within 180 seconds
 let inactivityTimer = setTimeout(() => {
 onError('Analysis timed out — server may be overloaded. Please retry.')
 evtSource.close()
 resolve()
 }, 180000)

 const resetTimer = () => {
 clearTimeout(inactivityTimer)
 inactivityTimer = setTimeout(() => {
 onError('Analysis timed out — server may be overloaded. Please retry.')
 evtSource.close()
 resolve()
 }, 180000)
 }

 const cleanup = () => {
 clearTimeout(inactivityTimer)
 activeSSERef.current = activeSSERef.current.filter(es => es !== evtSource)
 }

 evtSource.addEventListener('progress', (e) => {
 resetTimer()
 const d = JSON.parse(e?.data || '{}')
 onProgress(d)
 if (d.step !== lastStep && lastStep) {
 stepsRef(prev => [...prev, lastStep])
 }
 lastStep = d.step
 })
 evtSource.addEventListener('result', (e) => {
 onResult(JSON.parse(e?.data || '{}'))
 if (lastStep) stepsRef(prev => [...prev, lastStep])
 evtSource.close()
 cleanup()
 resolve()
 })
 evtSource.addEventListener('error', (e) => {
 try {
 const d = JSON.parse(e?.data || '{}')
 onError(d.message || 'Analysis failed')
 } catch (err) {
 onError('Connection lost — analysis may still be running.')
 }
 evtSource.close()
 cleanup()
 resolve()
 })
 evtSource.onerror = () => {
 evtSource.close()
 cleanup()
 resolve()
 }
 })
 }

 const runAnalysis = async () => {
 // Close any existing SSE connections before starting new ones
 activeSSERef.current.forEach(es => { try { es.close() } catch (_) { /* ignore */ } })
 activeSSERef.current = []

 setLoading(true)
 setMlLoading(true)
 setError(null)
 setMlError(null)
 setData(null)
 setMlData(null)
 setAiProgress({ pct: 0, step: 'Starting…', detail: 'Connecting to server…', done: false })
 setMlProgress({ pct: 0, step: 'Starting…', detail: 'Connecting to server…', done: false })
 setCompletedSteps([])
 setMlCompletedSteps([])

 // Fetch market intelligence in parallel
 setNewsLoading(true)
 api.get('/analysis/market-intelligence').then(res => {
 setNewsData(res.data)
 }).catch(() => { /* market intelligence optional */ }).finally(() => setNewsLoading(false))

 // Fetch SSE auth tokens once for both streams (prevents split auth)
 // SECURITY: only the single-use, server-issued sse_token is used in the URL.
 // We never put the guest ID in the query string — it would leak the credential
 // via access logs / browser history / Referer headers (a data-leak vector).
 const authParams = []
 for (let i = 0; i < 2; i++) {
 try {
 const tokenRes = await api.post('/auth/sse-token')
 if (tokenRes.data?.sse_token) {
 authParams.push(`?sse_token=${encodeURIComponent(tokenRes.data.sse_token)}`)
 continue
 }
 } catch { /* fall through */ }
 authParams.push('')
 }

 await Promise.allSettled([
 listenSSE('/analysis/portfolio-stream',
 (d) => setAiProgress({ pct: d.pct, step: d.step, detail: d.detail, done: d.pct >= 100 }),
 (result) => { setData(result); setLoading(false); trackAnalysisRun(result?.fund_assessments?.length ?? 0); trackFunnelStep('analysis_run', { fund_count: result?.fund_assessments?.length ?? 0 }); trackValueMoment('analysis_complete', { fund_count: result?.fund_assessments?.length ?? 0 }); bumpSessionEngagement() },
 (msg) => { setError(msg); setLoading(false) },
 setCompletedSteps,
 authParams[0],
 ),
 listenSSE('/analysis/ml-portfolio-stream',
 (d) => setMlProgress({ pct: d.pct, step: d.step, detail: d.detail, done: d.pct >= 100 }),
 (result) => { setMlData(result); setMlLoading(false) },
 (msg) => { setMlError(msg); setMlLoading(false) },
 setMlCompletedSteps,
 authParams[1],
 ),
 ])

 setLoading(false)
 setMlLoading(false)
 }

 const handleRunAnalysis = () => {
 // Scroll to top on re-click
 window.scrollTo({ top: 0, behavior: 'smooth' })
 const main = document.querySelector('main')
 if (main) main.scrollTo({ top: 0, behavior: 'smooth' })
 // Paywall check (behind feature flag)
 if (isPaywallEnabled() && !canRunAnalysis()) {
 setShowPaywall(true)
 return
 }
 if (shouldShowReviewGate()) {
 setShowReviewGate(true)
 } else {
 if (isPaywallEnabled()) recordAnalysis()
 runAnalysis()
 }
 }

 const combinedPct = Math.round(((aiProgress.pct || 0) + (mlProgress.pct || 0)) / 2)
 const isRunning = loading || mlLoading

 // Build fund-score rows from whichever engine produced data (ML preferred).
 const buildScoreRows = () => {
 const src = mlData?.fund_scores || data?.fund_assessments || []
 return src.map((f) => {
 const sc = f.ml_score || f.score || {}
 return [
 f.scheme_name || f.scheme_code || '',
 f.category || '',
 sc.overall != null ? Number(sc.overall).toFixed(1) : '',
 sc.verdict || '',
 sc.returns != null ? Number(sc.returns).toFixed(1) : '',
 sc.risk != null ? Number(sc.risk).toFixed(1) : '',
 sc.consistency != null ? Number(sc.consistency).toFixed(1) : '',
 f.risk_profile?.classification || '',
 ]
 })
 }

 const handleExportCSV = () => {
 try {
 const rows = buildScoreRows()
 if (!rows.length) { showToastMsg('Run an analysis first', 'error'); return }
 exportTableCSV(`portfolio_analysis_${new Date().toISOString().slice(0,10)}.csv`,
 ['Fund', 'Category', 'Score /10', 'Verdict', 'Returns', 'Risk', 'Consistency', 'Risk Profile'], rows)
 } catch { showToastMsg('CSV export failed', 'error') }
 }

 const handleExportPDF = () => {
 try {
 const rows = buildScoreRows()
 const hs = healthData?.health_score
 const cards = hs != null
 ? `<div class="cards"><div class="card"><div class="label">Portfolio Health</div><div class="value">${hs}/100</div></div><div class="card"><div class="label">Funds Analyzed</div><div class="value">${rows.length}</div></div></div>`
 : ''
 const body = `${cards}<h2>Fund Scores</h2><table><thead><tr><th>Fund</th><th>Category</th><th class="num">Score</th><th>Verdict</th><th class="num">Ret</th><th class="num">Risk</th><th class="num">Cons</th></tr></thead><tbody>${
 rows.map(r => `<tr><td>${r[0]}</td><td>${r[1]}</td><td class="num">${r[2]}</td><td>${r[3]}</td><td class="num">${r[4]}</td><td class="num">${r[5]}</td><td class="num">${r[6]}</td></tr>`).join('') || '<tr><td colspan="7">Run an analysis first</td></tr>'
 }</tbody></table>`
 exportReportPDF('Portfolio Health Check — Mutual Fund Assessor', body, 'Portfolio Health Check')
 } catch { showToastMsg('PDF export failed', 'error') }
 }

 return (
 <div className="space-y-6 max-w-7xl mx-auto">
 <SEO path="/analysis" />
 {showReviewGate && (
 <ReviewGate
 trigger="analysis"
 onComplete={() => { setShowReviewGate(false); if (isPaywallEnabled()) recordAnalysis(); runAnalysis() }}
 />
 )}
 {showPaywall && (
 <PaywallGate
 feature="analysis"
 onUnlock={() => { setShowPaywall(false); recordAnalysis(); runAnalysis() }}
 onSkip={() => { setShowPaywall(false); recordAnalysis(); runAnalysis() }}
 />
 )}
 <div className="rounded-2xl bg-gradient-to-r from-indigo-600 via-purple-600 to-pink-500 px-8 py-6 shadow-lg relative overflow-hidden">
 <div className="absolute inset-0 opacity-10">
 <div className="absolute -top-10 -right-10 w-40 h-40 rounded-full bg-white/30" />
 <div className="absolute -bottom-6 -left-6 w-28 h-28 rounded-full bg-white/20" />
 </div>
 <div className="relative flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
 <div>
 <h1 className="text-3xl font-extrabold text-white tracking-tight">📊 Health Check</h1>
 <p className="mt-1 text-white/80 text-sm font-medium">Deep dive into your portfolio — risk, returns, diversification & smart insights.</p>
 </div>
 <div className="flex gap-2 flex-wrap">
 <button onClick={handleRunAnalysis} disabled={isRunning}
 className="rounded-xl px-6 py-3 text-sm font-bold shadow-lg disabled:opacity-50 transition-all"
 style={{ backgroundColor: 'var(--card-bg)', color: 'var(--text-primary)' }}>
 {isRunning ? '⏳ Analyzing…' : '🚀 Run Full Analysis'}
 </button>
 {(data || mlData) && (
 <>
 <button onClick={handleExportCSV}
 className="rounded-xl bg-white/20 backdrop-blur px-4 py-3 text-sm font-bold text-white hover:bg-white/30 dark:hover:bg-gray-600/30 transition-all">
 📄 Download CSV
 </button>
 <button onClick={handleExportPDF}
 className="rounded-xl bg-white/20 backdrop-blur px-4 py-3 text-sm font-bold text-white hover:bg-white/30 dark:hover:bg-gray-600/30 transition-all">
 🧾 Export PDF
 </button>
 </>
 )}
 </div>
 </div>
 </div>

 <MarketDisclaimer />

 {isRunning && (
 <div className="rounded-2xl border-2 shadow-xl overflow-hidden" style={{ backgroundColor: 'var(--card-bg)' }}>
 {/* Hero header */}
 <div className="bg-gradient-to-r from-indigo-600 via-purple-600 to-pink-500 px-8 py-5 relative overflow-hidden">
 <div className="absolute inset-0 opacity-20">
 <div className="absolute -top-10 -right-10 w-40 h-40 rounded-full bg-white/20 animate-pulse" />
 <div className="absolute -bottom-8 -left-8 w-32 h-32 rounded-full bg-white/15 animate-pulse" style={{ animationDelay: '1s' }} />
 </div>
 <div className="relative flex items-center justify-between">
 <div className="flex items-center gap-4">
 <div className="relative">
 <div className="h-12 w-12 rounded-full border-[3px] border-white/30 border-t-white animate-spin" />
 <span className="absolute inset-0 flex items-center justify-center text-xl">🔬</span>
 </div>
 <div>
 <h3 className="font-extrabold text-white text-xl tracking-tight">Deep Analysis Running</h3>
 <p className="text-white/80 text-sm font-medium">AI + ML pipelines running in parallel</p>
 </div>
 </div>
 <div className="text-right">
 <div className="text-3xl font-black text-white">{combinedPct}%</div>
 <p className="text-white/60 text-xs font-medium">complete</p>
 </div>
 </div>
 {/* Overall progress */}
 <div className="relative mt-4 h-3 w-full rounded-full bg-white/20 overflow-hidden">
 <div className="h-full rounded-full bg-white/90 transition-all duration-500 ease-out"
 style={{ width: `${combinedPct}%` }} />
 </div>
 </div>

 {/* Two-column progress */}
 <div className="grid gap-5 md:grid-cols-2 p-6">
 {/* AI Analysis track */}
 <div className={`rounded-xl border-2 p-5 transition-all ${aiProgress.done ? 'border-green-300 bg-green-50/50' : ' bg-gradient-to-br from-indigo-50 to-white'}`}>
 <div className="flex items-center gap-3 mb-4">
 {aiProgress.done
 ? <span className="flex h-8 w-8 items-center justify-center rounded-full text-lg font-bold">✓</span>
 : <div className="h-8 w-8 animate-spin rounded-full border-[3px] border-t-indigo-600" />}
 <h4 className="font-extrabold text-lg" style={{ color: 'var(--text-primary)' }}>🤖 AI Analysis</h4>
 <span className={`ml-auto text-sm font-black ${aiProgress.done ? '' : 'text-indigo-400'}`}>{aiProgress.pct}%</span>
 </div>
 <div className="h-2.5 w-full rounded-full mb-3 overflow-hidden shadow-inner" style={{ backgroundColor: 'var(--card-bg-hover)' }}>
 <div className={`h-full rounded-full transition-all duration-500 ${aiProgress.done ? 'bg-green-500' : 'bg-gradient-to-r from-indigo-500 to-blue-500'}`} style={{ width: `${aiProgress.pct}%` }} />
 </div>
 <p className="text-base font-bold" style={{ color: 'var(--text-primary)' }}>{aiProgress.step}</p>
 <p className="text-sm mt-1" style={{ color: 'var(--text-secondary)' }}>{aiProgress.detail}</p>
 {completedSteps.length > 0 && (
 <div className="mt-3 space-y-1.5 border-t border-gray-200 pt-3">
 {completedSteps.map((s, i) => (
 <div key={i} className="flex items-center gap-2 text-sm font-medium">
 <span className="text-green-500">✅</span> {s}
 </div>
 ))}
 </div>
 )}
 </div>

 {/* ML Analysis track */}
 <div className={`rounded-xl border-2 p-5 transition-all ${mlProgress.done ? 'border-green-300 bg-green-50/50' : 'border-purple-200 bg-gradient-to-br from-purple-50 to-white'}`}>
 <div className="flex items-center gap-3 mb-4">
 {mlProgress.done
 ? <span className="flex h-8 w-8 items-center justify-center rounded-full text-lg font-bold">✓</span>
 : <div className="h-8 w-8 animate-spin rounded-full border-[3px] border-purple-200 border-t-purple-600" />}
 <h4 className="font-extrabold text-lg" style={{ color: 'var(--text-primary)' }}>🧠 ML Analysis</h4>
 <span className={`ml-auto text-sm font-black ${mlProgress.done ? '' : 'text-purple-600'}`}>{mlProgress.pct}%</span>
 </div>
 <div className="h-2.5 w-full rounded-full mb-3 overflow-hidden shadow-inner" style={{ backgroundColor: 'var(--card-bg-hover)' }}>
 <div className={`h-full rounded-full transition-all duration-500 ${mlProgress.done ? 'bg-green-500' : 'bg-gradient-to-r from-purple-500 to-pink-500'}`} style={{ width: `${mlProgress.pct}%` }} />
 </div>
 <p className="text-base font-bold" style={{ color: 'var(--text-primary)' }}>{mlProgress.step}</p>
 <p className="text-sm mt-1" style={{ color: 'var(--text-secondary)' }}>{mlProgress.detail}</p>
 {mlCompletedSteps.length > 0 && (
 <div className="mt-3 space-y-1.5 border-t border-gray-200 pt-3">
 {mlCompletedSteps.map((s, i) => (
 <div key={i} className="flex items-center gap-2 text-sm font-medium">
 <span className="text-green-500">✅</span> {s}
 </div>
 ))}
 </div>
 )}
 </div>
 </div>

 <p className="pb-5 text-center text-sm font-medium" style={{ color: 'var(--text-secondary)' }}>
 ⚡ Both pipelines run <strong className="text-indigo-400">simultaneously</strong> — you're getting two analyses for the time of one.
 </p>
 </div>
 )}

 {error && (/no holdings/i.test(error) ? (
 <div className="rounded-2xl border-2 border-dashed p-10 text-center space-y-4" style={{ borderColor: 'var(--border-primary)', backgroundColor: 'var(--card-bg)' }}>
 <p className="text-5xl">📂</p>
 <h2 className="text-xl font-bold" style={{ color: 'var(--text-primary)' }}>No Holdings Found</h2>
 <p className="text-sm max-w-md mx-auto" style={{ color: 'var(--text-secondary)' }}>
 Add mutual fund holdings to your portfolio first — then come back here to run a full AI-powered analysis.
 </p>
 <a href="/portfolio"
 className="inline-block rounded-xl bg-indigo-600 px-8 py-3 text-sm font-bold text-white shadow-lg hover:bg-indigo-700 transition-all">
 📂 Go to Portfolio → Add Funds
 </a>
 </div>
 ) : (
 <div className="rounded-lg border bg-red-50 p-4 text-sm ">{error}</div>
 ))}

 {!data && !isRunning && (
 <div className="rounded-2xl border-2 border-dashed p-12 text-center" style={{ borderColor: 'var(--border-primary)' }}>
 <p className="text-4xl mb-4">📊</p>
 <h2 className="text-xl font-bold mb-2" style={{ color: 'var(--text-primary)' }}>Ready to Analyze Your Portfolio</h2>
 <p className="text-sm mb-6" style={{ color: 'var(--text-secondary)' }}>Click "Run Full Analysis" above to get AI-powered insights on diversification, risk, fund scores, and optimization suggestions.</p>
 <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>Analysis typically takes 30-60 seconds for the first run.</p>
 </div>
 )}

 {data && !isRunning && (
 <Suspense fallback={LazyFallback}>
 <div className="space-y-6">
 {/* Diversification Score */}
 <Section title="Portfolio Spread Score" icon="🎯" accentColor="indigo" subtitle="How well-diversified is your money? Higher score = better spread across fund types." tooltip="A quick 1–10 score showing how well your money is spread across different fund types, sectors, and market caps. Higher = better spread. This does NOT account for hidden overlaps between funds.">
 <GaugeScore score={data.diversification_score} />
 <details className="mt-3 rounded-xl border border-indigo-100 bg-indigo-50/40 px-4 py-3">
 <summary className="cursor-pointer text-sm font-semibold ">ℹ️ What does this score mean?</summary>
 <p className="mt-2 text-sm leading-relaxed" style={{ color: 'var(--text-secondary)' }}>
 Your Portfolio Health Score rates your portfolio on a scale of 0–10 based on diversification, risk-adjusted returns, and fund quality.
 {' '}<strong>8–10</strong>: Excellent — well-diversified with strong funds.
 {' '}<strong>5–7</strong>: Average — some improvements possible.
 {' '}<strong>Below 5</strong>: Needs attention — consider rebalancing.
 </p>
 </details>
 </Section>

 {/* Sector Allocation */}
 <Section title="Sector Allocation" icon="🏭" accentColor="emerald" subtitle="Which industries your money is invested in — helps spot if you're too concentrated in one area." tooltip="Weighted distribution of your portfolio across economic sectors.">
 <SectorPie sectors={data.sector_concentration?.sectors ?? data.sector_allocation} inferred={!!data.sector_concentration?.warnings?.some(w => w.includes('estimated'))} />
 {data.sector_concentration?.warnings?.length > 0 && (
 <div className="mt-3 space-y-1">
 {data.sector_concentration.warnings.map((w, i) => (
 <p key={i} className="text-sm font-semibold ">⚠️ {w}</p>
 ))}
 </div>
 )}
 </Section>

 {/* Correlation Heatmap */}
 {data.correlation_analysis && (
 <Section title={<><JargonTip term="correlation" inline>Correlation</JargonTip> Analysis</>} icon="📐" accentColor="purple" subtitle="Do your funds move together? If yes, you're not truly diversified even with multiple funds." tooltip="Correlation measures how similarly two funds move. High correlation (>85%) means funds behave alike, reducing diversification benefit. Low correlation (<30%) means funds complement each other well.">
 <CorrelationSection correlation={data.correlation_analysis} />
 </Section>
 )}

 {/* Effective Diversification */}
 {data.effective_funds && (
 <Section title="True Diversification" icon="🧩" accentColor="teal" subtitle="Out of your funds, how many are actually doing different things? Fewer effective funds = more overlap." tooltip="You may hold 8 funds, but if many move together, your real diversification is lower. This shows how many truly independent funds you effectively hold after removing overlap. Example: 8 funds held → 4.2 effective means ~4 of your funds are doing unique work.">
 <EffectiveDiversification effective={data.effective_funds} />
 </Section>
 )}

 {/* Redundant Funds */}
 {data.redundant_funds?.length > 0 && (
 <Section title="Redundant Funds" icon="⚠️" accentColor="red" subtitle="Funds that behave almost identically — you could drop one without losing diversification." tooltip="Funds that overlap significantly with another fund in your portfolio. Removing these can simplify your portfolio without reducing diversification.">
 <RedundantFunds redundant={data.redundant_funds} />
 </Section>
 )}

 {/* Market Cap Distribution */}
 <Section title="Market Cap Distribution" icon="📊" accentColor="blue" subtitle="How much of your money is in large, mid, and small companies." tooltip="Breakdown of holdings by company size — large, mid, and small cap.">
 <MarketCapBar distribution={data.market_cap_distribution} />
 </Section>

 {/* Risk-Return Profile */}
 <Section title="Risk-Return Profile" icon="⚡" accentColor="orange" subtitle="Each fund plotted by its risk vs. returns — top-left is the sweet spot (high return, low risk)." tooltip="Each fund plotted by its risk (standard deviation) vs. returns. Ideal funds are top-left (high return, low risk).">
 <RiskReturnScatter funds={data.risk_return_profile} />
 </Section>

 {/* Goal Alignment */}
 <Section title="Goal Progress Tracker" icon="🎯" accentColor="green" subtitle="Are your investments on track to meet your financial goals? Red = falling behind, green = on track." tooltip="Visual tracker showing how well your current portfolio and SIPs are projected to meet each financial goal, with actionable steps to close any gaps.">
 <GoalCards goals={data.goal_alignment} />
 </Section>

 {/* Individual Fund Assessments */}
 <Section title="Individual Fund Assessments" icon="🔍" accentColor="purple" subtitle="AI-generated report card for each fund — score, strengths, weaknesses, and future outlook." tooltip="AI-generated assessment for each fund including score, pros, cons, and outlook.">
 <FundAssessments assessments={data.fund_assessments} />
 </Section>

 {/* Cost & Manager Insights */}
 <Section title="Cost & Manager Insights" icon="💰" accentColor="rose" subtitle="How much are you paying in fees, and is too much of your money managed by one AMC?" tooltip="Analysis of your portfolio's expense ratios, fee impact, and fund manager/AMC concentration risk.">
 <CostManagerInsights costAssessment={data.cost_assessment} managerRisk={data.manager_risk} />
 </Section>
 </div>
 </Suspense>
 )}

 {/* ML Analysis Section */}
 {mlLoading && (
 <div className="flex items-center gap-3 rounded-xl border-2 border-purple-200 bg-gradient-to-r from-purple-50 to-pink-50 p-5 shadow-sm">
 <div className="h-6 w-6 animate-spin rounded-full border-[3px] border-purple-300 border-t-purple-600" />
 <div>
 <p className="text-base font-bold ">🧠 Quantitative Analysis in Progress</p>
 <p className="text-sm text-purple-600">Scoring, clustering, and testing portfolio sensitivities…</p>
 </div>
 </div>
 )}

 {mlError && !/no holdings/i.test(mlError) && <div className="rounded-lg border p-4 text-sm ">Quantitative Analysis: {mlError}</div>}

 {mlData && !mlLoading && (
 <Suspense fallback={LazyFallback}>
 <div className="space-y-6">
 <div className="rounded-2xl bg-gradient-to-r from-purple-600 to-indigo-600 px-6 py-4 shadow-md flex items-center gap-3">
 <span className="text-2xl">🧠</span>
 <div>
 <h2 className="text-xl font-extrabold text-white">Quantitative Analysis</h2>
 <p className="text-white/70 text-xs font-medium">Historical quality, risk, and conditional scenario analysis—kept separate from experimental projections.</p>
 </div>
 </div>

 {/* Fund Scores Table */}
 {mlData.fund_scores?.length > 0 && (
 <Section title="Fund Scores" icon="⚡" accentColor="indigo" subtitle="Each fund scored 1-10 by our ML engine on returns, risk, consistency, and cost." tooltip="Each fund scored 1-10 using our ML engine — analyzing returns, risk, consistency, cost, and quality metrics extracted from NAV history.">
 <ScoringEngineNote className="mb-3" />
 <div className="overflow-x-auto">
 <table className="w-full text-left text-sm">
 <thead className="bg-gradient-to-r from-indigo-600 to-purple-600 text-white text-xs font-bold uppercase tracking-wider">
 <tr>
 <th className="px-4 py-3">Fund</th>
 <th className="px-4 py-3 text-center">
 <span title="Overall ML score (1-10) combining returns, risk, consistency, cost & quality metrics">Score</span>
 </th>
 <th className="px-4 py-3 text-center">
 <span title="Returns sub-score: measures 1Y, 3Y, 5Y CAGR relative to category peers">Returns</span>
 </th>
 <th className="px-4 py-3 text-center">
 <span title="Risk sub-score: based on Sharpe ratio, Sortino ratio, max drawdown, and standard deviation">Risk</span>
 </th>
 <th className="px-4 py-3 text-center">
 <span title="Consistency sub-score: how reliably the fund delivers positive returns across rolling periods">Consistency</span>
 </th>
 <th className="px-4 py-3 text-center">
 <span title="Risk classification: Low, Medium, High, or Very High — based on volatility and drawdown analysis">Risk Profile</span>
 </th>
 <th className="px-4 py-3 text-center">
 <span title="Experimental, uncalibrated 3-month statistical projection from NAV history">Experimental 3M</span>
 </th>
 <th className="px-3 py-2 text-center">
 <span title="Experimental, uncalibrated 1-year statistical projection from NAV history">Experimental 1Y</span>
 </th>
 <th className="px-3 py-2 text-center">
 <span title="Unusual NAV patterns detected: abnormal single-day moves, volatility regime changes, or suspicious NAV gaps">Anomalies</span>
 </th>
 </tr>
 </thead>
 <tbody className="divide-y divide-gray-100">
 {mlData.fund_scores
 .sort((a, b) => (b.ml_score?.overall ?? 0) - (a.ml_score?.overall ?? 0))
 .map((f, i) => {
 const sc = f.ml_score
 const rp = f.risk_profile
 const fc3 = f.forecasts?.find((x) => x.horizon === '3M')
 const fc1y = f.forecasts?.find((x) => x.horizon === '1Y')
 const verdictClass = (v) =>
 v === 'Excellent' ? ' ' :
 v === 'Good' ? 'bg-emerald-100 text-emerald-700' :
 v === 'Average' ? ' text-yellow-800' :
 v === 'Below Average' ? 'bg-orange-100 ' :
 ' '
 const riskClass = (c) =>
 c === 'Low' ? ' ' :
 c === 'Medium' ? ' text-yellow-700' :
 c === 'High' ? 'bg-orange-100 ' :
 ' '
 const ProjectionCell = ({ fc, label }) => {
 if (!fc) return <span className="text-gray-300">—</span>
 const color = fc.predicted_return_pct >= 0 ? '' : ''
 const trendIcon = fc.trend === 'Bullish' ? '📈' : fc.trend === 'Bearish' ? '📉' : '➡️'
 const tip = `${label}: ${fc.predicted_return_pct >= 0 ? '+' : ''}${fc.predicted_return_pct.toFixed(1)}% (${fc.trend})\nUncalibrated simulation range: ${fc.confidence_low_pct.toFixed(1)}% to ${fc.confidence_high_pct.toFixed(1)}%`
 return (
 <span className={`text-sm font-bold ${color} cursor-default`} title={tip}>
 {trendIcon} {fc.predicted_return_pct >= 0 ? '+' : ''}{fc.predicted_return_pct.toFixed(1)}%
 </span>
 )
 }
 return (
 <tr key={i}>
 <td className="px-3 py-2">
 <FundLink name={f.scheme_name} schemeCode={f.scheme_code} className="font-medium max-w-[200px] truncate block" style={{ color: 'var(--text-primary)' }} />
 <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>{f.category}</p>
 </td>
 <td className="px-3 py-2 text-center">
 {sc ? (
 <span className={`rounded-full px-2 py-0.5 text-xs font-bold ${verdictClass(sc.verdict)}`}>
 {sc.overall?.toFixed(1)}
 </span>
 ) : '—'}
 </td>
 <td className="px-3 py-2 text-center text-xs font-medium">{sc?.returns?.toFixed(1) ?? '—'}</td>
 <td className="px-3 py-2 text-center text-xs font-medium">{sc?.risk?.toFixed(1) ?? '—'}</td>
 <td className="px-3 py-2 text-center text-xs font-medium">{sc?.consistency?.toFixed(1) ?? '—'}</td>
 <td className="px-3 py-2 text-center">
 {rp ? (
 <span className={`rounded-full px-2 py-0.5 text-xs font-bold ${riskClass(rp.classification)}`}>
 {rp.classification}
 </span>
 ) : '—'}
 </td>
 <td className="px-3 py-2 text-center"><ProjectionCell fc={fc3} label="3-Month Projection" /></td>
 <td className="px-3 py-2 text-center"><ProjectionCell fc={fc1y} label="1-Year Projection" /></td>
 <td className="px-3 py-2 text-center">
 {f.anomaly_count > 0 ? (
 <button
 onClick={() => setAnomalyModal({ fundName: f.scheme_name, anomalies: f.anomalies || [] })}
 className="cursor-pointer rounded-full bg-amber-100 px-2 py-0.5 text-xs font-bold hover:bg-amber-200 transition-colors border-none"
 title="Click to view anomaly details"
 >
 {f.anomaly_count} ⚠️
 </button>
 ) : <span className="text-xs cursor-default">✓ Clean</span>}
 </td>
 </tr>
 )
 })}
 </tbody>
 </table>
 </div>
 <p className="mt-3 text-xs leading-relaxed" style={{ color: 'var(--text-secondary)' }}>
 <strong>Experimental projections:</strong> Holt/EMA/SMA trends with mean reversion. Simulation ranges are uncalibrated and have not been validated for future-return accuracy.
 {' '}<strong>Anomalies:</strong> Unusual patterns in NAV behavior — abnormal daily moves (<JargonTip term="z-score" inline>Z-score</JargonTip> &gt; 2.5), volatility regime shifts, or suspicious NAV gaps. Click the count to view details.
 </p>
 </Section>
 )}

 {/* ML Score Distribution */}
 {mlData.fund_scores?.length > 0 && (
 <Section title="Score Distribution" icon="📈" accentColor="emerald" subtitle="Visual comparison — quickly spot which funds score well and which need attention." tooltip="Visual comparison of ML scores across all funds in your portfolio. Higher is better.">
 <div className="space-y-3">
 {mlData.fund_scores
 .filter((f) => f.ml_score?.overall != null)
 .sort((a, b) => (b.ml_score?.overall ?? 0) - (a.ml_score?.overall ?? 0))
 .map((f, i) => {
 const score = f.ml_score.overall
 const pct = (score / 10) * 100
 const color = score >= 7 ? '#10b981' : score >= 5 ? '#f59e0b' : '#ef4444'
 const bgColor = score >= 7 ? 'bg-emerald-50 border-emerald-200' : score >= 5 ? 'bg-amber-50 border-amber-200' : 'bg-red-50 '
 const textColor = score >= 7 ? 'text-emerald-700' : score >= 5 ? '' : ''
 const badgeColor = score >= 7 ? 'bg-emerald-100 text-emerald-800' : score >= 5 ? 'bg-amber-100 text-amber-800' : ' text-red-800'
 return (
 <div key={i} className={`rounded-xl border p-4 ${bgColor} transition-shadow hover:shadow-md`}>
 <div className="flex items-start justify-between gap-3">
 <div className="min-w-0 flex-1">
 <p className="text-sm font-semibold leading-snug" style={{ color: 'var(--text-primary)' }}><FundLink name={f.scheme_name} schemeCode={f.scheme_code} /></p>
 <div className="mt-1 flex flex-wrap items-center gap-2">
 <span className={`rounded-full px-2 py-0.5 text-xs font-bold ${badgeColor}`}>
 {f.ml_score.verdict}
 </span>
 {f.ml_score.returns != null && (
 <span className="text-xs" style={{ color: 'var(--text-secondary)' }}>
 Ret: {f.ml_score.returns?.toFixed(1)} · Risk: {f.ml_score.risk?.toFixed(1)} · Cost: {f.ml_score.cost?.toFixed(1)}
 </span>
 )}
 </div>
 </div>
 <div className="flex-shrink-0 text-right">
 <span className={`text-2xl font-extrabold ${textColor}`}>{score.toFixed(1)}</span>
 <span className="text-xs" style={{ color: 'var(--text-secondary)' }}>/10</span>
 </div>
 </div>
 <div className="mt-3 h-2.5 w-full overflow-hidden rounded-full" style={{ backgroundColor: 'var(--border-primary)' }}>
 <div
 className="h-full rounded-full transition-all duration-500"
 style={{ width: `${pct}%`, backgroundColor: color }}
 />
 </div>
 </div>
 )
 })}
 </div>
 </Section>
 )}

 {/* Radar Chart – Fund Score Breakdown */}
 {mlData.fund_scores?.length > 0 && (
 <Section title="Score Radar" icon="🎯" accentColor="violet" subtitle="Spider chart showing each fund's strengths and weaknesses across multiple dimensions." tooltip="Radar chart comparing sub-scores across your funds. Each axis represents a scoring dimension — the wider the shape, the better the fund.">
 <div style={{ width: '100%', height: Math.max(320, mlData.fund_scores.length * 20) }}>
 <ResponsiveContainer>
 <RadarChart data={
 ['Returns', 'Risk', 'Consistency', 'Cost'].map(dim => {
 const key = dim.toLowerCase()
 const entry = { dimension: dim }
 mlData.fund_scores.filter(f => f.ml_score).forEach(f => {
 const name = (f.scheme_name || '').split(' ').slice(0, 3).join(' ')
 entry[name] = f.ml_score[key === 'cost' ? 'cost' : key === 'returns' ? 'returns' : key === 'risk' ? 'risk' : 'consistency'] ?? 0
 })
 return entry
 })
 }>
 <PolarGrid stroke="var(--border-primary)" />
 <PolarAngleAxis dataKey="dimension" tick={{ fill: 'var(--text-secondary)', fontSize: 12 }} />
 <PolarRadiusAxis angle={30} domain={[0, 10]} tick={{ fill: 'var(--text-secondary)', fontSize: 10 }} />
 {mlData.fund_scores.filter(f => f.ml_score).slice(0, 6).map((f, i) => {
 const name = (f.scheme_name || '').split(' ').slice(0, 3).join(' ')
 const colors = ['#6366f1', '#10b981', '#f59e0b', '#ef4444', '#06b6d4', '#ec4899']
 return <Radar key={name} name={name} dataKey={name} stroke={colors[i]} fill={colors[i]} fillOpacity={0.15} />
 })}
 <Legend wrapperStyle={{ fontSize: 11 }} />
 <RTooltip />
 </RadarChart>
 </ResponsiveContainer>
 </div>
 </Section>
 )}

 {/* Clustering */}
 {mlData.clustering && (
 <Section title="Fund Clusters" icon="🧬" accentColor="cyan" subtitle="Funds grouped by similar behavior — if multiple funds are in the same cluster, they're doing the same job." tooltip="Funds grouped by similar behavior using K-Means clustering on risk-return features. Funds in the same cluster behave similarly — consider if you really need multiple funds from the same cluster.">
 <div className="space-y-5">
 {/* Explainer + stats header */}
 <div className="rounded-2xl border border-purple-200 bg-gradient-to-br from-purple-50 to-indigo-50 p-5 relative overflow-hidden">
 <div className="absolute -top-3 -right-3 text-6xl opacity-10 select-none">🔬</div>
 <p className="text-sm leading-relaxed mb-4" style={{ color: 'var(--text-secondary)' }}>
 Your funds are grouped into <strong>clusters</strong> based on how similarly they behave (risk &amp; return patterns).
 Funds in the <strong>same cluster move together</strong> — holding many funds from one cluster means less diversification than you think.
 </p>
 <div className="flex flex-wrap gap-3">
 <span className="inline-flex items-center gap-2 rounded-xl bg-purple-100 border border-purple-200 px-4 py-2">
 <span className="text-lg">🔬</span>
 <span className="text-sm font-bold ">{mlData.clustering.n_clusters} clusters</span>
 <span className="text-sm text-purple-600">identified</span>
 </span>
 {mlData.clustering.silhouette_score != null && (() => {
 const sil = mlData.clustering.silhouette_score
 const silColor = sil >= 0.5 ? ' ' : sil >= 0.25 ? ' bg-amber-100 border-amber-200' : ' '
 const silLabel = sil >= 0.5 ? 'Strong separation' : sil >= 0.25 ? 'Reasonable grouping' : 'High overlap'
 const silEmoji = sil >= 0.5 ? '✅' : sil >= 0.25 ? '🟡' : '⚠️'
 return (
 <span className={`inline-flex items-center gap-2 rounded-xl border px-4 py-2 ${silColor}`}>
 <span className="text-lg">{silEmoji}</span>
 <span className="text-sm font-bold">
 <JargonTip term="silhouette score" inline>Separation Score</JargonTip>: {sil.toFixed(2)}
 </span>
 <span className="text-sm">— {silLabel}</span>
 </span>
 )
 })()}
 </div>
 </div>

 {/* Cluster cards */}
 <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
 {Object.entries(mlData.clustering.clusters ?? {}).map(([clusterId, fundNames]) => {
 const idx = Number(clusterId)
 const color = COLORS[idx % COLORS.length]
 const funds = Array.isArray(fundNames) ? fundNames : []
 const clusterEmojis = ['🏛️', '📊', '🚀', '💎', '🔍', '⚡', '🌍', '🧩', '🎯', '📈']
 const emoji = clusterEmojis[idx % clusterEmojis.length]
 return (
 <div key={clusterId} className="rounded-2xl border shadow-md overflow-hidden hover:shadow-lg transition-shadow" style={{ borderColor: 'var(--border-primary)', backgroundColor: 'var(--card-bg)' }}>
 {/* Cluster header with color band */}
 <div className="px-5 py-3.5 flex items-center gap-3 border-b" style={{ borderBottomColor: color, borderBottomWidth: '3px', background: `linear-gradient(135deg, ${color}10, ${color}05)` }}>
 <span className="flex h-9 w-9 items-center justify-center rounded-full text-sm font-bold text-white shadow-sm" style={{ backgroundColor: color }}>
 {idx + 1}
 </span>
 <div>
 <p className="text-base font-bold" style={{ color: 'var(--text-primary)' }}>
 <JargonTip term="fund cluster" inline>Cluster {idx + 1}</JargonTip>
 </p>
 <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>{funds.length} fund{funds.length !== 1 ? 's' : ''} with similar behavior</p>
 </div>
 <span className="ml-auto text-2xl">{emoji}</span>
 </div>
 {/* Fund list */}
 <div className="px-5 py-4 space-y-2">
 {funds.map((name, fi) => (
 <div key={fi} className="flex items-center gap-2.5 rounded-lg border px-3 py-2 transition-colors" style={{ backgroundColor: 'var(--page-bg)', borderColor: 'var(--border-primary)' }}>
 <span className="w-2 h-2 rounded-full shrink-0" style={{ backgroundColor: color }} />
 <span className="text-sm font-semibold truncate" style={{ color: 'var(--text-primary)' }} title={name}>{name}</span>
 </div>
 ))}
 {funds.length > 1 && (
 <p className="text-xs bg-amber-50 border border-amber-100 rounded-lg px-3 py-2 mt-2" style={{ color: 'var(--text-secondary)' }}>
 💡 These funds behave similarly. Consider keeping only the top performer to avoid redundancy.
 </p>
 )}
 </div>
 </div>
 )
 })}
 </div>
 </div>
 </Section>
 )}

 {/* Similarity / Redundancy */}
 {mlData.similarities?.length > 0 && (
 <Section title="Fund Similarity" icon="🔗" accentColor="amber" subtitle="How similar are your fund pairs? High similarity means you're paying double fees for the same exposure." tooltip="Cosine similarity and correlation between fund pairs. High similarity (>0.85) means funds move almost identically — you may be paying double fees for the same exposure.">
 <div className="overflow-x-auto">
 <table className="w-full text-left text-sm">
 <thead className="border-b text-sm font-semibold uppercase tracking-wide" style={{ borderColor: 'var(--border-primary)', backgroundColor: 'var(--card-bg-hover)', color: 'var(--text-secondary)' }}>
 <tr>
 <th className="px-3 py-2">Fund A</th>
 <th className="px-3 py-2">Fund B</th>
 <th className="px-3 py-2 text-center"><span title="Cosine similarity of daily return patterns — 100% = identical behavior, 0% = completely different">Similarity</span></th>
 <th className="px-3 py-2 text-center"><span title="How closely two funds move together — 100% = move in lockstep, 0% = no relation">Correlation</span></th>
 <th className="px-3 py-2 text-center"><span title="Whether the fund pair is redundant (too similar) or OK (different enough to keep both)">Status</span></th>
 </tr>
 </thead>
 <tbody className="divide-y divide-gray-100">
 {mlData.similarities
 .sort((a, b) => (b.cosine_similarity ?? 0) - (a.cosine_similarity ?? 0))
 .slice(0, 15)
 .map((s, i) => {
 const simPct = ((s.cosine_similarity ?? 0) * 100).toFixed(0)
 const corrPct = ((s.correlation ?? 0) * 100).toFixed(0)
 const simColor = simPct > 85 ? ' bg-red-50' : simPct > 60 ? 'text-yellow-600 bg-yellow-50' : ' '
 return (
 <tr key={i}>
 <td className="px-3 py-2 max-w-[180px] truncate font-medium" title={s.fund_a}>{s.fund_a}</td>
 <td className="px-3 py-2 max-w-[180px] truncate font-medium" title={s.fund_b}>{s.fund_b}</td>
 <td className="px-3 py-2 text-center">
 <span className={`rounded px-2 py-0.5 text-xs font-bold ${simColor}`}>{simPct}%</span>
 </td>
 <td className="px-3 py-2 text-center text-xs">{corrPct}%</td>
 <td className="px-3 py-2 text-center">
 {s.is_redundant ? (
 <span className="rounded-full px-2 py-0.5 text-xs font-bold " title="These funds behave almost identically — consider keeping only the better performer">Redundant</span>
 ) : (
 <span className="rounded-full px-2 py-0.5 text-xs font-bold " title="These funds are different enough to both add value to your portfolio">OK</span>
 )}
 </td>
 </tr>
 )
 })}
 </tbody>
 </table>
 </div>
 <CorrelationMatrix similarities={mlData.similarities} />
 </Section>
 )}

 {/* Portfolio Optimization */}
 {mlData.optimization && (
 <Section title="Portfolio Optimization" icon="🎯" accentColor="purple" subtitle="Mathematically optimal allocation vs. your current split — shows where to shift money for better risk-adjusted returns." tooltip="Markowitz Mean-Variance optimization using Monte Carlo simulation with 5000 random portfolios. Shows your current allocation vs. the mathematically optimal one for best risk-adjusted returns.">
 <div className="space-y-6">
 {/* Current vs Optimal comparison */}
 <div className="grid gap-4 sm:grid-cols-3">
 <div className="rounded-xl border p-4 shadow-sm text-center" style={{ borderColor: 'var(--border-primary)', backgroundColor: 'var(--card-bg)' }}>
 <p className="text-xs uppercase" style={{ color: 'var(--text-secondary)' }}>Current <JargonTip term="sharpe">Sharpe</JargonTip></p>
 <p className="mt-1 text-2xl font-bold" style={{ color: 'var(--text-primary)' }}>{mlData.optimization.current_sharpe?.toFixed(2) ?? '—'}</p>
 </div>
 <div className="rounded-xl border p-4 shadow-sm text-center">
 <p className="text-xs text-indigo-400 uppercase">Optimal <JargonTip term="sharpe">Sharpe</JargonTip></p>
 <p className="mt-1 text-2xl font-bold ">{mlData.optimization.optimal_allocation?.sharpe_ratio?.toFixed(2) ?? '—'}</p>
 </div>
 <div className="rounded-xl border p-4 shadow-sm text-center">
 <p className="text-xs uppercase">Improvement</p>
 <p className="mt-1 text-2xl font-bold ">
 {mlData.optimization.improvement_pct != null ? `+${mlData.optimization.improvement_pct.toFixed(0)}%` : '—'}
 </p>
 </div>
 </div>

 {/* Return vs Risk comparison */}
 <div className="grid gap-4 sm:grid-cols-2">
 <div className="rounded-xl border p-5 shadow-sm" style={{ borderColor: 'var(--border-primary)', backgroundColor: 'var(--card-bg)' }}>
 <h4 className="text-base font-semibold mb-3" style={{ color: 'var(--text-secondary)' }}>Current Portfolio</h4>
 <div className="space-y-2 text-sm">
 <div className="flex justify-between">
 <span style={{ color: 'var(--text-secondary)' }}>Expected Return</span>
 <span className="font-medium">{mlData.optimization.current_return?.toFixed(2)}%</span>
 </div>
 <div className="flex justify-between">
 <span style={{ color: 'var(--text-secondary)' }}>Risk (<JargonTip term="volatility" inline>Volatility</JargonTip>)</span>
 <span className="font-medium">{mlData.optimization.current_risk?.toFixed(2)}%</span>
 </div>
 </div>
 </div>
 <div className="rounded-xl border p-5 shadow-sm">
 <h4 className="text-base font-semibold mb-3">Optimal Portfolio</h4>
 <div className="space-y-2 text-sm">
 <div className="flex justify-between">
 <span className="text-indigo-500">Expected Return</span>
 <span className="font-medium ">{mlData.optimization.optimal_allocation?.expected_return?.toFixed(2)}%</span>
 </div>
 <div className="flex justify-between">
 <span className="text-indigo-500">Risk (<JargonTip term="volatility" inline>Volatility</JargonTip>)</span>
 <span className="font-medium ">{mlData.optimization.optimal_allocation?.expected_risk?.toFixed(2)}%</span>
 </div>
 </div>
 </div>
 </div>

 {/* Efficient Frontier Chart */}
 {mlData.optimization.efficient_frontier?.length > 0 && (
 <div>
 <h4 className="mb-2 text-base font-semibold" style={{ color: 'var(--text-secondary)' }}>Efficient Frontier</h4>
 <p className="mb-3 text-xs" style={{ color: 'var(--text-secondary)' }}>Each dot is a possible portfolio. The curve shows the best risk-return tradeoff. Your goal: be as close to the top-left as possible.</p>
 <ResponsiveContainer width="100%" height={320}>
 <ScatterChart margin={{ top: 10, right: 20, bottom: 10, left: 10 }}>
 <CartesianGrid strokeDasharray="3 3" />
 <XAxis dataKey="risk" name="Risk" unit="%" type="number" tick={{ fontSize: 11 }}
 tickFormatter={(v) => `${v.toFixed(1)}`} />
 <YAxis dataKey="ret" name="Return" unit="%" type="number" tick={{ fontSize: 11 }}
 tickFormatter={(v) => `${v.toFixed(1)}`} />
 <RTooltip formatter={(v) => `${v.toFixed(2)}%`} />
 <Legend />
 <Scatter name="Frontier" data={mlData.optimization.efficient_frontier.map((p) => ({ risk: p.risk ?? 0, ret: p.return ?? 0 }))} fill="#6366f1" fillOpacity={0.5} r={3} />
 {mlData.optimization.current_risk != null && (
 <Scatter name="Current" data={[{ risk: mlData.optimization.current_risk, ret: mlData.optimization.current_return }]} fill="#ef4444" r={8} shape="diamond" />
 )}
 {mlData.optimization.optimal_allocation && (
 <Scatter name="Optimal" data={[{ risk: mlData.optimization.optimal_allocation.expected_risk, ret: mlData.optimization.optimal_allocation.expected_return }]} fill="#10b981" r={8} shape="star" />
 )}
 </ScatterChart>
 </ResponsiveContainer>
 </div>
 )}

 {/* Rebalancing Suggestions */}
 {mlData.optimization.rebalancing?.length > 0 && (
 <div>
 <h4 className="mb-2 text-lg font-bold" style={{ color: 'var(--text-primary)' }}>🔄 <JargonTip term="rebalancing" inline>Rebalancing</JargonTip> Suggestions</h4>
 <div className="mb-4 rounded-xl bg-gradient-to-r from-blue-50 to-indigo-50 border px-4 py-3">
 <p className="text-xs leading-relaxed">
 <b>💡 What is this?</b> Our ML engine analyzed your fund weights and calculated the mathematically optimal allocation using <JargonTip term="sharpe ratio" inline>Markowitz optimization</JargonTip>.
 Below are the suggested changes — <span className="bg-green-200 px-1.5 py-0.5 rounded font-bold text-[11px]">↑ Increase</span> means invest more into that fund, <span className="bg-red-200 text-red-800 px-1.5 py-0.5 rounded font-bold text-[11px]">↓ Decrease</span> means <b>redeem (sell) units</b> to reduce exposure.
 </p>
 <p className="text-xs text-amber-800 mt-1.5 font-medium">⚠️ Before redeeming, check for exit loads (typically 1% if held &lt;1 year) and tax implications (STCG 15% if held &lt;1 year, LTCG 10% above ₹1L if held &gt;1 year).</p>
 </div>
 <div className="overflow-x-auto rounded-xl border shadow-sm" style={{ borderColor: 'var(--border-primary)' }}>
 <table className="w-full text-left text-sm">
 <thead className="bg-gradient-to-r from-indigo-600 to-purple-600 text-white text-xs font-bold uppercase tracking-wider">
 <tr>
 <th className="px-4 py-3 rounded-tl-xl">Fund</th>
 <th className="px-4 py-3 text-center">Current %</th>
 <th className="px-4 py-3 text-center">Optimal %</th>
 <th className="px-4 py-3 text-center">Change</th>
 <th className="px-4 py-3 text-center">Action</th>
 <th className="px-4 py-3 rounded-tr-xl">Why</th>
 </tr>
 </thead>
 <tbody className="divide-y divide-gray-100">
 {mlData.optimization.rebalancing.map((r, i) => {
 const change = (r.suggested_pct ?? r.optimal_pct ?? 0) - (r.current_pct ?? 0)
 const reason = change > 5 ? 'Underweight — strong risk-adjusted returns deserve more allocation'
 : change > 1 ? 'Slightly underweight — marginal increase improves portfolio Sharpe'
 : change < -5 ? 'Overweight — high concentration increases risk without proportional return'
 : change < -1 ? 'Slightly overweight — trimming improves diversification balance'
 : 'Current allocation is near optimal'
 const rowBg = change > 2 ? 'bg-green-50/60' : change < -2 ? 'bg-red-50/60' : ''
 return (
 <tr key={i} className={`${rowBg} hover:bg-indigo-500/10 transition-colors`}>
 <td className="px-4 py-3 max-w-[200px] truncate font-bold" style={{ color: 'var(--text-primary)' }} title={r.fund}>{r.fund}</td>
 <td className="px-4 py-3 text-center font-medium" style={{ color: 'var(--text-secondary)' }}>{r.current_pct?.toFixed(1) ?? '—'}%</td>
 <td className="px-4 py-3 text-center font-extrabold ">{(r.suggested_pct ?? r.optimal_pct ?? 0).toFixed(1)}%</td>
 <td className="px-4 py-3 text-center">
 <span className={`inline-block rounded-lg px-2.5 py-1 text-sm font-extrabold ${change > 0 ? ' ' : change < 0 ? ' ' : ''}`} style={!(change > 0) && !(change < 0) ? { backgroundColor: 'var(--card-bg)', color: 'var(--text-secondary)' } : undefined}>
 {change > 0 ? '+' : ''}{change.toFixed(1)}%
 </span>
 </td>
 <td className="px-4 py-3 text-center">
 <span className={`rounded-full px-3 py-1 text-xs font-bold shadow-sm ${
 /increase/i.test(r.action) ? 'bg-green-500 text-white' :
 /decrease/i.test(r.action) ? 'bg-red-500 text-white' :
 ''
 }`} style={!/increase/i.test(r.action) && !/decrease/i.test(r.action) ? { backgroundColor: 'var(--border-primary)', color: 'var(--text-secondary)' } : undefined}>
 {/increase/i.test(r.action) ? '📈 Buy More' : /decrease/i.test(r.action) ? '📉 Sell/Redeem' : '— Hold'}
 </span>
 </td>
 <td className="px-4 py-3 text-xs max-w-[220px] leading-relaxed" style={{ color: 'var(--text-secondary)' }}>{reason}</td>
 </tr>
 )
 })}
 </tbody>
 </table>
 </div>
 </div>
 )}

 {/* Allocation Comparison — Horizontal Bars */}
 {mlData.optimization.current_allocation && mlData.optimization.optimal_allocation?.weights && (() => {
 const currentAlloc = mlData.optimization.current_allocation
 const optimalWeights = mlData.optimization.optimal_allocation.weights
 // Build unified fund list with both values
 const allFunds = new Set([...Object.keys(currentAlloc), ...Object.keys(optimalWeights)])
 const rows = [...allFunds].map((name) => {
 const cur = currentAlloc[name] ?? 0
 const opt = optimalWeights[name] != null ? optimalWeights[name] * 100 : 0
 let short = name
 .replace(/^(SBI|HDFC|ICICI Prudential|Axis|Kotak|Nippon India|Tata|Aditya Birla Sun Life|UTI|DSP|Motilal Oswal|Invesco India|Mirae Asset|Parag Parikh|NJ|Canara Robeco|Franklin Templeton|Edelweiss|HSBC|Bandhan|Sundaram|Union|PGIM India|Baroda BNP Paribas|Mahindra Manulife|ITI|Quant|JM|LIC MF|Bank of India|Navi|360 ONE|Groww|Bajaj Finserv|Samco|Trust|Zerodha|WhiteOak Capital)\s*/i, '')
 .replace(/\s*-\s*(Regular|Direct)\s*(Plan|Growth|Option).*$/i, '')
 .replace(/\s*Fund\s*$/i, '')
 return { name: short, fullName: name, current: Number(cur.toFixed(1)), optimal: Number(opt.toFixed(1)), diff: Number((opt - cur).toFixed(1)) }
 }).filter(r => r.current > 0.1 || r.optimal > 0.1).sort((a, b) => b.optimal - a.optimal)
 const maxVal = Math.max(...rows.map(r => Math.max(r.current, r.optimal)), 1)

 return (
 <div className="rounded-xl border p-5" style={{ borderColor: 'var(--border-primary)', backgroundColor: 'var(--card-bg)' }}>
 <h4 className="mb-1 text-base font-semibold" style={{ color: 'var(--text-secondary)' }}>Current vs Optimal Allocation</h4>
 <p className="mb-4 text-xs" style={{ color: 'var(--text-secondary)' }}>Bars show each fund's weight. Green = optimal, Indigo = current.</p>
 <div className="flex items-center gap-4 mb-3 text-xs">
 <span className="flex items-center gap-1"><span className="inline-block h-2.5 w-5 rounded-sm bg-indigo-400" /> Current</span>
 <span className="flex items-center gap-1"><span className="inline-block h-2.5 w-5 rounded-sm bg-emerald-500" /> Optimal</span>
 <span className="flex items-center gap-1" style={{ color: 'var(--text-secondary)' }}>▲ Increase &nbsp; ▼ Decrease</span>
 </div>
 <div className="space-y-3 max-h-[400px] overflow-y-auto pr-1">
 {rows.map((r, i) => (
 <div key={i} title={r.fullName}>
 <div className="flex items-center justify-between mb-1">
 <span className="text-xs font-medium truncate max-w-[55%]" style={{ color: 'var(--text-secondary)' }}>{r.name}</span>
 <span className={`text-sm font-bold ${r.diff > 0.5 ? '' : r.diff < -0.5 ? '' : ''}`} style={r.diff <= 0.5 && r.diff >= -0.5 ? { color: 'var(--text-secondary)' } : undefined}>
 {r.diff > 0.5 ? '▲' : r.diff < -0.5 ? '▼' : '='} {Math.abs(r.diff).toFixed(1)}%
 </span>
 </div>
 <div className="flex flex-col gap-0.5">
 <div className="flex items-center gap-2">
 <div className="h-3 rounded-sm bg-indigo-400/80" style={{ width: `${(r.current / maxVal) * 100}%`, minWidth: r.current > 0 ? '4px' : '0' }} />
 <span className="text-sm text-indigo-400 font-semibold whitespace-nowrap">{r.current}%</span>
 </div>
 <div className="flex items-center gap-2">
 <div className="h-3 rounded-sm bg-emerald-500/80" style={{ width: `${(r.optimal / maxVal) * 100}%`, minWidth: r.optimal > 0 ? '4px' : '0' }} />
 <span className="text-sm text-emerald-700 font-semibold whitespace-nowrap">{r.optimal}%</span>
 </div>
 </div>
 </div>
 ))}
 </div>
 </div>
 )
 })()}
 </div>
 </Section>
 )}

 {/* Market Regime Detection */}
 {mlData.market_regime && (
 <Section title="🌍 Market Regime" icon="🌍" accentColor="teal" subtitle="Is the market currently in a bull, bear, or sideways phase? Helps decide whether to buy, hold, or be cautious." tooltip="Detects the current market phase — Bull, Bear, Sideways, or Recovery — using trend analysis on your portfolio's NAV data.">
 <div className={`rounded-xl p-5 ${
 mlData.market_regime.regime === 'Bull' ? 'bg-gradient-to-r from-green-50 to-emerald-50 border ' :
 mlData.market_regime.regime === 'Bear' ? 'bg-gradient-to-r from-red-50 to-orange-50 border ' :
 mlData.market_regime.regime === 'Recovery' ? 'bg-gradient-to-r from-blue-50 to-cyan-50 border ' :
 'bg-gradient-to-r from-gray-50 to-slate-50 dark:to-slate-800 border border-gray-200'
 }`}>
 <div className="flex items-center gap-3 mb-3">
 <span className="text-3xl">{
 mlData.market_regime.regime === 'Bull' ? '🐂' :
 mlData.market_regime.regime === 'Bear' ? '🐻' :
 mlData.market_regime.regime === 'Recovery' ? '🌅' : '↔️'
 }</span>
 <div>
 <h4 className="text-xl font-bold" style={{ color: 'var(--text-primary)' }}>{mlData.market_regime.regime} Market</h4>
 <span className={`inline-block rounded-full px-2 py-0.5 text-xs font-semibold ${
 mlData.market_regime.confidence >= 70 ? 'bg-green-200 ' :
 mlData.market_regime.confidence >= 40 ? 'bg-amber-200 text-amber-800' :
 'bg-gray-200 text-gray-700'
 }`}>{mlData.market_regime.confidence}% heuristic signal strength</span>
 </div>
 </div>
 <p className="text-sm mb-3" style={{ color: 'var(--text-secondary)' }}>{mlData.market_regime.description}</p>
 <p className="mb-3 text-xs" style={{ color: 'var(--text-secondary)' }}>This strength is not a calibrated probability or market forecast.</p>
 {mlData.market_regime.allocation_advice && (
 <div className="rounded-lg p-3 border" style={{ backgroundColor: 'var(--page-bg)', borderColor: 'var(--border-primary)' }}>
 <p className="text-xs font-bold mb-1" style={{ color: 'var(--text-secondary)' }}>💡 What this means for you:</p>
 <p className="text-sm" style={{ color: 'var(--text-secondary)' }}>{mlData.market_regime.allocation_advice}</p>
 </div>
 )}
 </div>
 </Section>
 )}

 {/* Stress Test Results */}
 {mlData.stress_test && (
 <Section title="🛡️ Stress & Scenario Lab" icon="🛡️" accentColor="red" subtitle="Historical crisis resilience plus conditional oil, tariff, war, supply-chain, currency, and rate sensitivities." tooltip="Historical scenarios replay past crises. Forward-looking scenarios estimate a range only if the stated shock occurs; they do not predict whether it will happen.">
 <div className="space-y-4">
 <div className="flex items-center gap-4 mb-2">
 <div className="text-center">
 <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>Resilience Score</p>
 <p className={`text-2xl font-bold ${
 mlData.stress_test.resilience_score >= 7 ? '' :
 mlData.stress_test.resilience_score >= 4 ? '' : ''
 }`}>{mlData.stress_test.resilience_score?.toFixed(1)}/10</p>
 </div>
 <div className="text-center">
 <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>Worst Case</p>
 <p className="text-2xl font-bold ">{mlData.stress_test.worst_case_pct?.toFixed(1)}%</p>
 </div>
 </div>
 {mlData.stress_test.assessment && (
 <p className="text-sm" style={{ color: 'var(--text-secondary)' }}>{mlData.stress_test.assessment}</p>
 )}
 <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
 {mlData.stress_test.scenarios?.map((s, i) => (
 <div key={i} className={`rounded-xl border p-4 ${
 s.severity === 'Critical' ? 'border-red-300 bg-red-50' :
 s.severity === 'High' ? 'border-orange-300 ' :
 s.severity === 'Medium' ? 'border-amber-300 bg-amber-50' :
 'border-green-300 '
 }`}>
 <div className="flex items-center justify-between mb-1">
 <span className="text-sm font-bold" style={{ color: 'var(--text-primary)' }}>{s.name}</span>
 <span className={`rounded-full px-2 py-0.5 text-xs font-semibold ${
 s.severity === 'Critical' ? 'bg-red-200 text-red-800' :
 s.severity === 'High' ? 'bg-orange-200 text-orange-800' :
 s.severity === 'Medium' ? 'bg-amber-200 text-amber-800' :
 'bg-green-200 '
 }`}>{s.severity}</span>
 </div>
 <p className="text-xs mb-2" style={{ color: 'var(--text-secondary)' }}>{s.description}</p>
 <div className="flex gap-4 text-sm">
 <div>
 <span className="text-xs" style={{ color: 'var(--text-secondary)' }}>Impact</span>
 <p className="font-bold ">{s.portfolio_impact_pct?.toFixed(1)}%</p>
 </div>
 <div>
 <span className="text-xs" style={{ color: 'var(--text-secondary)' }}>Recovery</span>
 <p className="font-bold ">{s.recovery_months} months</p>
 </div>
 </div>
 </div>
 ))}
 </div>
 <ForwardScenarioGrid scenarios={mlData.stress_test.forward_scenarios} />
 {mlData.stress_test.recommendations?.length > 0 && (
 <div className="rounded-lg border p-3">
 <p className="text-xs font-bold mb-1">Historical resilience notes</p>
 <ul className="list-disc pl-4 text-xs ">
 {mlData.stress_test.recommendations.map((r, i) => <li key={i}>{r}</li>)}
 </ul>
 </div>
 )}
 <DrawdownChart navHistory={mlData.stress_test?.nav_history} />
 <RollingReturnsChart navHistory={mlData.stress_test?.nav_history} />
 </div>
 </Section>
 )}
 </div>
 </Suspense>
 )}

 {/* Anomaly Detail Modal */}
 {anomalyModal && (
 <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40" onClick={() => setAnomalyModal(null)}>
 <div className="rounded-xl shadow-2xl w-full max-w-2xl mx-4 max-h-[85vh] flex flex-col" style={{ backgroundColor: 'var(--card-bg)' }} onClick={e => e.stopPropagation()}>
 <div className="flex items-center justify-between px-6 py-4 border-b" style={{ borderColor: 'var(--border-primary)' }}>
 <div>
 <h3 className="font-bold text-lg" style={{ color: 'var(--text-primary)' }}>⚡ Anomalies Detected</h3>
 <p className="text-sm mt-0.5 max-w-[400px] truncate" style={{ color: 'var(--text-secondary)' }} title={anomalyModal.fundName}>{anomalyModal.fundName}</p>
 </div>
 <button onClick={() => setAnomalyModal(null)} className="text-xl font-bold leading-none px-2" style={{ color: 'var(--text-secondary)' }}>✕</button>
 </div>
 {/* Beginner explainer */}
 <div className="px-6 py-3 border-b border-blue-100">
 <p className="text-sm leading-relaxed">
 <span className="font-bold">📖 What am I looking at?</span> These are days when this fund behaved <em>unusually</em> — big price jumps or drops that stand out from its normal pattern. They're detected using statistical analysis (<JargonTip term="z-score" inline>Z-scores</JargonTip>).
 </p>
 <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs ">
 <span>📊 <strong>Abnormal Return</strong> = unusual daily move</span>
 <span>📈 <strong>Volatility Spike</strong> = sudden unpredictability</span>
 <span>⏸️ <strong>NAV Gap</strong> = price jump after pause</span>
 <span>🔄 <strong>Regime Change</strong> = behavior shift</span>
 </div>
 </div>
 <div className="overflow-y-auto flex-1 px-6 py-4">
 {anomalyModal.anomalies?.length === 0 ? (
 <p className="text-sm py-8 text-center" style={{ color: 'var(--text-secondary)' }}>No anomaly details available.</p>
 ) : (
 <div className="space-y-3">
 {anomalyModal.anomalies?.map((a, i) => {
 const sevColor = a.severity === 'High' || a.severity === 'high' ? ' bg-orange-50/60' :
 a.severity === 'Medium' || a.severity === 'medium' ? 'border-amber-200 bg-amber-50/40' :
 a.severity === 'Critical' || a.severity === 'critical' ? ' bg-red-50/60' :
 ''
 const neutralAnomalyStyle = !['High', 'high', 'Critical', 'critical', 'Medium', 'medium'].includes(a.severity) ? { borderColor: 'var(--border-primary)', backgroundColor: 'var(--page-bg)' } : undefined
 const sevBadge = a.severity === 'High' || a.severity === 'high' ? 'bg-orange-100 ' :
 a.severity === 'Medium' || a.severity === 'medium' ? 'bg-amber-100 ' :
 a.severity === 'Critical' || a.severity === 'critical' ? ' ' :
 'bg-yellow-50 text-yellow-700 border border-yellow-200'
 const typeInfo = a.type === 'abnormal_return'
 ? { icon: '📊', label: 'Abnormal Return' }
 : a.type === 'volatility_spike'
 ? { icon: '📈', label: 'Volatility Spike' }
 : a.type === 'nav_gap'
 ? { icon: '⏸️', label: 'NAV Gap' }
 : a.type === 'regime_change'
 ? { icon: '🔄', label: 'Regime Change' }
 : { icon: '⚠️', label: a.type?.replace?.(/_/g, ' ') || 'Alert' }
 const zAbs = a.z_score != null ? Math.abs(a.z_score) : null
 const zColor = zAbs >= 4 ? ' font-extrabold' : zAbs >= 3 ? ' font-bold' : 'font-semibold'
 const zStyle = zAbs != null && zAbs < 3 ? { color: 'var(--text-secondary)' } : undefined
 return (
 <div key={i} className={`rounded-xl border p-4 transition-colors hover:shadow-sm ${sevColor}`} style={neutralAnomalyStyle}>
 <div className="flex items-center justify-between mb-1.5">
 <div className="flex items-center gap-2">
 <span className="text-base">{typeInfo.icon}</span>
 <span className="text-sm font-bold" style={{ color: 'var(--text-primary)' }}>{typeInfo.label}</span>
 </div>
 <div className="flex items-center gap-2">
 <span className={`rounded-full px-2.5 py-0.5 text-xs font-bold uppercase ${sevBadge}`}>{a.severity}</span>
 {a.date && <span className="rounded px-2 py-0.5 text-xs font-medium" style={{ backgroundColor: 'var(--card-bg)', color: 'var(--text-secondary)' }}>📅 {a.date}</span>}
 </div>
 </div>
 <p className="text-sm leading-relaxed" style={{ color: 'var(--text-secondary)' }}>{a.description}</p>
 {zAbs != null && (
 <div className="mt-1.5 flex items-center gap-2">
 <span className="text-xs" style={{ color: 'var(--text-secondary)' }}><JargonTip term="z-score" inline>Z-score</JargonTip>:</span>
 <span className={`text-sm font-mono ${zColor}`} style={zStyle}>{a.z_score.toFixed(2)}</span>
 <span className="text-xs" style={{ color: 'var(--text-secondary)' }}>
 ({zAbs >= 4 ? '🔴 Very rare' : zAbs >= 3 ? '🟠 Significant' : '🟡 Mild'})
 </span>
 </div>
 )}
 </div>
 )
 })}
 </div>
 )}
 </div>
 <div className="px-6 py-3 border-t rounded-b-xl" style={{ backgroundColor: 'var(--page-bg)' }}>
 <p className="text-xs leading-relaxed" style={{ color: 'var(--text-secondary)' }}>
 💡 <strong>Should I worry?</strong> Occasional anomalies are normal — markets are unpredictable. Frequent <span className="text-orange-600 font-semibold">High</span> or <span className=" font-semibold">Critical</span> alerts may indicate a volatile fund. Low severity alerts are just statistical observations, not warnings.
 </p>
 </div>
 </div>
 </div>
 )}

 {/* Market Intelligence */}
 {(newsData || newsLoading) && (
 <Suspense fallback={LazyFallback}>
 <Section title="Market Intelligence" icon="🌍" accentColor="cyan" subtitle="Headline tone and tagged tariff, trade, geopolitical, supply-chain, commodity, and macro events." tooltip="Descriptive news context from Google News and MoneyControl. Headline tone does not silently change fund quality scores and is not a market-return forecast.">
 <MarketIntelligence newsData={newsData} loading={newsLoading}
 onRefresh={() => {
 if (newsCooldown) return
 setNewsLoading(true)
 setNewsCooldown(true)
 api.get('/analysis/market-intelligence?force_refresh=true').then(res => {
 setNewsData(res.data)
 }).catch(() => { /* optional */ }).finally(() => {
 setNewsLoading(false)
 setTimeout(() => setNewsCooldown(false), 120000) // 2-min cooldown
 })
 }} newsCooldown={newsCooldown} />
 </Section>
 </Suspense>
 )}

 {/* 🏥 Portfolio Health Check */}
 <details className="rounded-2xl border shadow-sm overflow-hidden" style={{ borderColor: 'var(--border-primary)', backgroundColor: 'var(--card-bg)' }}
 onToggle={e => e.target.open && !healthData && !healthLoading && fetchHealth()}>
 <summary className="px-6 py-4 cursor-pointer list-none [&::-webkit-details-marker]:hidden">
 <div className="flex items-center gap-3 flex-wrap">
 <span className="text-2xl shrink-0">🏥</span>
 <div className="flex-1 min-w-0">
 <span className="text-lg font-bold" style={{ color: 'var(--text-primary)' }}>Portfolio Health Check</span>
 <p className="text-sm font-normal mt-0.5" style={{ color: 'var(--text-secondary)' }}>Momentum alerts, tax harvest, rebalancing drift, peer ranking</p>
 </div>
 {healthData && !healthData.error && (
 <span className={`shrink-0 px-3 py-1 rounded-full text-xs font-bold ${
 healthData.health_score == null ? ' text-gray-700' :
 healthData.health_score >= 80 ? ' ' :
 healthData.health_score >= 60 ? ' text-yellow-700' :
 ' '
 }`}>
 {healthData.health}{healthData.health_score != null ? ` • ${healthData.health_score}/100` : ''}
 </span>
 )}
 </div>
 </summary>

 <div className="px-6 pb-6">
 {healthLoading && (
 <div className="flex items-center gap-3 py-8 justify-center" style={{ color: 'var(--text-secondary)' }}>
 <div className="h-5 w-5 animate-spin rounded-full border-2 border-t-indigo-600" />
 <span className="text-sm">Running 6 health signals across your portfolio…</span>
 </div>
 )}
 {healthData?.error && <p className="py-4 text-sm" style={{ color: 'var(--text-secondary)' }}>{healthData.error}</p>}
 {healthData && !healthData.error && (
 <div className="space-y-5 mt-2">

 {/* Health Score Banner */}
 <div className="rounded-xl p-4 flex items-center gap-4 border" style={{
 backgroundColor: healthData.health_score == null ? 'var(--page-bg)' : healthData.health_score >= 80 ? 'rgba(34,197,94,0.08)' : healthData.health_score >= 60 ? 'rgba(245,158,11,0.08)' : 'rgba(239,68,68,0.08)',
 borderColor: healthData.health_score == null ? 'var(--border-primary)' : healthData.health_score >= 80 ? 'rgba(34,197,94,0.2)' : healthData.health_score >= 60 ? 'rgba(245,158,11,0.2)' : 'rgba(239,68,68,0.2)',
 }}>
 <div className={`text-4xl font-black ${
 healthData.health_score >= 80 ? '' :
 healthData.health_score >= 60 ? '' : ''
 }`}>{healthData.health_score ?? '—'}</div>
 <div>
 <p className="font-bold text-base" style={{ color: 'var(--text-primary)' }}>{healthData.health}</p>
 <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>
 {healthData.total_alerts} alert{healthData.total_alerts !== 1 ? 's' : ''} found • {healthData.analysis_coverage?.scored_funds ?? healthData.fund_scores?.length ?? 0} of {healthData.analysis_coverage?.total_funds ?? healthData.fund_scores?.length ?? 0} holdings scored • {healthData.health_confidence || 'Unknown'} confidence
 </p>
 </div>
 </div>

 {healthData.health_confidence !== 'High' && healthData.analysis_coverage && (
 <div className="rounded-lg border border-amber-200 bg-amber-50 px-4 py-3" role="status">
 <p className="text-sm font-semibold text-amber-900">{healthData.health_confidence} confidence health result</p>
 <p className="mt-1 text-xs text-amber-800">
 {healthData.analysis_coverage.insufficient_data_funds > 0
 ? `${healthData.analysis_coverage.insufficient_data_funds} holding${healthData.analysis_coverage.insufficient_data_funds !== 1 ? 's' : ''} could not be scored and ${healthData.analysis_coverage.value_coverage_pct}% of portfolio value is covered.`
 : `All holdings were scored, but underlying metric coverage is ${healthData.analysis_coverage.metric_coverage_pct}%.`}
 </p>
 </div>
 )}

 {/* Momentum Alerts */}
 {healthData.momentum_alerts?.length > 0 && (
 <div className="space-y-2">
 <h3 className="text-sm font-bold flex items-center gap-2" style={{ color: 'var(--text-primary)' }}>
 📉 Momentum Alerts
 </h3>
 {healthData.momentum_alerts.map((a, i) => (
 <div key={i} className="rounded-lg border bg-red-50 px-4 py-3">
 <p className="text-sm font-semibold text-red-800">{a.scheme_name}</p>
 <p className="text-xs mt-0.5">{a.alert}</p>
 <span className="inline-block mt-1 text-xs px-2 py-0.5 rounded-full font-medium">
 6M: {a.momentum_pct}%
 </span>
 </div>
 ))}
 </div>
 )}

 {/* Tax Harvest */}
 {healthData.tax_harvest_suggestions?.length > 0 && (
 <div className="space-y-2">
 <h3 className="text-sm font-bold flex items-center gap-2" style={{ color: 'var(--text-primary)' }}>
 💰 Tax-Loss Harvest Opportunities
 </h3>
 {healthData.tax_harvest_suggestions.map((s, i) => (
 <div key={i} className="rounded-lg border px-4 py-3">
 <p className="text-sm font-semibold ">{s.action}</p>
 <p className="text-xs mt-0.5">{s.note}</p>
 </div>
 ))}
 </div>
 )}

 {/* Rebalancing Drift */}
 {healthData.rebalancing?.drift_detected && (
 <div className="rounded-lg border border-amber-200 bg-amber-50 px-4 py-3">
 <h3 className="text-sm font-bold text-amber-800 flex items-center gap-2">
 ⚖️ Rebalancing Needed
 <span className={`px-2 py-0.5 rounded-full text-xs ${
 healthData.rebalancing.severity === 'high' ? ' ' : 'bg-amber-100 '
 }`}>{healthData.rebalancing.severity}</span>
 </h3>
 <p className="text-sm mt-1" style={{ color: 'var(--text-primary)' }}>
 Target: {healthData.rebalancing.target_equity_pct}% equity → Actual: {healthData.rebalancing.actual_equity_pct}% (drift: {healthData.rebalancing.drift_pct > 0 ? '+' : ''}{healthData.rebalancing.drift_pct}%)
 </p>
 <p className="text-xs mt-1">{healthData.rebalancing.action}</p>
 </div>
 )}

 {/* Manager & ER Alerts */}
 {(healthData.manager_alerts?.length > 0 || healthData.er_alerts?.length > 0) && (
 <div className="space-y-2">
 <h3 className="text-sm font-bold" style={{ color: 'var(--text-primary)' }}>⚠️ Fund Alerts</h3>
 {healthData.manager_alerts?.map((a, i) => (
 <div key={`m${i}`} className="rounded-lg border px-4 py-2 text-sm" style={{ borderColor: 'var(--border-primary)', backgroundColor: 'var(--page-bg)' }}>
 <span className="font-medium" style={{ color: 'var(--text-primary)' }}>{a.scheme_name}</span>
 <span className="text-xs ml-2" style={{ color: 'var(--text-secondary)' }}>{a.alert}</span>
 </div>
 ))}
 {healthData.er_alerts?.map((a, i) => (
 <div key={`e${i}`} className="rounded-lg border px-4 py-2 text-sm" style={{ borderColor: 'var(--border-primary)', backgroundColor: 'var(--page-bg)' }}>
 <span className="font-medium" style={{ color: 'var(--text-primary)' }}>{a.scheme_name}</span>
 <span className="text-xs ml-2" style={{ color: 'var(--text-secondary)' }}>{a.alert}</span>
 </div>
 ))}
 </div>
 )}

 {/* Peer Rankings */}
 {healthData.peer_rankings?.length > 0 && (
 <div>
 <h3 className="text-sm font-bold mb-2" style={{ color: 'var(--text-primary)' }}>🏆 Peer Rankings</h3>
 <div className="grid gap-2 sm:grid-cols-2">
 {healthData.peer_rankings.map((p, i) => (
 <div key={i} className="rounded-lg border px-4 py-3 flex items-center justify-between" style={{ borderColor: 'var(--border-primary)', backgroundColor: 'var(--page-bg)' }}>
 <div className="min-w-0 flex-1 mr-3">
 <p className="text-sm font-medium truncate" style={{ color: 'var(--text-primary)' }}>{p.scheme_name}</p>
 <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>{p.category}</p>
 </div>
 <span className={`shrink-0 px-2.5 py-1 rounded-full text-xs font-bold ${
 p.percentile >= 75 ? ' ' :
 p.percentile >= 50 ? ' ' :
 p.percentile >= 25 ? 'bg-amber-100 ' :
 ' '
 }`}>
 {p.label}
 </span>
 </div>
 ))}
 </div>
 </div>
 )}

 {/* Fund Scores */}
 {healthData.fund_scores?.length > 0 && (
 <div>
 <h3 className="text-sm font-bold mb-2" style={{ color: 'var(--text-primary)' }}>📊 Fund Scores</h3>
 <div className="space-y-1.5">
 {healthData.fund_scores.map((f, i) => (
 <div key={i} className="rounded-lg border px-4 py-2.5 flex items-center gap-3" style={{ borderColor: 'var(--border-primary)', backgroundColor: 'var(--page-bg)' }}>
 <div className={`w-10 h-10 rounded-full flex items-center justify-center text-sm font-bold ${
 f.score == null ? 'border' :
 f.score >= 75 ? 'bg-green-500' : f.score >= 60 ? 'bg-blue-500' : f.score >= 45 ? 'bg-amber-500' : 'bg-red-500'
 }`} style={f.score == null ? { color: 'var(--text-secondary)', borderColor: 'var(--border-primary)' } : { color: 'white' }}>{f.score == null ? '—' : Math.round(f.score)}</div>
 <div className="min-w-0 flex-1">
 <p className="text-sm font-medium truncate" style={{ color: 'var(--text-primary)' }}>{f.scheme_name}</p>
 {f.flags?.length > 0 && (
 <p className="text-xs truncate">⚠ {f.flags[0]}</p>
 )}
 </div>
 <div className="shrink-0 text-right">
 <span className="block rounded px-2 py-0.5 text-xs font-semibold" style={{
 backgroundColor: f.peer_tier === 'Top Tier' ? 'rgba(22,163,74,0.1)' : f.peer_tier === 'Above Peers' ? 'rgba(59,130,246,0.1)' : 'var(--card-bg)',
 color: f.peer_tier === 'Top Tier' ? '#15803d' : f.peer_tier === 'Above Peers' ? '#1d4ed8' : 'var(--text-secondary)',
 }}>{f.analysis_status === 'insufficient_data' ? 'Insufficient data' : f.peer_tier || healthScoreBandLabel(f.recommendation)}</span>
 {f.analysis_status !== 'insufficient_data' && f.peer_tier && <span className="mt-0.5 block text-xs" style={{ color: 'var(--text-secondary)' }}>{healthScoreBandLabel(f.recommendation)}</span>}
 </div>
 </div>
 ))}
 </div>
 </div>
 )}

 {/* No alerts — all clear */}
 {healthData.total_alerts === 0 && healthData.health_score >= 80 && healthData.health_confidence === 'High' && (
 <div className="text-center py-4">
 <p className="text-3xl mb-2">🎉</p>
 <p className="font-semibold" style={{ color: 'var(--text-primary)' }}>Your portfolio is in great shape!</p>
 <p className="text-sm" style={{ color: 'var(--text-secondary)' }}>No momentum, cost, or rebalancing issues detected.</p>
 </div>
 )}
 </div>
 )}
 </div>
 </details>

 {/* 🧰 Additional Tools — grouped at bottom */}
 <details className="rounded-2xl border shadow-sm" style={{ borderColor: 'var(--border-primary)', backgroundColor: 'var(--card-bg)' }}>
 <summary className="px-6 py-4 cursor-pointer">
 <span className="text-lg font-bold" style={{ color: 'var(--text-primary)' }}>🧰 Additional Tools</span>
 <p className="text-sm font-normal mt-1" style={{ color: 'var(--text-secondary)' }}>Standalone calculators and planners — use these anytime, no analysis needed.</p>
 </summary>
 <div className="px-6 pb-6 space-y-4">

 {/* Fund Overlap X-Ray */}
 {data && (
 <details className="rounded-xl border p-5" style={{ borderColor: 'var(--border-primary)', backgroundColor: 'var(--card-bg)' }}>
 <summary className="text-base font-semibold cursor-pointer" style={{ color: 'var(--text-primary)' }}>🔗 Fund Overlap X-Ray</summary>
 <div className="mt-3">
 <p className="text-sm mb-3" style={{ color: 'var(--text-secondary)' }}>Detailed stock-level overlap between your funds. High overlap means you're paying fees for two funds that hold the same stocks.</p>
 <Suspense fallback={<p>Loading…</p>}>
 <OverlapTable overlaps={data.overlap_warnings ?? data.fund_overlap} mlSimilarity={mlData?.similarities} />
 </Suspense>
 </div>
 </details>
 )}

 {/* What-If Simulator (F06) */}
 <details className="rounded-xl border p-5" style={{ borderColor: 'var(--border-primary)', backgroundColor: 'var(--card-bg)' }}>
 <summary className="text-base font-semibold cursor-pointer" style={{ color: 'var(--text-primary)' }}>🔮 What-If Simulator</summary>
 <div className="mt-4 space-y-4">
 <p className="text-sm" style={{ color: 'var(--text-secondary)' }}>
 See how your portfolio could grow under different scenarios. Choose an action, set the amount and time horizon, then hit simulate.
 </p>

 {/* Scenario selector */}
 <div className="space-y-1">
 <label className="block text-xs font-bold uppercase tracking-wider" style={{ color: 'var(--text-secondary)' }}>Scenario</label>
 <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
 {[
 { value: 'add_sip', emoji: '📈', label: 'Start a New SIP', desc: 'Add a monthly SIP on top of current investments' },
 { value: 'lumpsum', emoji: '💰', label: 'One-Time Investment', desc: 'Invest a lump sum amount right now' },
 { value: 'stop_sip', emoji: '⏸️', label: 'Stop All SIPs', desc: 'What happens if I stop investing monthly?' },
 ].map(s => (
 <button key={s.value}
 onClick={() => setWhatIfForm({...whatIfForm, action: s.value})}
 className={`p-3 rounded-lg border-2 text-left transition-all ${whatIfForm.action === s.value ? 'border-purple-500 shadow-md' : ''}`}
 style={{
 borderColor: whatIfForm.action === s.value ? undefined : 'var(--border-primary)',
 backgroundColor: whatIfForm.action === s.value ? 'var(--card-bg-hover)' : 'var(--page-bg)',
 }}>
 <span className="text-lg">{s.emoji}</span>
 <p className="text-sm font-semibold mt-1" style={{ color: 'var(--text-primary)' }}>{s.label}</p>
 <p className="text-xs mt-0.5" style={{ color: 'var(--text-secondary)' }}>{s.desc}</p>
 </button>
 ))}
 </div>
 </div>

 {/* Amount + Duration */}
 <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
 <div className="space-y-1">
 <label className="block text-xs font-bold uppercase tracking-wider" style={{ color: 'var(--text-secondary)' }}>
 {whatIfForm.action === 'stop_sip' ? 'Current Portfolio Value (₹)' : whatIfForm.action === 'add_sip' ? 'Monthly SIP Amount (₹)' : 'Lump Sum Amount (₹)'}
 </label>
 <input type="number" value={whatIfForm.amount} onChange={e => setWhatIfForm({...whatIfForm, amount: +e.target.value})}
 placeholder={whatIfForm.action === 'add_sip' ? 'e.g., 5000' : whatIfForm.action === 'lumpsum' ? 'e.g., 100000' : 'e.g., 500000'}
 aria-label={whatIfForm.action === 'stop_sip' ? 'Current Portfolio Value (₹)' : whatIfForm.action === 'add_sip' ? 'Monthly SIP Amount (₹)' : 'Lump Sum Amount (₹)'}
 className="w-full p-3 border rounded-lg text-sm" style={{ backgroundColor: 'var(--card-bg)', color: 'var(--text-primary)', borderColor: 'var(--border-primary)' }} />
 <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>
 {whatIfForm.action === 'add_sip' ? '💡 How much you want to invest every month via SIP' : whatIfForm.action === 'lumpsum' ? '💡 One-time amount you want to invest today' : '💡 Leave as-is to use your current portfolio value'}
 </p>
 </div>
 <div className="space-y-1">
 <label className="block text-xs font-bold uppercase tracking-wider" style={{ color: 'var(--text-secondary)' }}>Time Horizon (Years)</label>
 <input type="number" value={whatIfForm.duration_years} onChange={e => setWhatIfForm({...whatIfForm, duration_years: +e.target.value})}
 min={1} max={30} placeholder="e.g., 5" aria-label="Time Horizon (Years)"
 className="w-full p-3 border rounded-lg text-sm" style={{ backgroundColor: 'var(--card-bg)', color: 'var(--text-primary)', borderColor: 'var(--border-primary)' }} />
 <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>💡 How many years you plan to stay invested (1–30)</p>
 </div>
 </div>

 <button onClick={runWhatIf} disabled={whatIfLoading}
 className="bg-purple-600 text-white px-6 py-2.5 rounded-lg font-semibold hover:bg-purple-700 disabled:opacity-50 transition-colors">
 {whatIfLoading ? '⏳ Simulating…' : '🚀 Run Simulation'}
 </button>

 {whatIf && (
 <div className="space-y-3">
 <h4 className="text-sm font-bold" style={{ color: 'var(--text-primary)' }}>📊 Simulation Results</h4>
 <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
 <div className="p-3 rounded-lg text-center border" style={{ borderColor: 'var(--border-primary)', backgroundColor: 'var(--page-bg)' }}>
 <div className="text-xs font-medium mb-1" style={{ color: 'var(--text-secondary)' }}>💰 Total You'll Invest</div>
 <div className="text-lg font-bold" style={{ color: 'var(--text-primary)' }}>₹{whatIf.total_invested?.toLocaleString('en-IN')}</div>
 <div className="text-xs mt-1" style={{ color: 'var(--text-secondary)' }}>Your money going in</div>
 </div>
 <div className="p-3 rounded-lg text-center border" style={{ borderColor: 'var(--border-primary)', backgroundColor: 'var(--page-bg)' }}>
 <div className="text-xs font-medium mb-1" style={{ color: 'var(--text-secondary)' }}>📈 Expected Value</div>
 <div className="text-lg font-bold ">₹{whatIf.projected?.median?.toLocaleString('en-IN')}</div>
 <div className="text-xs mt-1" style={{ color: 'var(--text-secondary)' }}>Most likely outcome (50th percentile)</div>
 </div>
 <div className="p-3 rounded-lg text-center border" style={{ borderColor: 'var(--border-primary)', backgroundColor: 'var(--page-bg)' }}>
 <div className="text-xs font-medium mb-1" style={{ color: 'var(--text-secondary)' }}>✅ Chance of Profit</div>
 <div className="text-lg font-bold" style={{ color: whatIf.probability_of_profit >= 80 ? '#16a34a' : whatIf.probability_of_profit >= 50 ? '#d97706' : '#dc2626' }}>{whatIf.probability_of_profit}%</div>
 <div className="text-xs mt-1" style={{ color: 'var(--text-secondary)' }}>Probability you'll make money</div>
 </div>
 <div className="p-3 rounded-lg text-center border" style={{ borderColor: 'var(--border-primary)', backgroundColor: 'var(--page-bg)' }}>
 <div className="text-xs font-medium mb-1" style={{ color: 'var(--text-secondary)' }}>⚠️ Worst-Case Scenario</div>
 <div className="text-lg font-bold ">₹{whatIf.worst_case_5pct?.toLocaleString('en-IN')}</div>
 <div className="text-xs mt-1" style={{ color: 'var(--text-secondary)' }}>In a bad market (bottom 5% outcomes)</div>
 </div>
 </div>
 {whatIf.projected?.p10 && whatIf.projected?.p90 && (
 <p className="text-xs text-center" style={{ color: 'var(--text-secondary)' }}>
 🎯 80% confidence range: <strong>₹{whatIf.projected.p10?.toLocaleString('en-IN')}</strong> to <strong>₹{whatIf.projected.p90?.toLocaleString('en-IN')}</strong>
 </p>
 )}
 </div>
 )}
 </div>
 </details>

 {/* Factor Exposure (F19) */}
 <details className="rounded-xl border p-5" style={{ borderColor: 'var(--border-primary)', backgroundColor: 'var(--card-bg)' }} onToggle={e => e.target.open && !factors && !factorsLoading && fetchFactors()}>
 <summary className="text-base font-semibold cursor-pointer" style={{ color: 'var(--text-primary)' }}>🎭 Factor Exposure</summary>
 {factorsLoading && <div className="mt-3 flex items-center gap-2 text-sm" style={{ color: 'var(--text-secondary)' }}><div className="h-4 w-4 animate-spin rounded-full border-2 border-t-indigo-600" /> Analyzing factor exposures…</div>}
 {factors?.error && <p className="mt-3 text-sm" style={{ color: 'var(--text-secondary)' }}>{factors.error}</p>}
 {factors && !factors.error && (
 <div className="mt-3">
 <div className="grid grid-cols-2 sm:grid-cols-5 gap-2 text-center">
 {Object.entries(factors.factor_exposures || {}).map(([k, v]) => (
 <div key={k} className="p-3 rounded-lg" style={{ backgroundColor: 'var(--page-bg)' }}>
 <div className="text-xs capitalize" style={{ color: 'var(--text-secondary)' }}>{k.replace("_", " ")}</div>
 <div className="text-lg font-bold" style={{ color: 'var(--text-primary)' }}>{Math.round(v)}%</div>
 <div className={`text-xs ${factors.factor_tilts?.[k] === 'High' ? '' : factors.factor_tilts?.[k] === 'Low' ? '' : 'text-yellow-600'}`}>
 {factors.factor_tilts?.[k]}
 </div>
 </div>
 ))}
 </div>
 <p className="text-sm mt-2 p-3 rounded-lg" style={{ backgroundColor: 'var(--page-bg)', color: 'var(--text-secondary)' }}>💡 {factors.insight}</p>
 </div>
 )}
 </details>

 {/* Portfolio DNA (i21) */}
 <details className="rounded-xl border p-5" style={{ borderColor: 'var(--border-primary)', backgroundColor: 'var(--card-bg)' }} onToggle={e => e.target.open && !dna && !dnaLoading && fetchDNA()}>
 <summary className="text-base font-semibold cursor-pointer" style={{ color: 'var(--text-primary)' }}>🧬 Portfolio DNA</summary>
 {dnaLoading && <div className="mt-3 flex items-center gap-2 text-sm" style={{ color: 'var(--text-secondary)' }}><div className="h-4 w-4 animate-spin rounded-full border-2 border-t-indigo-600" /> Generating your portfolio DNA…</div>}
 {dna?.error && <p className="mt-3 text-sm" style={{ color: 'var(--text-secondary)' }}>{dna.error}</p>}
 {dna && !dna.error && (
 <div className="mt-3 text-center">
 <div className="text-4xl mb-2">{dna.personality}</div>
 <div className="font-mono text-lg tracking-widest text-blue-400">#{dna.fingerprint}</div>
 <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 mt-3 text-sm">
 <div className="p-2 rounded" style={{ backgroundColor: 'var(--page-bg)' }}>
 <span className=" font-bold">{dna.equity_pct}%</span> <span className="text-xs" style={{ color: 'var(--text-secondary)' }}>Equity</span>
 </div>
 <div className="p-2 rounded" style={{ backgroundColor: 'var(--page-bg)' }}>
 <span className="text-blue-400 font-bold">{dna.debt_pct}%</span> <span className="text-xs" style={{ color: 'var(--text-secondary)' }}>Debt</span>
 </div>
 {dna.hybrid_pct > 0 && (
 <div className="p-2 rounded" style={{ backgroundColor: 'var(--page-bg)' }}>
 <span className="text-purple-600 font-bold">{dna.hybrid_pct}%</span> <span className="text-xs" style={{ color: 'var(--text-secondary)' }}>Hybrid</span>
 </div>
 )}
 {dna.other_pct > 0 && (
 <div className="p-2 rounded" style={{ backgroundColor: 'var(--page-bg)' }}>
 <span className=" font-bold">{dna.other_pct}%</span> <span className="text-xs" style={{ color: 'var(--text-secondary)' }}>Other</span>
 </div>
 )}
 </div>
 <div className="mt-3 space-y-1 text-sm text-left">
 {Object.entries(dna.dna || {}).map(([k, v]) => (
 <div key={k} className="flex items-center gap-2">
 <div className="bg-blue-500 h-2 rounded" style={{width: `${v}%`, minWidth: "4px"}}></div>
 <span className="text-xs">{k}: {v}%</span>
 </div>
 ))}
 </div>

 {/* Share DNA */}
 <button onClick={() => {
 const text = `My Portfolio DNA: ${dna.personality}\n#${dna.fingerprint}\nEquity: ${dna.equity_pct}% | Debt: ${dna.debt_pct}%${dna.hybrid_pct > 0 ? ` | Hybrid: ${dna.hybrid_pct}%` : ''}\n${dna.fund_count} funds analyzed\n\nCheck yours → mutualfundassessor.web.app`
 if (navigator.share) {
 navigator.share({ title: `My Portfolio DNA — ${dna.personality}`, text })
 } else {
 navigator.clipboard.writeText(text)
 }
 }}
 className="mt-3 inline-flex items-center gap-2 rounded-lg px-4 py-2 text-sm font-medium transition-colors hover:opacity-80"
 style={{ backgroundColor: 'var(--page-bg)', color: 'var(--text-secondary)' }}>
 📤 Share My DNA
 </button>
 </div>
 )}
 </details>

 {/* Tax Regime Comparison */}
 <details className="rounded-xl border p-5" style={{ borderColor: 'var(--border-primary)', backgroundColor: 'var(--card-bg)' }}>
 <summary className="text-base font-semibold cursor-pointer" style={{ color: 'var(--text-primary)' }}>🧾 Tax Regime Comparison (Old vs New)</summary>
 <div className="mt-3 space-y-3">
 <div className="grid grid-cols-2 md:grid-cols-3 gap-3">
 {[["annual_income","Annual Income (₹)"],["elss_investment","ELSS Investment (₹)"],["other_80c","Other 80C (₹)"],["hra","HRA Exemption (₹)"],["home_loan_interest","Home Loan Interest (₹)"]].map(([k,l]) => (
 <div key={k}><label className="text-xs" style={{ color: 'var(--text-secondary)' }}>{l}</label>
 <input type="number" value={taxRegimeForm[k]} onChange={e => setTaxRegimeForm({...taxRegimeForm, [k]: +e.target.value})}
 aria-label={l} className="w-full p-2 border rounded" style={{ borderColor: 'var(--border-primary)', backgroundColor: 'var(--card-bg)', color: 'var(--text-primary)' }} /></div>
 ))}
 </div>
 <button onClick={runTaxRegime} disabled={taxRegimeLoading} className="bg-blue-600 text-white px-4 py-2 rounded hover:bg-blue-700 disabled:opacity-50">
 {taxRegimeLoading ? '⏳ Comparing…' : 'Compare'}
 </button>
 {taxRegime?.error && <p className="text-sm mt-2" style={{ color: 'var(--text-secondary)' }}>{taxRegime.error}</p>}
 {taxRegime && !taxRegime.error && (
 <div className="grid grid-cols-2 gap-4 mt-3">
 <div className={`p-4 rounded-lg text-center ${taxRegime.recommendation === 'old' ? ' border-2 border-green-400' : ''}`} style={taxRegime.recommendation !== 'old' ? { backgroundColor: 'var(--page-bg)' } : undefined}>
 <div className="text-sm font-semibold">Old Regime</div>
 <div className="text-2xl font-bold">₹{((taxRegime.old_regime?.tax ?? taxRegime.old_regime_tax) || 0).toLocaleString('en-IN')}</div>
 {taxRegime.recommendation === 'old' && <div className="text-xs font-bold mt-1">✅ Recommended</div>}
 </div>
 <div className={`p-4 rounded-lg text-center ${taxRegime.recommendation === 'new' ? ' border-2 border-green-400' : ''}`} style={taxRegime.recommendation !== 'new' ? { backgroundColor: 'var(--page-bg)' } : undefined}>
 <div className="text-sm font-semibold">New Regime</div>
 <div className="text-2xl font-bold">₹{((taxRegime.new_regime?.tax ?? taxRegime.new_regime_tax) || 0).toLocaleString('en-IN')}</div>
 {taxRegime.recommendation === 'new' && <div className="text-xs font-bold mt-1">✅ Recommended</div>}
 </div>
 <div className="col-span-2 text-center text-sm p-2 bg-blue-50 rounded-lg" style={{ color: 'var(--text-primary)' }}>
 You save ₹{(taxRegime.savings || 0).toLocaleString('en-IN')} with the {taxRegime.recommendation} regime
 </div>
 </div>
 )}
 </div>
 </details>

 {/* Capital Gains Statement */}
 <details className="rounded-xl border p-5" style={{ borderColor: 'var(--border-primary)', backgroundColor: 'var(--card-bg)' }} onToggle={e => e.target.open && !capitalGains && !capitalGainsErr && !capitalGainsLoading && fetchCapitalGains()}>
 <summary className="text-base font-semibold cursor-pointer" style={{ color: 'var(--text-primary)' }}>📋 Capital Gains Statement</summary>
 {capitalGainsLoading && <div className="mt-3 flex items-center gap-2 text-sm" style={{ color: 'var(--text-secondary)' }}><div className="h-4 w-4 animate-spin rounded-full border-2 border-t-indigo-600" /> Calculating capital gains…</div>}
 {capitalGainsErr && (
 <div className="mt-3 rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-800">
 ⚠️ {/no holdings/i.test(capitalGainsErr) ? 'Add holdings to your portfolio first to see capital gains.' : capitalGainsErr}
 </div>
 )}
 {capitalGains && (
 <div className="mt-3 space-y-3">
 <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
 <div className="p-3 rounded-lg text-center">
 <div className="text-xs" style={{ color: 'var(--text-secondary)' }}>Equity LTCG</div>
 <div className="font-bold">₹{(capitalGains.summary?.equity_ltcg || 0).toLocaleString('en-IN')}</div>
 <div className="text-xs text-gray-400">Tax: ₹{(capitalGains.summary?.equity_ltcg_tax || 0).toLocaleString('en-IN')}</div>
 </div>
 <div className="p-3 bg-amber-50 rounded-lg text-center">
 <div className="text-xs" style={{ color: 'var(--text-secondary)' }}>Equity STCG</div>
 <div className="font-bold">₹{(capitalGains.summary?.equity_stcg || 0).toLocaleString('en-IN')}</div>
 <div className="text-xs text-gray-400">Tax: ₹{(capitalGains.summary?.equity_stcg_tax || 0).toLocaleString('en-IN')}</div>
 </div>
 <div className="p-3 rounded-lg text-center">
 <div className="text-xs" style={{ color: 'var(--text-secondary)' }}>Debt Gains</div>
 <div className="font-bold">₹{(capitalGains.summary?.debt_gains || 0).toLocaleString('en-IN')}</div>
 <div className="text-xs text-gray-400">Tax: ₹{(capitalGains.summary?.debt_tax || 0).toLocaleString('en-IN')}</div>
 </div>
 <div className="p-3 bg-red-50 rounded-lg text-center">
 <div className="text-xs" style={{ color: 'var(--text-secondary)' }}>Total Tax</div>
 <div className="text-xl font-bold ">₹{(capitalGains.summary?.total_estimated_tax || 0).toLocaleString('en-IN')}</div>
 </div>
 </div>
 {capitalGains.tax_saving_tips?.length > 0 && (
 <div className="p-3 rounded-lg">
 <div className="text-sm font-semibold mb-1">💡 Tax Saving Tips</div>
 {capitalGains.tax_saving_tips.filter(Boolean).map((tip, i) => (
 <p key={i} className="text-xs" style={{ color: 'var(--text-secondary)' }}>• {tip}</p>
 ))}
 </div>
 )}
 </div>
 )}
 </details>

 {/* Exit Load Calculator */}
 <details className="rounded-xl border p-5" style={{ borderColor: 'var(--border-primary)', backgroundColor: 'var(--card-bg)' }} onToggle={e => e.target.open && !exitLoad && !exitLoadErr && !exitLoadLoading && fetchExitLoad()}>
 <summary className="text-base font-semibold cursor-pointer" style={{ color: 'var(--text-primary)' }}>🚪 Exit Load Calculator</summary>
 {exitLoadLoading && <div className="mt-3 flex items-center gap-2 text-sm" style={{ color: 'var(--text-secondary)' }}><div className="h-4 w-4 animate-spin rounded-full border-2 border-t-indigo-600" /> Checking exit loads…</div>}
 {exitLoadErr && (
 <div className="mt-3 rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-800">
 ⚠️ {/no holdings/i.test(exitLoadErr) ? 'Add holdings to your portfolio first to calculate exit loads.' : exitLoadErr}
 </div>
 )}
 {exitLoad && (
 <div className="mt-3 space-y-3">
 <div className="p-3 bg-amber-50 rounded-lg text-sm">{exitLoad.insight}</div>
 <div className="overflow-x-auto">
 <table className="w-full text-sm">
 <thead><tr style={{ backgroundColor: 'var(--page-bg)' }}>
 <th className="p-2 text-left">Fund</th>
 <th className="p-2 text-center">Days Held</th>
 <th className="p-2 text-center">Exit Load %</th>
 <th className="p-2 text-center">Load Amount</th>
 <th className="p-2 text-center">Free Date</th>
 </tr></thead>
 <tbody>
 {exitLoad.holdings?.map((h, i) => (
 <tr key={i} className="border-t">
 <td className="p-2">{h.fund_name?.substring(0, 40)}</td>
 <td className="p-2 text-center">{h.days_held}</td>
 <td className={`p-2 text-center font-bold ${h.is_free ? '' : ''}`}>{h.exit_load_pct}%</td>
 <td className="p-2 text-center">₹{h.load_amount?.toLocaleString('en-IN')}</td>
 <td className="p-2 text-center text-xs">{h.free_date}</td>
 </tr>
 ))}
 </tbody>
 </table>
 </div>
 </div>
 )}
 </details>

 </div>
 </details>

 <SEBIDisclaimer compact />
 </div>
 )
}
