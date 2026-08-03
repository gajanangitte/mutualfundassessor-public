import { useState, useEffect, useCallback, useRef } from 'react'
import { useSearchParams, useParams, useNavigate } from 'react-router-dom'
import SEO from '../components/SEO'
import ScoringEngineNote from '../components/ScoringEngineNote'
import FundToolTabs from '../components/FundToolTabs'
import {
 LineChart, Line, BarChart, Bar, PieChart, Pie, Cell,
 XAxis, YAxis, CartesianGrid, Tooltip as RechartsTooltip, Legend, ResponsiveContainer,
} from 'recharts'
import { FiSearch, FiStar, FiRefreshCw, FiArrowLeft, FiPlus, FiTrendingUp, FiZap, FiShare2 } from 'react-icons/fi'
import api from '../lib/api'
import { exportFundScorecardPNG } from '../lib/exporters'
import { trackFundSearch, trackFundView, trackFeatureUse, bumpSessionEngagement } from '../lib/analytics'
import Tooltip from '../components/Tooltip'
import MetricCard from '../components/MetricCard'
import JargonTip from '../components/JargonTip'
import RiskOMeter from '../components/RiskOMeter'
import MarketDisclaimer from '../components/MarketDisclaimer'
import { formatINRFull as formatINR } from '../lib/format'

const PIE_COLORS = ['#6366f1', '#f59e0b', '#10b981', '#ef4444', '#3b82f6', '#8b5cf6', '#ec4899', '#14b8a6']

function returnBgStyle(val) {
 if (val == null) return {}
 return val >= 0
 ? { backgroundColor: 'rgba(22,163,74,0.1)', color: '#15803d' }
 : { backgroundColor: 'rgba(220,38,38,0.1)', color: '#b91c1c' }
}

const VERDICT_STYLE_MAP = {
 Excellent: { backgroundColor: 'rgba(22,163,74,0.15)', color: '#15803d' },
 Good: { backgroundColor: 'rgba(16,185,129,0.15)', color: '#047857' },
 Average: { backgroundColor: 'rgba(234,179,8,0.15)', color: '#a16207' },
 'Below Average': { backgroundColor: 'rgba(249,115,22,0.15)', color: '#c2410c' },
 Poor: { backgroundColor: 'rgba(220,38,38,0.15)', color: '#b91c1c' },
 Short: { backgroundColor: 'rgba(234,179,8,0.15)', color: '#a16207' },
 Low: { backgroundColor: 'rgba(234,179,8,0.15)', color: '#a16207' },
 'N/A': {},
 Trustworthy: { backgroundColor: 'rgba(22,163,74,0.15)', color: '#15803d' },
 Caution: { backgroundColor: 'rgba(249,115,22,0.15)', color: '#c2410c' },
 'Insufficient Data': {},
}

function VerdictBadge({ verdict }) {
 if (!verdict || verdict === 'N/A') return null
 const s = VERDICT_STYLE_MAP[verdict] || {}
 return (
 <span className="ml-2 inline-block rounded-full px-2 py-0.5 text-xs font-bold"
 style={Object.keys(s).length > 0 ? s : { backgroundColor: 'var(--card-bg)', color: 'var(--text-secondary)' }}>
 {verdict}
 </span>
 )
}

function Stars({ count }) {
 if (count == null) return null
 return (
 <span className="inline-flex gap-0.5">
 {Array.from({ length: 5 }, (_, i) => (
 <FiStar key={i} size={14} className={i < count ? 'fill-yellow-400 text-yellow-400' : 'text-gray-300'} />
 ))}
 </span>
 )
}

function Toast({ message, type, onClose }) {
 useEffect(() => {
 const t = setTimeout(onClose, 3000)
 return () => clearTimeout(t)
 }, [onClose])
 const bg = type === 'success' ? 'bg-green-600' : 'bg-red-600'
 return (
 <div className={`fixed right-6 top-6 z-50 rounded-lg ${bg} px-5 py-3 text-sm text-white shadow-lg`}>
 {message}
 </div>
 )
}

// Metric tooltip explanations for beginners
const METRIC_TIPS = {
 sharpe: 'Sharpe Ratio measures risk-adjusted return. Higher is better. A value above 1 is good (means the fund earns more return per unit of risk taken), above 2 is excellent.',
 sortino: 'Sortino Ratio is like Sharpe but only considers downside risk. Higher is better. It focuses on harmful volatility (losses) rather than all volatility.',
 alpha: 'Alpha measures excess return over the benchmark. Positive alpha means the fund beat its benchmark. For example, alpha of 2 means 2% better than the market index.',
 beta: 'Beta measures how much the fund moves relative to the market. Beta = 1 means it moves with the market. Beta > 1 means more volatile, < 1 means less volatile.',
 stddev: 'Standard Deviation measures how much returns fluctuate. Lower values mean more consistent returns. Higher values mean the fund is more unpredictable.',
 maxDrawdown: 'Max Drawdown is the largest peak-to-trough decline. It shows the worst-case loss you could have experienced. Lower is better.',
 expenseRatio: 'Expense Ratio is the annual fee charged by the fund (as % of assets). Lower is better. Even 0.5% difference compounds significantly over decades.',
 aum: 'AUM (Assets Under Management) is the total money managed by the fund, in crores (₹). 1 Crore = ₹1,00,00,000 (10 Million). Very large or very small AUM can affect performance.',
 turnover: 'Portfolio Turnover shows how frequently the fund manager buys/sells holdings. High turnover means more trading, which can increase costs.',
 exitLoad: 'Exit Load is a fee charged when you redeem (sell) your investment before a specified period. It discourages short-term trading.',
 lockIn: 'Lock-in Period is the minimum time you must stay invested. Common in ELSS (3 years). You cannot redeem before this period ends.',
 riskGrade: 'Risk Grade rates the overall riskiness of the fund. Lower risk grades are safer but may offer lower returns.',
 returnGrade: 'Return Grade rates the fund\'s historical return performance relative to peers. Higher grades indicate better returns.',
}

const emptyHoldingForm = {
 scheme_code: '',
 scheme_name: '',
 units: '',
 purchase_date: '',
 purchase_nav: '',
 invested_amount: '',
 is_sip: false,
 sip_amount: '',
}

export default function Explorer() {
 const [searchParams] = useSearchParams()
 const params = useParams()
 const navigate = useNavigate()

 // Search state
 const [query, setQuery] = useState('')
 const [searchResults, setSearchResults] = useState([])
 const [liveResults, setLiveResults] = useState([])
 const [searching, setSearching] = useState(false)
 const [showDropdown, setShowDropdown] = useState(false)
 const debounceRef = useRef(null)
 const dropdownRef = useRef(null)
 const refreshTimeoutRef = useRef(null)
 const activeFundLoadRef = useRef(null)
 const searchAbortRef = useRef(null)

 // Category state
 const [categories, setCategories] = useState([])
 const [activeCategory, setActiveCategory] = useState(null)

 // Fund list & detail
 const [funds, setFunds] = useState([])
 const [selectedFund, setSelectedFund] = useState(null)
 const [fundDetail, setFundDetail] = useState(null)
 const [loadingDetail, setLoadingDetail] = useState(false)
 const [detailTimeout, setDetailTimeout] = useState(false)
 const detailTimeoutRef = useRef(null)

 // Dynamic page titlefor fund detail (SEO + browser tab)
 useEffect(() => {
 if (fundDetail?.scheme_name) {
 document.title = fundDetail.scheme_name + ' — MF Assessor'
 }
 return () => { document.title = 'Find Funds — Mutual Fund Assessor' }
 }, [fundDetail?.scheme_name])

 // Analysis
 const [analyzing, setAnalyzing] = useState(false)
 const [analysisResult, setAnalysisResult] = useState(null)
 const [refreshing, setRefreshing] = useState(false)
 const [sharing, setSharing] = useState(false)

 // Fund rating & manager assessment
 const [fundRating, setFundRating] = useState(null)
 const [managerAssessment, setManagerAssessment] = useState(null)
 const [loadingAssessment, setLoadingAssessment] = useState(false)

 // ML Insights
 const [mlScore, setMlScore] = useState(null)
 const [mlRisk, setMlRisk] = useState(null)
 const [mlForecast, setMlForecast] = useState(null)
 const [mlAnomalies, setMlAnomalies] = useState(null)
 const [loadingMl, setLoadingMl] = useState(false)

 // Rolling returns (F01)
 const [rollingReturns, setRollingReturns] = useState(null)
 const [rollingPeriod, setRollingPeriod] = useState('3Y')

 // Benchmark comparison (F04)
 const [benchmarkData, setBenchmarkData] = useState(null)

 // Direct vs Regular (F05)
 const [directRegular, setDirectRegular] = useState(null)

 // Credit Quality (F07)
 const [creditQuality, setCreditQuality] = useState(null)

 // Watchlist (F10)
 const [watchlistCodes, setWatchlistCodes] = useState(new Set())
 const [alertModal, setAlertModal] = useState(null) // { fund, nav }
 useEffect(() => {
 api.get('/watchlist').then(res => {
 const data = Array.isArray(res.data) ? res.data : res.data?.items || []
 const codes = new Set(data.map(i => i.scheme_code))
 setWatchlistCodes(codes)
 }).catch(() => {})
 }, [])

 const toggleWatchlist = async (fund) => {
 const code = fund.scheme_code
 if (watchlistCodes.has(code)) {
 try {
 await api.delete(`/watchlist/${code}`)
 setWatchlistCodes(prev => { const n = new Set(prev); n.delete(code); return n })
 setToast({ message: 'Removed from watchlist', type: 'info' })
 } catch {
 setToast({ message: 'Could not remove from watchlist — please try again', type: 'error' })
 }
 } else {
 // Show alert modal for setting target price
 setAlertModal({ fund, nav: fund.latest_nav || fundDetail?.latest_nav })
 }
 }

 const addToWatchlistWithAlert = async (targetNav, direction) => {
 if (!alertModal) return
 const code = alertModal.fund.scheme_code
 const body = { scheme_code: code }
 if (targetNav) { body.target_nav = targetNav; body.alert_direction = direction || 'below' }
 try {
 await api.post('/watchlist', body)
 setWatchlistCodes(prev => new Set(prev).add(code))
 setToast({ message: targetNav ? `Watching ⭐ — alert set at ₹${targetNav}` : 'Added to watchlist ⭐', type: 'success' })
 } catch (err) {
 const msg = err?.response?.data?.detail || 'Could not add to watchlist — please try again'
 setToast({ message: msg, type: 'error' })
 }
 setAlertModal(null)
 }
 const fetchCreditQuality = async (code) => {
 try { const res = await api.get(`/funds/${code}/credit-quality`); setCreditQuality(res.data) } catch { setCreditQuality({ message: 'Credit quality data not available.' }) }
 }

 // Style Drift (F18)
 const [styleDrift, setStyleDrift] = useState(null)
 const [styleDriftLoading, setStyleDriftLoading] = useState(false)
 const fetchStyleDrift = async (code) => {
 setStyleDriftLoading(true)
 try { const res = await api.get(`/funds/${code}/style-drift`); setStyleDrift(res.data) }
 catch { setStyleDrift({ message: 'Style drift data not available for this fund.' }) }
 finally { setStyleDriftLoading(false) }
 }

 // Time Machine (i20)
 const [timeMachine, setTimeMachine] = useState(null)
 const [tmForm, setTmForm] = useState({ monthly_sip: 10000, years_ago: 5 })
 const runTimeMachine = async (code) => {
 try { const res = await api.post("/analysis/time-machine", { scheme_code: code, ...tmForm }); setTimeMachine(res.data) } catch { setTimeMachine({ error: 'Time machine data not available.' }) }
 }

 // Backtesting
 const [backtestResult, setBacktestResult] = useState(null)
 const [backtestLoading, setBacktestLoading] = useState(false)
 const runBacktest = async (code) => {
 setBacktestLoading(true)
 try { const res = await api.post("/analysis/backtest-predictions", { scheme_code: code }); setBacktestResult(res.data) } catch { setBacktestResult({ error: 'Backtest data not available.' }) } finally { setBacktestLoading(false) }
 }

 // SIP Backtest
 const [sipBacktest, setSipBacktest] = useState(null)
 const runSipBacktest = async (code) => {
 try { const res = await api.post("/analysis/backtest-sip", { scheme_code: code, monthly_sip: tmForm.monthly_sip, years_ago: tmForm.years_ago }); setSipBacktest(res.data) } catch { setSipBacktest({ error: 'SIP backtest data not available.' }) }
 }

 // Add holding modal
 const [showAddForm, setShowAddForm] = useState(false)
 const [holdingForm, setHoldingForm] = useState({ ...emptyHoldingForm })
 const [submittingHolding, setSubmittingHolding] = useState(false)

 // Toast
 const [toast, setToast] = useState(null)
 const showToast = useCallback((message, type = 'success') => setToast({ message, type }), [])

 // Clean up debounce and refresh timeout on unmount
 useEffect(() => {
 return () => {
 if (debounceRef.current) clearTimeout(debounceRef.current)
 if (searchAbortRef.current) searchAbortRef.current.abort()
 if (refreshTimeoutRef.current) clearTimeout(refreshTimeoutRef.current)
 if (detailTimeoutRef.current) clearTimeout(detailTimeoutRef.current)
 }
 }, [])

 // Fetch categories on mount
 useEffect(() => {
 api.get('/funds/categories').then((r) => setCategories(r.data ?? [])).catch(() => {})
 }, [])

 // Load cached funds on mount and when category changes
 useEffect(() => {
 const params = activeCategory ? { category: activeCategory } : {}
 api.get('/funds/list', { params }).then((r) => setFunds(r.data ?? [])).catch(() => {})
 }, [activeCategory])

 // Auto-load fund from URL /fund/:code, ?code= param, or ?q= param
 useEffect(() => {
 const code = params.code || searchParams.get('code')
 const q = searchParams.get('q')
 if (code) {
 if (searchParams.get('code') && !params.code) {
 navigate(`/fund/${code}`, { replace: true })
 return
 }
 setSelectedFund(code)
 loadFundDetail(code)
 } else if (q) {
 setQuery(q)
 handleSearchChange(q)
 } else {
 // Navigated to /explorer without code — clear fund detail
 setSelectedFund(null)
 setFundDetail(null)
 setAnalysisResult(null)
 }
 }, [params.code]) // eslint-disable-line react-hooks/exhaustive-deps

 // Close dropdown on outside click
 useEffect(() => {
 function handleClick(e) {
 if (dropdownRef.current && !dropdownRef.current.contains(e.target)) setShowDropdown(false)
 }
 document.addEventListener('mousedown', handleClick)
 return () => document.removeEventListener('mousedown', handleClick)
 }, [])

 // Debounced search — DB search first (fast), live search only if DB returns few results
 function handleSearchChange(value) {
 setQuery(value)
 if (debounceRef.current) clearTimeout(debounceRef.current)
 if (searchAbortRef.current) {
 searchAbortRef.current.abort()
 searchAbortRef.current = null
 setSearching(false)
 }
 if (value.trim().length < 2) {
 setSearchResults([])
 setLiveResults([])
 setSearching(false)
 setShowDropdown(false)
 return
 }
 debounceRef.current = setTimeout(async () => {
 setSearching(true)
 setShowDropdown(true)
 const controller = new AbortController()
 searchAbortRef.current = controller
 setLiveResults([])
 try {
 // Phase 1: Fast DB search (should be <1s with index)
 const cachedRes = await api.get('/funds/search', {
 params: { q: value },
 signal: controller.signal,
 })
 if (controller.signal.aborted) return
 const cached = cachedRes.data ?? []
 setSearchResults(cached)
 trackFundSearch(value)

 // Phase 2: Only hit live MFApi if DB returned < 5 results (avoid slow external call)
 if (cached.length < 5 && value.trim().length >= 3) {
 try {
 const liveRes = await api.get('/funds/search-live', {
 params: { q: value },
 signal: controller.signal,
 })
 if (!controller.signal.aborted) setLiveResults(liveRes.data ?? [])
 } catch (err) {
 if (err?.name === 'CanceledError' || err?.name === 'AbortError' || err?.code === 'ERR_CANCELED') return
 setLiveResults([])
 }
 }
 } catch (err) {
 if (err?.name !== 'CanceledError' && err?.name !== 'AbortError' && err?.code !== 'ERR_CANCELED') {
 setSearchResults([])
 setLiveResults([])
 }
 } finally {
 if (searchAbortRef.current === controller) setSearching(false)
 }
 }, 400)
 }

 // Combined dropdown results, deduplicated by scheme_code
 const dropdownItems = (() => {
 const seen = new Set()
 const items = []
 for (const f of searchResults) {
 if (!seen.has(f.scheme_code)) { seen.add(f.scheme_code); items.push({ ...f, source: 'cached' }) }
 }
 for (const f of liveResults) {
 if (!seen.has(f.scheme_code)) { seen.add(f.scheme_code); items.push({ ...f, source: 'live' }) }
 }
 return items
 })()

 // Select from dropdown → load detail
 function selectFund(fund) {
 setShowDropdown(false)
 setSelectedFund(fund.scheme_code)
 setAnalysisResult(null)
 setFundRating(null)
 setManagerAssessment(null)
 setMlScore(null); setMlRisk(null); setMlForecast(null); setMlAnomalies(null)
 setRollingReturns(null); setBenchmarkData(null); setDirectRegular(null); setCreditQuality(null); setStyleDrift(null)
 navigate(`/fund/${fund.scheme_code}`)
 trackFundView(fund.scheme_name, fund.scheme_code)
 }

 // Apply search as fund cards (press Enter or click search icon)
 function applySearch() {
 setShowDropdown(false)
 const combined = [...searchResults]
 const seenCodes = new Set(combined.map((f) => f.scheme_code))
 for (const f of liveResults) {
 if (!seenCodes.has(f.scheme_code)) combined.push(f)
 }
 setFunds(combined)
 setSelectedFund(null)
 setFundDetail(null)
 setAnalysisResult(null)
 setFundRating(null)
 setManagerAssessment(null)
 }

 // Filter by category
 const displayedFunds = activeCategory
 ? funds.filter((f) => f.category === activeCategory)
 : funds

 function loadMlData(code) {
 setLoadingMl(true)
 setMlScore(null); setMlRisk(null); setMlForecast(null); setMlAnomalies(null)
 Promise.allSettled([
 api.get(`/funds/${code}/ml-score`),
 api.get(`/funds/${code}/ml-risk`),
 api.get(`/funds/${code}/ml-forecast`),
 api.get(`/funds/${code}/ml-anomalies`),
 ]).then(([sc, ri, fc, an]) => {
 if (sc.status === 'fulfilled') setMlScore(sc.value.data)
 if (ri.status === 'fulfilled') setMlRisk(ri.value.data)
 if (fc.status === 'fulfilled') setMlForecast(fc.value.data)
 if (an.status === 'fulfilled') setMlAnomalies(an.value.data)
 }).finally(() => setLoadingMl(false))
 }

 async function loadFundDetail(code) {
 const loadId = Symbol()
 activeFundLoadRef.current = loadId
 setLoadingDetail(true)
 setDetailTimeout(false)
 setFundRating(null)
 setManagerAssessment(null)
 setAnalysisResult(null)
 if (detailTimeoutRef.current) clearTimeout(detailTimeoutRef.current)
 detailTimeoutRef.current = setTimeout(() => {
  if (activeFundLoadRef.current === loadId) setDetailTimeout(true)
 }, 15000)
 try {
 const res = await api.get(`/funds/${code}`)
 if (activeFundLoadRef.current !== loadId) return
 if (res.data) {
 setFundDetail(res.data)
 api.get(`/funds/${code}/rating`).then(r => { if (activeFundLoadRef.current === loadId) setFundRating(r.data) }).catch(() => {})
 loadMlData(code)
 } else {
 try {
 await api.post(`/funds/${code}/refresh`)
 const retry = await api.get(`/funds/${code}`)
 setFundDetail(retry.data)
 if (retry.data) {
 showToast('Fund fetched and cached!')
 api.get(`/funds/${code}/rating`).then(r => setFundRating(r.data)).catch(() => {})
 loadMlData(code)
 }
 } catch {
 setFundDetail(null)
 }
 }
 } catch {
 showToast('Failed to load fund details', 'error')
 } finally {
 setLoadingDetail(false)
 if (detailTimeoutRef.current) clearTimeout(detailTimeoutRef.current)
 }
 }

 async function loadManagerAssessment(code) {
 setLoadingAssessment(true)
 try {
 const res = await api.get(`/funds/${code}/manager-assessment`)
 setManagerAssessment(res.data)
 } catch {
 showToast('Manager assessment failed', 'error')
 } finally {
 setLoadingAssessment(false)
 }
 }

 async function handleAnalyze() {
 if (!fundDetail) return
 setAnalyzing(true)
 try {
 const res = await api.post(`/analysis/fund/${fundDetail.scheme_code}`, null, { skipRetry: true })
 setAnalysisResult(res.data)
 showToast('Analysis complete!')
 } catch (error) {
 const detail = error?.response?.data?.detail
 showToast(detail || 'AI analysis failed. Fund metrics remain available.', 'error')
 } finally {
 setAnalyzing(false)
 }
 }

 const [refreshCooldown, setRefreshCooldown] = useState(false)
 async function handleRefresh() {
 if (!fundDetail || refreshCooldown) return
 setRefreshing(true)
 setRefreshCooldown(true)
 try {
 await api.post(`/funds/${fundDetail.scheme_code}/refresh`)
 showToast('Data refreshed!')
 refreshTimeoutRef.current = setTimeout(() => loadFundDetail(fundDetail.scheme_code), 1500)
 } catch {
 showToast('Refresh failed', 'error')
 } finally {
 setRefreshing(false)
 // 60-second cooldown to prevent API stampede
 setTimeout(() => setRefreshCooldown(false), 60000)
 }
 }

 async function handleShareScorecard() {
 if (!fundDetail || sharing) return
 setSharing(true)
 try {
 trackFeatureUse('share_scorecard', { scheme_code: fundDetail.scheme_code })
 const result = await exportFundScorecardPNG(fundDetail, fundRating || {})
 if (result === 'downloaded') showToast('Scorecard image saved — share it anywhere!')
 else if (result === 'shared') showToast('Scorecard shared!')
 else if (result === false) showToast('Could not create scorecard image', 'error')
 } catch {
 showToast('Could not create scorecard image', 'error')
 } finally {
 setSharing(false)
 }
 }

 // Fetch rolling returns (F01)
 async function fetchRollingReturns(code, period) {
 try {
 const res = await api.get(`/funds/${code}/rolling-returns`, { params: { period } })
 setRollingReturns(res.data)
 } catch { setRollingReturns({ rolling_returns: [], error: 'Not enough NAV history for rolling returns.' }) }
 }

 // Fetch benchmark comparison (F04)
 async function fetchBenchmark(code) {
 try {
 const res = await api.get(`/funds/${code}/benchmark-comparison`)
 setBenchmarkData(res.data)
 } catch {}
 }

 // Fetch direct vs regular (F05)
 async function fetchDirectRegular(code) {
 try {
 const res = await api.get(`/funds/${code}/direct-vs-regular`, { params: { invested_amount: 100000 } })
 setDirectRegular(res.data)
 } catch {}
 }

 // Watchlist (F10)
 function openAddHolding(fund) {
 setHoldingForm({
 ...emptyHoldingForm,
 scheme_code: fund.scheme_code ?? '',
 scheme_name: fund.scheme_name ?? '',
 })
 setShowAddForm(true)
 }

 async function submitHolding(e) {
 e.preventDefault()
 setSubmittingHolding(true)
 try {
 await api.post('/portfolio/holdings', {
 scheme_code: holdingForm.scheme_code,
 scheme_name: holdingForm.scheme_name,
 units: Number(holdingForm.units),
 purchase_date: holdingForm.purchase_date,
 purchase_nav: holdingForm.purchase_nav ? Number(holdingForm.purchase_nav) : undefined,
 invested_amount: Number(holdingForm.invested_amount),
 is_sip: holdingForm.is_sip,
 sip_amount: holdingForm.is_sip && holdingForm.sip_amount ? Number(holdingForm.sip_amount) : undefined,
 })
 showToast('Fund added to portfolio!')
 setShowAddForm(false)
 } catch {
 showToast('Failed to add holding', 'error')
 } finally {
 setSubmittingHolding(false)
 }
 }

 // ────── Detail View ──────
 if (selectedFund) {
 return (
 <div className="mx-auto max-w-5xl space-y-8">
 {toast && <Toast message={toast.message} type={toast.type} onClose={() => setToast(null)} />}

 <button
 type="button"
 onClick={() => navigate('/explorer')}
 className="flex cursor-pointer items-center gap-2 text-sm font-medium "
 >
 <FiArrowLeft size={16} /> Back to results
 </button>

 {loadingDetail && !detailTimeout ? (
 <div className="space-y-5 animate-pulse">
 {/* Skeleton: Fund header */}
 <div className="rounded-2xl border p-6 shadow-sm" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
 <div className="skeleton h-8 w-3/4 mb-3" />
 <div className="flex gap-3 mb-4">
 <div className="skeleton h-5 w-24 rounded-full" />
 <div className="skeleton h-5 w-32 rounded-full" />
 </div>
 <div className="grid grid-cols-2 sm:grid-cols-4 gap-4 mt-4">
 {[...Array(4)].map((_, i) => (
 <div key={i} className="rounded-xl p-3" style={{ backgroundColor: 'var(--page-bg)' }}>
 <div className="skeleton h-3 w-16 mb-2" />
 <div className="skeleton h-6 w-24" />
 </div>
 ))}
 </div>
 </div>
 {/* Skeleton: NAV chart */}
 <div className="rounded-2xl border p-5" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
 <div className="skeleton h-5 w-32 mb-4" />
 <div className="skeleton h-[220px] w-full rounded-xl" />
 <div className="flex gap-3 mt-3">
 {['1M','3M','6M','1Y','3Y','5Y'].map(p => (
 <div key={p} className="skeleton h-7 w-10 rounded-md" />
 ))}
 </div>
 </div>
 {/* Skeleton: Returns & metrics */}
 <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
 <div className="rounded-2xl border p-5" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
 <div className="skeleton h-5 w-28 mb-4" />
 <div className="space-y-3">
 {[...Array(4)].map((_, i) => (
 <div key={i} className="flex justify-between">
 <div className="skeleton h-4 w-20" />
 <div className="skeleton h-4 w-16" />
 </div>
 ))}
 </div>
 </div>
 <div className="rounded-2xl border p-5" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
 <div className="skeleton h-5 w-28 mb-4" />
 <div className="space-y-3">
 {[...Array(4)].map((_, i) => (
 <div key={i} className="flex justify-between">
 <div className="skeleton h-4 w-24" />
 <div className="skeleton h-4 w-12" />
 </div>
 ))}
 </div>
 </div>
 </div>
 {/* Loading status bar */}
 <div className="rounded-xl border-2 px-5 py-3 flex items-center gap-3" style={{ borderColor: 'rgba(99,102,241,0.3)', backgroundColor: 'var(--card-bg)' }}>
 <div className="relative shrink-0">
 <div className="h-8 w-8 rounded-full border-[3px] animate-spin" style={{ borderColor: 'rgba(99,102,241,0.2)', borderTopColor: '#6366f1' }} />
 <span className="absolute inset-0 flex items-center justify-center text-sm">📊</span>
 </div>
 <div className="flex-1 min-w-0">
 <p className="text-sm font-bold" style={{ color: 'var(--text-primary)' }}>Loading fund details…</p>
 <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>Fetching NAV history, metrics & ratings</p>
 </div>
 <div className="h-2 w-24 rounded-full overflow-hidden" style={{ backgroundColor: 'var(--border-primary)' }}>
 <div className="h-full rounded-full bg-gradient-to-r from-indigo-500 to-purple-500 animate-loading-bar" />
 </div>
 </div>
 </div>
 ) : detailTimeout ? (
 <div className="rounded-2xl border py-16 text-center shadow-sm" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
 <p className="text-4xl">⏱️</p>
 <p className="mt-4 text-lg font-semibold" style={{ color: 'var(--text-secondary)' }}>Loading is taking too long</p>
 <p className="mt-1 text-sm" style={{ color: 'var(--text-secondary)' }}>The server may be slow or the fund data unavailable. Try again later.</p>
 <button type="button" onClick={() => { setDetailTimeout(false); setLoadingDetail(false); loadFundDetail(selectedFund) }}
  className="mt-4 px-4 py-2 rounded-lg text-sm font-semibold text-white bg-indigo-600 hover:bg-indigo-700 transition-colors">
  Retry
 </button>
 </div>
 ) : !fundDetail ? (
 <div className="rounded-2xl border py-16 text-center shadow-sm" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
 <p className="text-4xl">📭</p>
 <p className="mt-4 text-lg font-semibold" style={{ color: 'var(--text-secondary)' }}>Fund not found</p>
 <p className="mt-1 text-sm" style={{ color: 'var(--text-secondary)' }}>This fund may not be in our database yet. Try refreshing.</p>
 </div>
 ) : (
 <>
 {/* Fund Header */}
 <div className="rounded-2xl border p-6 shadow-sm" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
 <div className="flex flex-wrap items-start justify-between gap-4">
 <div>
 <h1 className="text-3xl font-bold" style={{ color: 'var(--text-primary)' }}>{fundDetail.scheme_name}</h1>
 <div className="mt-2 flex flex-wrap items-center gap-3 text-sm" style={{ color: 'var(--text-secondary)' }}>
 {fundDetail.amc && <span style={{ fontWeight: 500 }}>{fundDetail.amc}</span>}
 {fundDetail.category && (
 <span className="rounded-full px-2.5 py-0.5 text-xs font-semibold"
 style={{ backgroundColor: 'rgba(99,102,241,0.12)', color: '#4f46e5' }}>
 {fundDetail.category}
 </span>
 )}
 {fundDetail.sub_category && (
 <span className="rounded-full px-2.5 py-0.5 text-xs font-semibold"
 style={{ backgroundColor: 'var(--page-bg)', color: 'var(--text-secondary)' }}>
 {fundDetail.sub_category}
 </span>
 )}
 {fundDetail.scheme_type && <span style={{ color: 'var(--text-secondary)' }}>• {fundDetail.scheme_type}</span>}
 </div>
 <div className="mt-2">
 <Stars count={fundDetail.rating_value_research} />
 {fundDetail.risk_label && <RiskOMeter label={fundDetail.risk_label} />}
 </div>
 </div>
 <div className="text-right space-y-2">
 {/* ML Score Badge */}
 {fundRating && (
 <div className="flex flex-col items-end gap-1">
 <p className="text-xs font-medium" style={{ color: 'var(--text-secondary)' }}>ML Score</p>
 <span className="inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-sm font-bold border"
 style={
 fundRating.verdict === 'Excellent' ? { backgroundColor: 'rgba(22,163,74,0.12)', color: '#15803d', borderColor: 'rgba(22,163,74,0.3)' } :
 fundRating.verdict === 'Good' ? { backgroundColor: 'rgba(16,185,129,0.12)', color: '#047857', borderColor: 'rgba(16,185,129,0.3)' } :
 fundRating.verdict === 'Average' ? { backgroundColor: 'rgba(234,179,8,0.12)', color: '#a16207', borderColor: 'rgba(234,179,8,0.3)' } :
 fundRating.verdict === 'Below Average' ? { backgroundColor: 'rgba(249,115,22,0.12)', color: '#c2410c', borderColor: 'rgba(249,115,22,0.3)' } :
 fundRating.verdict === 'Insufficient Data' ? { backgroundColor: 'var(--page-bg)', color: 'var(--text-secondary)', borderColor: 'var(--border-primary)' } :
 { backgroundColor: 'rgba(220,38,38,0.12)', color: '#b91c1c', borderColor: 'rgba(220,38,38,0.3)' }
 }>
 {fundRating.verdict === 'Insufficient Data'
 ? <span className="text-lg">—</span>
 : <><span className="text-lg">{Number(fundRating.overall_score).toFixed(1)}</span>/10</>}
 <span className="text-sm font-semibold">{fundRating.verdict}</span>
 </span>
 </div>
 )}
 <p className="text-sm" style={{ color: 'var(--text-secondary)' }}>Latest <JargonTip term="nav" /></p>
 <p className="text-3xl font-bold" style={{ color: 'var(--accent)' }}>{formatINR(fundDetail.latest_nav)}</p>
 {fundDetail.nav_date && (
 <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>as of {new Date(fundDetail.nav_date).toLocaleDateString('en-IN')}</p>
 )}
 </div>
 </div>

 {/* Key Metrics Summary */}
 <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
 <div className="rounded-xl p-3 text-center" style={{ backgroundColor: 'var(--page-bg)' }}>
 <p className="text-xs font-semibold mb-1" style={{ color: 'var(--text-secondary)' }}>3Y Return (p.a.)</p>
 <p className="text-lg font-bold" style={{ color: (fundDetail.return_3y || 0) >= 0 ? '#15803d' : '#b91c1c' }}>
 {fundDetail.return_3y != null ? (fundDetail.return_3y >= 0 ? '+' : '') + Number(fundDetail.return_3y).toFixed(2) + '%' : '—'}
 </p>
 </div>
 <div className="rounded-xl p-3 text-center" style={{ backgroundColor: 'var(--page-bg)' }}>
 <p className="text-xs font-semibold mb-1" style={{ color: 'var(--text-secondary)' }}>Expense Ratio (BER)</p>
 <p className="text-lg font-bold" style={{ color: 'var(--text-primary)' }}>
 {fundDetail.expense_ratio != null ? Number(fundDetail.expense_ratio).toFixed(2) + '%' : '—'}
 </p>
 </div>
 <div className="rounded-xl p-3 text-center" style={{ backgroundColor: 'var(--page-bg)' }}>
 <p className="text-xs font-semibold mb-1" style={{ color: 'var(--text-secondary)' }}>AUM</p>
 <p className="text-lg font-bold" style={{ color: 'var(--text-primary)' }}>
 {fundDetail.aum_cr != null ? '₹' + Number(fundDetail.aum_cr).toLocaleString('en-IN') + ' Cr' : '—'}
 </p>
 </div>
 <div className="rounded-xl p-3 text-center" style={{ backgroundColor: 'var(--page-bg)' }}>
 <p className="text-xs font-semibold mb-1" style={{ color: 'var(--text-secondary)' }}>Sharpe Ratio</p>
 <p className="text-lg font-bold" style={{ color: 'var(--text-primary)' }}>
 {fundDetail.sharpe_ratio != null ? Number(fundDetail.sharpe_ratio).toFixed(2) : '—'}
 </p>
 </div>
 </div>
 <div className="rounded-xl p-3 text-center border-2" style={{ backgroundColor: 'rgba(220,38,38,0.06)', borderColor: 'rgba(220,38,38,0.2)' }}>
 <p className="text-xs font-semibold mb-1" style={{ color: '#b91c1c' }}>⚠️ Max Loss</p>
 <p className="text-lg font-bold" style={{ color: '#b91c1c' }}>
 {fundDetail.max_drawdown != null ? Number(fundDetail.max_drawdown).toFixed(1) + '%' : '—'}
 </p>
 <p className="text-[10px] mt-0.5" style={{ color: 'var(--text-secondary)' }}>worst peak-to-trough</p>
 </div>



 {/* Action buttons */}
 <div className="mt-5 flex flex-wrap gap-3">
 <button
 type="button"
 onClick={handleAnalyze}
 disabled={analyzing}
 className="flex cursor-pointer items-center gap-2 rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white shadow hover:bg-indigo-700 disabled:opacity-50"
 >
 <FiZap size={16} /> {analyzing ? 'Analyzing…' : 'Analyze This Fund'}
 </button>
 <button
 type="button"
 onClick={handleRefresh}
 disabled={refreshing || refreshCooldown}
 className="flex cursor-pointer items-center gap-2 rounded-lg border px-4 py-2 text-sm font-medium shadow-sm hover:opacity-80 disabled:opacity-50 disabled:cursor-not-allowed"
 style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)', color: 'var(--text-primary)' }}
 title={refreshCooldown ? 'Please wait 60s between refreshes' : 'Fetch latest data from sources'}
 >
 <FiRefreshCw size={16} className={refreshing ? 'animate-spin' : ''} /> {refreshCooldown ? 'Cooling down…' : 'Refresh Data'}
 </button>
 <button
 type="button"
 onClick={() => openAddHolding(fundDetail)}
 className="flex cursor-pointer items-center gap-2 rounded-lg border px-4 py-2 text-sm font-medium shadow-sm"
 style={{ borderColor: 'var(--border-primary)', backgroundColor: 'var(--card-bg)', color: 'var(--text-primary)' }}
 >
 <FiPlus size={16} /> Add to Portfolio
 </button>
 <button
 type="button"
 onClick={() => toggleWatchlist(fundDetail)}
 className="flex cursor-pointer items-center gap-2 rounded-lg border px-4 py-2 text-sm font-medium shadow-sm transition-colors"
 style={watchlistCodes.has(fundDetail.scheme_code)
 ? { borderColor: '#f59e0b', backgroundColor: 'rgba(245,158,11,0.1)', color: '#d97706' }
 : { borderColor: 'var(--border-primary)', backgroundColor: 'var(--card-bg)', color: 'var(--text-primary)' }
 }
 >
 <FiStar size={16} /> {watchlistCodes.has(fundDetail.scheme_code) ? 'Watching ★' : 'Add to Watchlist'}
 </button>
 <button
 type="button"
 onClick={handleShareScorecard}
 disabled={sharing}
 className="flex cursor-pointer items-center gap-2 rounded-lg border px-4 py-2 text-sm font-medium shadow-sm hover:opacity-80 disabled:opacity-50 disabled:cursor-not-allowed"
 style={{ borderColor: 'var(--border-primary)', backgroundColor: 'var(--card-bg)', color: 'var(--text-primary)' }}
 title="Download a branded scorecard image to share on Instagram, WhatsApp, or Reddit"
 >
 <FiShare2 size={16} /> {sharing ? 'Creating…' : 'Share Scorecard'}
 </button>
 </div>
 </div>

 {/* AI Analysis — loading skeleton or results */}
 {(analyzing || analysisResult) && (
 <section className="rounded-2xl border p-6 shadow-sm" style={{ borderColor: 'rgba(99,102,241,0.3)', backgroundColor: 'var(--page-bg)' }}>
 <div className="mb-4 flex items-center gap-2">
 <FiZap className="text-indigo-400" size={20} />
 <h2 className="text-lg font-semibold" style={{ color: 'var(--text-primary)' }}>AI Analysis</h2>
 {analyzing && <span className="ml-2 text-xs font-medium px-2 py-0.5 rounded-full animate-pulse" style={{ backgroundColor: 'rgba(99,102,241,0.15)', color: '#6366f1' }}>Analyzing…</span>}
 </div>
 {analyzing && !analysisResult ? (
 <div className="space-y-3 animate-pulse">
 <div className="flex items-center gap-3">
 <div className="h-8 w-24 rounded-lg" style={{ backgroundColor: 'var(--border-primary)' }} />
 <div className="h-8 w-16 rounded-lg" style={{ backgroundColor: 'var(--border-primary)' }} />
 </div>
 <div className="h-4 w-3/4 rounded" style={{ backgroundColor: 'var(--border-primary)' }} />
 <div className="h-4 w-1/2 rounded" style={{ backgroundColor: 'var(--border-primary)' }} />
 <div className="h-4 w-2/3 rounded" style={{ backgroundColor: 'var(--border-primary)' }} />
 <div className="grid grid-cols-2 gap-3 mt-2">
 <div className="h-16 rounded-lg" style={{ backgroundColor: 'var(--border-primary)' }} />
 <div className="h-16 rounded-lg" style={{ backgroundColor: 'var(--border-primary)' }} />
 </div>
 </div>
 ) : analysisResult ? (
 <div className="space-y-4">
 {analysisResult.overall_score != null && (
 <div className="flex items-center gap-3">
 <span className="text-sm font-medium" style={{ color: 'var(--text-secondary)' }}>AI Analysis Score:</span>
 <span className="text-2xl font-bold text-indigo-500">{analysisResult.overall_score}/10</span>
 </div>
 )}
 {analysisResult.risk_rating && (
 <p className="text-sm" style={{ color: 'var(--text-secondary)' }}><span className="font-medium" style={{ color: 'var(--text-secondary)' }}>Risk Rating:</span> {analysisResult.risk_rating}</p>
 )}
 {analysisResult.recommendation && (
 <p className="text-sm" style={{ color: 'var(--text-secondary)' }}><span className="font-medium" style={{ color: 'var(--text-secondary)' }}>Recommendation:</span> {analysisResult.recommendation}</p>
 )}
 {analysisResult.future_outlook && (
 <p className="text-sm" style={{ color: 'var(--text-secondary)' }}><span className="font-medium" style={{ color: 'var(--text-secondary)' }}>Outlook:</span> {analysisResult.future_outlook}</p>
 )}
 {analysisResult.manager_verdict && (
 <p className="text-sm" style={{ color: 'var(--text-secondary)' }}><span className="font-medium" style={{ color: 'var(--text-secondary)' }}>Manager Verdict:</span> {analysisResult.manager_verdict}</p>
 )}
 {analysisResult.cost_verdict && (
 <p className="text-sm" style={{ color: 'var(--text-secondary)' }}><span className="font-medium" style={{ color: 'var(--text-secondary)' }}>Cost Verdict:</span> {analysisResult.cost_verdict}</p>
 )}
 {analysisResult.pros?.length > 0 && (
 <div>
 <p className="text-sm font-medium text-green-500">✅ Pros</p>
 <ul className="ml-4 mt-1 list-disc space-y-1 text-sm" style={{ color: 'var(--text-secondary)' }}>
 {analysisResult.pros.map((p, i) => <li key={p.slice(0,30)+i}>{p}</li>)}
 </ul>
 </div>
 )}
 {analysisResult.cons?.length > 0 && (
 <div>
 <p className="text-sm font-medium text-red-500">⚠️ Cons</p>
 <ul className="ml-4 mt-1 list-disc space-y-1 text-sm" style={{ color: 'var(--text-secondary)' }}>
 {analysisResult.cons.map((c, i) => <li key={c.slice(0,30)+i}>{c}</li>)}
 </ul>
 </div>
 )}
 </div>
 ) : null}
 </section>
 )}

 {/* Returns overview with verdicts */}
 <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
 {[
 { label: '1Y Return', value: fundDetail.return_1y, ratingKey: 'return_1y', tip: 'Annualised return over the last 1 year.' },
 { label: '3Y Return (p.a.)', value: fundDetail.return_3y, ratingKey: 'return_3y', tip: 'Annualised (CAGR) return over the last 3 years. Better indicator of consistency than 1Y.' },
 { label: '5Y Return (p.a.)', value: fundDetail.return_5y, ratingKey: 'return_5y', tip: 'Annualised (CAGR) return over the last 5 years. A good measure for long-term performance.' },
 { label: '10Y Return (p.a.)', value: fundDetail.return_10y, ratingKey: 'return_10y', tip: 'Annualised (CAGR) return over the last 10 years. Shows long-term track record.' },
 ].map(({ label, value, ratingKey, tip }) => {
 const rm = fundRating?.metrics?.[ratingKey]
 return (
 <div key={label} className="rounded-xl p-4 shadow-sm border"
 style={value == null
 ? { backgroundColor: 'var(--card-bg)', color: 'var(--text-secondary)', borderColor: 'var(--border-primary)' }
 : { ...returnBgStyle(value), borderColor: 'transparent' }}>
 <div className="flex items-center justify-between">
 <div className="flex items-center gap-1 text-sm font-medium" style={{ color: 'var(--text-secondary)' }}>
 {label}
 <Tooltip text={tip} />
 </div>
 {rm && <VerdictBadge verdict={rm.verdict} />}
 </div>
 <p className="mt-2 text-2xl font-bold" style={{ color: value != null ? undefined : 'var(--text-secondary)' }}>
 {value != null ? `${value >= 0 ? '+' : ''}${value.toFixed(2)}%` : '—'}
 </p>
 </div>
 )
 })}
 </div>

 {/* Key Metrics with verdicts */}
 <section className="space-y-3">
 <h2 className="text-lg font-semibold" style={{ color: 'var(--text-primary)' }}>Key Metrics</h2>
 <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
 {[
 { label: 'Sharpe Ratio', value: fundDetail.sharpe_ratio, fmt: (v) => (Number(v) || 0).toFixed(2), ratingKey: 'sharpe_ratio', tip: METRIC_TIPS.sharpe },
 { label: 'Sortino Ratio', value: fundDetail.sortino_ratio, fmt: (v) => (Number(v) || 0).toFixed(2), ratingKey: 'sortino_ratio', tip: METRIC_TIPS.sortino },
 { label: 'Alpha', value: fundDetail.alpha, fmt: (v) => `${v >= 0 ? '+' : ''}${(Number(v) || 0).toFixed(2)}`, ratingKey: 'alpha', tip: METRIC_TIPS.alpha },
 { label: 'Beta', value: fundDetail.beta, fmt: (v) => (Number(v) || 0).toFixed(2), ratingKey: 'beta', tip: METRIC_TIPS.beta },
 { label: 'Std Deviation', value: fundDetail.std_deviation, fmt: (v) => `${(Number(v) || 0).toFixed(2)}%`, ratingKey: 'std_deviation', tip: METRIC_TIPS.stddev },
 { label: 'Max Drawdown', value: fundDetail.max_drawdown, fmt: (v) => `${(Number(v) || 0).toFixed(2)}%`, ratingKey: null, tip: METRIC_TIPS.maxDrawdown },
 ].map(({ label, value, fmt, ratingKey, tip }) => {
 const jargonMap = { 'Sharpe Ratio': 'sharpe ratio', 'Sortino Ratio': 'sortino ratio', 'Alpha': 'alpha', 'Beta': 'beta', 'Max Drawdown': 'max drawdown', 'Expense Ratio': 'expense ratio', 'AUM': 'aum' }
 const rm = ratingKey ? fundRating?.metrics?.[ratingKey] : null
 return (
 <div key={label} className="rounded-xl p-4 border shadow-sm" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
 <div className="flex items-center justify-between">
 <div className="flex items-center gap-1 text-sm font-medium" style={{ color: 'var(--text-secondary)' }}>
 {jargonMap[label] ? <JargonTip term={jargonMap[label]}>{label}</JargonTip> : label}
 <Tooltip text={tip} />
 </div>
 {rm && <VerdictBadge verdict={rm.verdict} />}
 </div>
 <p className="mt-2 text-xl font-bold" style={{ color: 'var(--text-primary)' }}>{value != null ? fmt(value) : '—'}</p>
 </div>
 )
 })}
 </div>
 </section>

 {/* Advanced Risk Metrics */}
 {(fundDetail.treynor_ratio != null || fundDetail.information_ratio != null || fundDetail.r_squared != null || fundDetail.tracking_error != null || fundDetail.upside_capture != null || fundDetail.downside_capture != null) && (
 <section className="space-y-3">
 <h2 className="text-lg font-semibold" style={{ color: 'var(--text-primary)' }}>Advanced Risk Metrics</h2>
 <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
 {fundDetail.treynor_ratio != null && (
 <MetricCard label="Treynor Ratio" value={(Number(fundDetail.treynor_ratio) || 0).toFixed(2)} tooltip="Return per unit of market risk. Higher = better risk-adjusted returns" colorCode={fundDetail.treynor_ratio >= 0 ? 'green' : 'red'} />
 )}
 {fundDetail.information_ratio != null && (
 <MetricCard label="Information Ratio" value={(Number(fundDetail.information_ratio) || 0).toFixed(2)} tooltip="Consistency of beating benchmark. >0.5 = good, >1 = excellent" colorCode={fundDetail.information_ratio >= 1 ? 'green' : fundDetail.information_ratio >= 0.5 ? 'yellow' : 'red'} />
 )}
 {fundDetail.r_squared != null && (
 <MetricCard label="R-Squared" value={`${(Number(fundDetail.r_squared) || 0).toFixed(1)}%`} tooltip="How closely fund tracks benchmark. >85% = index-like, <70% = truly active" colorCode={fundDetail.r_squared >= 85 ? 'yellow' : 'green'} />
 )}
 {fundDetail.tracking_error != null && (
 <MetricCard label="Tracking Error" value={`${(Number(fundDetail.tracking_error) || 0).toFixed(2)}%`} tooltip="How much fund deviates from benchmark. Lower = more predictable" colorCode={fundDetail.tracking_error <= 5 ? 'green' : 'yellow'} />
 )}
 {fundDetail.upside_capture != null && (
 <MetricCard label="Upside Capture" value={`${(Number(fundDetail.upside_capture) || 0).toFixed(1)}%`} tooltip="% of market gains captured. >100% = outperforms in bull markets" colorCode={fundDetail.upside_capture > 100 ? 'green' : 'yellow'} />
 )}
 {fundDetail.downside_capture != null && (
 <MetricCard label="Downside Capture" value={`${(Number(fundDetail.downside_capture) || 0).toFixed(1)}%`} tooltip="% of market losses captured. <100% = better downside protection" colorCode={fundDetail.downside_capture < 100 ? 'green' : 'red'} />
 )}
 </div>
 </section>
 )}

 {/* Fund info row with verdicts */}
 <section className="space-y-3">
 <h2 className="text-lg font-semibold" style={{ color: 'var(--text-primary)' }}>Fund Information</h2>
 <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
 {[
 { label: 'Expense Ratio', value: fundDetail.expense_ratio, fmt: (v) => `${(Number(v) || 0).toFixed(2)}%`, ratingKey: 'expense_ratio', tip: METRIC_TIPS.expenseRatio },
 { label: 'AUM', value: fundDetail.aum_cr, fmt: (v) => `₹${v.toLocaleString('en-IN')} Cr`, ratingKey: 'aum_cr', tip: METRIC_TIPS.aum },
 { label: 'Fund Manager Tenure', value: fundDetail.fund_manager_tenure_years, fmt: (v) => `${v} years`, ratingKey: 'fund_manager_tenure', tip: 'How long the current manager has managed this fund. Longer = more experience with this fund.' },
 ].map(({ label, value, fmt, ratingKey, tip }) => {
 const rm = fundRating?.metrics?.[ratingKey]
 return (
 <div key={label} className="rounded-xl p-4 border shadow-sm" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
 <div className="flex items-center justify-between">
 <div className="flex items-center gap-1 text-sm font-medium" style={{ color: 'var(--text-secondary)' }}>
 {label}
 <Tooltip text={tip} />
 </div>
 {rm && <VerdictBadge verdict={rm.verdict} />}
 </div>
 <p className="mt-2 text-xl font-bold" style={{ color: 'var(--text-primary)' }}>{value != null ? fmt(value) : '—'}</p>
 </div>
 )
 })}
 <MetricCard label="Portfolio Turnover" value={fundDetail.portfolio_turnover != null ? `${(Number(fundDetail.portfolio_turnover) || 0).toFixed(1)}%` : '—'} tooltip={METRIC_TIPS.turnover} colorCode="yellow" />
 {fundDetail.fund_manager && (
 <MetricCard label="Fund Manager" value={fundDetail.fund_manager} tooltip="The person managing the fund's investments." colorCode="green" />
 )}
 {fundDetail.exit_load && (
 <MetricCard label="Exit Load" value={fundDetail.exit_load} tooltip={METRIC_TIPS.exitLoad} colorCode="yellow" />
 )}
 {fundDetail.lock_in_period && (
 <MetricCard label="Lock-in Period" value={fundDetail.lock_in_period} tooltip={METRIC_TIPS.lockIn} colorCode="yellow" />
 )}
 {fundDetail.risk_grade && (
 <MetricCard label="Risk Grade" value={fundDetail.risk_grade} tooltip={METRIC_TIPS.riskGrade} colorCode={fundDetail.risk_grade === 'Low' ? 'green' : fundDetail.risk_grade === 'High' ? 'red' : 'yellow'} />
 )}
 {fundDetail.return_grade && (
 <MetricCard label="Return Grade" value={fundDetail.return_grade} tooltip={METRIC_TIPS.returnGrade} colorCode="green" />
 )}
 </div>
 </section>

 {/* Fund Manager & AI Assessment */}
 <section className="space-y-3">
 <div className="flex items-center justify-between">
 <h2 className="text-lg font-semibold" style={{ color: 'var(--text-primary)' }}>Fund Manager</h2>
 {fundDetail.fund_manager && !managerAssessment && (
 <button
 type="button"
 onClick={() => loadManagerAssessment(fundDetail.scheme_code)}
 disabled={loadingAssessment}
 className="flex cursor-pointer items-center gap-1.5 rounded-lg bg-purple-600 px-3 py-1.5 text-sm font-medium text-white shadow hover:bg-purple-700 disabled:opacity-50"
 >
 <FiZap size={12} /> {loadingAssessment ? 'Assessing…' : 'AI Manager Check'}
 </button>
 )}
 </div>
 <div className="rounded-2xl border p-6 shadow-sm" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
 <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
 {fundDetail.fund_manager && (
 <div>
 <p className="text-sm font-medium" style={{ color: 'var(--text-secondary)' }}>Manager Name</p>
 <p className="mt-1 text-lg font-semibold" style={{ color: 'var(--text-primary)' }}>{fundDetail.fund_manager}</p>
 </div>
 )}
 {fundDetail.fund_manager_tenure_years != null && (
 <div>
 <p className="text-sm font-medium" style={{ color: 'var(--text-secondary)' }}>Tenure</p>
 <div className="mt-1 flex items-center gap-2">
 <p className="text-lg font-semibold" style={{ color: 'var(--text-primary)' }}>{fundDetail.fund_manager_tenure_years} years</p>
 <VerdictBadge verdict={fundRating?.metrics?.fund_manager_tenure?.verdict} />
 </div>
 </div>
 )}
 {fundDetail.fund_manager_num_funds != null && (
 <div>
 <p className="text-sm font-medium" style={{ color: 'var(--text-secondary)' }}>Funds Managed</p>
 <p className="mt-1 text-lg font-semibold" style={{ color: 'var(--text-primary)' }}>{fundDetail.fund_manager_num_funds}</p>
 {fundDetail.fund_manager_num_funds > 5 && (
 <p className="mt-1 text-sm font-medium ">⚠️ Manager stretched across many funds</p>
 )}
 </div>
 )}
 {fundDetail.fund_manager_change_count != null && (
 <div>
 <p className="text-sm font-medium" style={{ color: 'var(--text-secondary)' }}>Manager Changes</p>
 <p className="mt-1 text-lg font-semibold" style={{ color: 'var(--text-primary)' }}>{fundDetail.fund_manager_change_count}</p>
 {fundDetail.fund_manager_change_count > 2 && (
 <p className="mt-1 text-sm font-medium ">⚠️ Frequent manager changes — instability risk</p>
 )}
 </div>
 )}
 {fundDetail.style_drift_score != null && (
 <div>
 <div className="flex items-center gap-2">
 <p className="text-sm font-medium" style={{ color: 'var(--text-secondary)' }}>Style Drift Score</p>
 <Tooltip text="Measures how much the fund's investment style has changed. Lower is better." />
 </div>
 <div className="mt-1 flex items-center gap-3">
 <p className="text-lg font-semibold" style={{ color: 'var(--text-primary)' }}>{(Number(fundDetail.style_drift_score) || 0).toFixed(2)}</p>
 <span className={`rounded-full px-2.5 py-0.5 text-xs font-semibold ${
 fundDetail.style_drift_score < 0.3 ? ' ' :
 fundDetail.style_drift_score <= 0.6 ? ' text-yellow-700' :
 ' '
 }`}>
 {fundDetail.style_drift_score < 0.3 ? 'Low' : fundDetail.style_drift_score <= 0.6 ? 'Moderate' : 'High'}
 </span>
 </div>
 </div>
 )}
 {!fundDetail.fund_manager && (
 <p className="text-sm col-span-full" style={{ color: 'var(--text-secondary)' }}>No fund manager data available.</p>
 )}
 </div>

 {/* AI Manager Assessment Result */}
 {managerAssessment && (
 <div className={`mt-5 rounded-xl border p-5 ${
 managerAssessment.verdict === 'Trustworthy' ? ' ' :
 managerAssessment.verdict === 'Caution' ? ' ' :
 ''
 }`}>
 <div className="flex items-center gap-3 mb-3">
 <span className="text-lg">🤖</span>
 <h3 className="text-base font-bold" style={{ color: 'var(--text-secondary)' }}>AI Manager Assessment</h3>
 <VerdictBadge verdict={managerAssessment.verdict} />
 {managerAssessment.cached && (
 <span className="rounded-full px-2 py-0.5 text-xs font-semibold ">Cached</span>
 )}
 </div>
 <p className="text-sm leading-relaxed" style={{ color: 'var(--text-secondary)' }}>{managerAssessment.summary}</p>
 {managerAssessment.strengths?.length > 0 && (
 <div className="mt-3">
 <p className="text-sm font-bold ">✅ Strengths</p>
 <ul className="ml-4 mt-1 list-disc text-xs space-y-0.5" style={{ color: 'var(--text-secondary)' }}>
 {managerAssessment.strengths.map((s, i) => <li key={i}>{s}</li>)}
 </ul>
 </div>
 )}
 {managerAssessment.concerns?.length > 0 && (
 <div className="mt-3">
 <p className="text-sm font-bold ">⚠️ Concerns</p>
 <ul className="ml-4 mt-1 list-disc text-xs space-y-0.5" style={{ color: 'var(--text-secondary)' }}>
 {managerAssessment.concerns.map((c, i) => <li key={i}>{c}</li>)}
 </ul>
 </div>
 )}
 </div>
 )}
 {loadingAssessment && (
 <div className="mt-4 rounded-xl border-2 px-5 py-4 overflow-hidden" style={{ borderColor: 'rgba(99,102,241,0.3)', backgroundColor: 'var(--card-bg)' }}>
 <div className="flex items-center gap-3 mb-3">
 <div className="relative">
 <div className="h-8 w-8 rounded-full border-[3px] animate-spin" style={{ borderColor: 'rgba(99,102,241,0.2)', borderTopColor: '#6366f1' }} />
 <span className="absolute inset-0 flex items-center justify-center text-sm">🔍</span>
 </div>
 <div>
 <p className="text-base font-bold" style={{ color: 'var(--text-primary)' }}>Analyzing fund manager…</p>
 <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>Checking consistency, style drift & alpha generation</p>
 </div>
 </div>
 <div className="h-2 w-full rounded-full overflow-hidden" style={{ backgroundColor: 'var(--border-primary)' }}>
 <div className="h-full rounded-full bg-gradient-to-r from-indigo-500 to-purple-500 animate-loading-bar" />
 </div>
 </div>
 )}
 </div>
 </section>

 {/* Cost Analysis */}
 {(fundDetail.expense_ratio != null && fundDetail.expense_ratio_category_avg != null) && (
 <section className="space-y-3">
 <h2 className="text-lg font-semibold" style={{ color: 'var(--text-primary)' }}>Cost Analysis</h2>
 <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
 <MetricCard
 label="Expense Ratio vs Category Avg"
 value={`${(Number(fundDetail.expense_ratio) || 0).toFixed(2)}% vs ${(Number(fundDetail.expense_ratio_category_avg) || 0).toFixed(2)}%`}
 tooltip="Compares fund's expense ratio to the category average. Lower than average means the fund is cost-efficient."
 colorCode={fundDetail.expense_ratio < fundDetail.expense_ratio_category_avg ? 'green' : 'red'}
 />
 </div>
 </section>
 )}

 {/* Consistency Metrics */}
 {fundDetail.consistency_metrics && (
 <section className="space-y-3">
 <h2 className="text-lg font-semibold" style={{ color: 'var(--text-primary)' }}>Consistency Metrics</h2>
 <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
 {fundDetail.consistency_metrics.win_rate != null && (
 <MetricCard
 label="Win Rate vs Benchmark"
 value={`${(Number(fundDetail.consistency_metrics.win_rate) || 0).toFixed(1)}%`}
 tooltip="% of months the fund beat its benchmark"
 colorCode={fundDetail.consistency_metrics.win_rate >= 50 ? 'green' : 'red'}
 />
 )}
 {fundDetail.consistency_metrics.up_capture != null && (
 <MetricCard
 label="Up Capture"
 value={`${(Number(fundDetail.consistency_metrics.up_capture) || 0).toFixed(1)}%`}
 tooltip="% of benchmark gains captured during up months"
 colorCode={fundDetail.consistency_metrics.up_capture > 100 ? 'green' : 'yellow'}
 />
 )}
 {fundDetail.consistency_metrics.down_capture != null && (
 <MetricCard
 label="Down Capture"
 value={`${(Number(fundDetail.consistency_metrics.down_capture) || 0).toFixed(1)}%`}
 tooltip="% of benchmark losses captured during down months. Lower is better."
 colorCode={fundDetail.consistency_metrics.down_capture < 100 ? 'green' : 'red'}
 />
 )}
 {fundDetail.consistency_metrics.recovery_days_avg != null && (
 <MetricCard
 label="Recovery Speed"
 value={`${Math.round(fundDetail.consistency_metrics.recovery_days_avg)} days`}
 tooltip="Average trading days to recover from drawdowns"
 colorCode={fundDetail.consistency_metrics.recovery_days_avg <= 60 ? 'green' : fundDetail.consistency_metrics.recovery_days_avg <= 120 ? 'yellow' : 'red'}
 />
 )}
 </div>
 </section>
 )}

 {/* NAV History Chart */}
 {fundDetail.historical_nav && fundDetail.historical_nav.length > 0 && (
 <section className="rounded-2xl border p-6 shadow-sm" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
 <h2 className="mb-4 text-lg font-semibold" style={{ color: 'var(--text-secondary)' }}><JargonTip term="nav">NAV</JargonTip> History</h2>
 <ResponsiveContainer width="100%" height={300}>
 <LineChart data={[...fundDetail.historical_nav].reverse()}>
 <CartesianGrid strokeDasharray="3 3" stroke="#94a3b8" />
 <XAxis dataKey="date" tick={{ fontSize: 11 }} interval="preserveStartEnd" />
 <YAxis domain={['auto', 'auto']} tick={{ fontSize: 11 }} />
 <RechartsTooltip formatter={(v) => [`₹${Number(v).toFixed(4)}`, 'NAV']} />
 <Line type="monotone" dataKey="nav" stroke="#6366f1" strokeWidth={2} dot={false} />
 </LineChart>
 </ResponsiveContainer>
 </section>
 )}

 {/* Rolling Returns (F01) */}
 <details className="rounded-2xl border p-6 shadow-sm" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }} onToggle={e => { if (e.target.open && !rollingReturns) fetchRollingReturns(fundDetail.scheme_code, rollingPeriod) }}>
 <summary className="cursor-pointer text-lg font-semibold" style={{ color: 'var(--text-secondary)' }}>📊 Rolling Returns</summary>
 <div className="mt-3">
 <div className="flex gap-2 mb-3">
 {['1Y', '3Y', '5Y'].map(p => (
 <button key={p} onClick={() => { setRollingPeriod(p); fetchRollingReturns(fundDetail.scheme_code, p) }}
 className={`px-3 py-1.5 rounded-lg text-sm font-medium transition-colors ${rollingPeriod === p ? 'bg-indigo-600 text-white shadow-sm' : ''}`}
 style={rollingPeriod !== p ? { backgroundColor: 'var(--page-bg)', color: 'var(--text-secondary)' } : {}}>{p}</button>
 ))}
 </div>
 {rollingReturns?.rolling_returns && Array.isArray(rollingReturns.rolling_returns) && rollingReturns.rolling_returns.length > 0 ? (
 <div>
 <ResponsiveContainer width="100%" height={240}>
 <LineChart data={rollingReturns.rolling_returns.map(d => ({
 date: d.date,
 return: Number((d.return_pct * 100).toFixed(1)),
 }))}>
 <CartesianGrid strokeDasharray="3 3" stroke="var(--border-primary)" />
 <XAxis dataKey="date" tick={{ fontSize: 10 }} interval="preserveStartEnd" />
 <YAxis tickFormatter={v => `${v}%`} tick={{ fontSize: 11 }} />
 <RechartsTooltip formatter={v => [`${v}%`, `${rollingPeriod} Return`]} labelStyle={{ fontSize: 11 }} />
 <Line type="monotone" dataKey="return" stroke="#6366f1" strokeWidth={2} dot={false} />
 </LineChart>
 </ResponsiveContainer>
 <div className="mt-2 flex gap-4 text-xs" style={{ color: 'var(--text-secondary)' }}>
 <span>Min: <b className="text-red-500">{(Math.min(...rollingReturns.rolling_returns.map(d => d.return_pct)) * 100).toFixed(1)}%</b></span>
 <span>Max: <b className="text-green-500">{(Math.max(...rollingReturns.rolling_returns.map(d => d.return_pct)) * 100).toFixed(1)}%</b></span>
 <span>Avg: <b>{(rollingReturns.rolling_returns.reduce((s, d) => s + d.return_pct, 0) / rollingReturns.rolling_returns.length * 100).toFixed(1)}%</b></span>
 <span>Points: {rollingReturns.rolling_returns.length}</span>
 </div>
 </div>
 ) : rollingReturns ? (
 <p className="text-sm mt-2" style={{ color: 'var(--text-secondary)' }}>Not enough NAV history for {rollingPeriod} rolling returns.</p>
 ) : (
 <div className="mt-3 space-y-2 animate-pulse">
 <div className="h-[240px] rounded-xl" style={{ backgroundColor: 'var(--bg-secondary)' }} />
 <div className="flex gap-4">
 {[1,2,3,4].map(i => <div key={i} className="h-4 w-16 rounded" style={{ backgroundColor: 'var(--bg-secondary)' }} />)}
 </div>
 </div>
 )}
 </div>
 </details>

 {/* Benchmark Comparison (F04) */}
 <details className="rounded-2xl border p-6 shadow-sm" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }} onToggle={(e) => { if (e.target.open && !benchmarkData) fetchBenchmark(fundDetail.scheme_code) }}>
 <summary className="cursor-pointer text-lg font-semibold" style={{ color: 'var(--text-secondary)' }}>📈 Benchmark Comparison</summary>
 {benchmarkData ? (
 benchmarkData.metrics_available === false ? (
 <div className="mt-3 space-y-2">
 <p className="text-sm" style={{ color: 'var(--text-primary)' }}>
 Benchmark: <b>{benchmarkData.benchmark_name}</b>
 </p>
 <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>
 {benchmarkData.metrics_note || 'Risk metrics unavailable for this fund.'}
 </p>
 </div>
 ) : (
 <div>
 <p className="text-xs mb-2" style={{ color: 'var(--text-secondary)' }}>
 vs <b>{benchmarkData.benchmark_name}</b>
 </p>
 <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
 <div className="p-3 rounded-lg text-center" style={{ backgroundColor: 'var(--page-bg)' }}>
 <div className="text-xs" style={{ color: 'var(--text-secondary)' }}>Alpha</div>
 <div className={`text-lg font-bold ${benchmarkData.alpha > 0 ? 'text-green-500' : 'text-red-500'}`}>
   {benchmarkData.alpha > 0 ? '+' : ''}{benchmarkData.alpha?.toFixed(2)}%
 </div>
 </div>
 <div className="p-3 rounded-lg text-center" style={{ backgroundColor: 'var(--page-bg)' }}>
 <div className="text-xs" style={{ color: 'var(--text-secondary)' }}>Beta</div>
 <div className="text-lg font-bold" style={{ color: 'var(--text-primary)' }}>{benchmarkData.beta?.toFixed(2)}</div>
 </div>
 <div className="p-3 rounded-lg text-center" style={{ backgroundColor: 'var(--page-bg)' }}>
 <div className="text-xs" style={{ color: 'var(--text-secondary)' }}>Upside Capture</div>
 <div className="text-lg font-bold text-green-500">{benchmarkData.upside_capture != null ? `${benchmarkData.upside_capture}%` : '—'}</div>
 </div>
 <div className="p-3 rounded-lg text-center" style={{ backgroundColor: 'var(--page-bg)' }}>
 <div className="text-xs" style={{ color: 'var(--text-secondary)' }}>Downside Capture</div>
 <div className="text-lg font-bold text-red-500">{benchmarkData.downside_capture != null ? `${benchmarkData.downside_capture}%` : '—'}</div>
 </div>
 </div>
 </div>
 )
 ) : (
 <div className="grid grid-cols-2 md:grid-cols-4 gap-3 mt-3 animate-pulse">
 {[1,2,3,4].map(i => <div key={i} className="h-20 rounded-lg" style={{ backgroundColor: 'var(--bg-secondary)' }} />)}
 </div>
 )}
 </details>

 {/* Direct vs Regular (F05) */}
 <details className="rounded-2xl border p-6 shadow-sm" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }} onToggle={(e) => { if (e.target.open && !directRegular) fetchDirectRegular(fundDetail.scheme_code) }}>
 <summary className="cursor-pointer text-lg font-semibold" style={{ color: 'var(--text-secondary)' }}>💰 Direct vs Regular Plan</summary>
 {directRegular && directRegular.er_difference > 0 ? (
 <div className="mt-3 p-4 rounded-lg" style={{ backgroundColor: 'rgba(34,197,94,0.1)' }}>
 <p className="text-sm" style={{ color: 'var(--text-primary)' }}>ER Difference: <b>{directRegular.er_difference}%</b></p>
 <p className="text-sm" style={{ color: 'var(--text-primary)' }}>{directRegular.is_direct_plan ? 'Already saving' : 'Save'} ₹{directRegular.savings_10yr?.toLocaleString()} over 10 years (per ₹1L invested)</p>
 <p className="text-sm" style={{ color: 'var(--text-primary)' }}>{directRegular.is_direct_plan ? 'Already saving' : 'Save'} ₹{directRegular.savings_20yr?.toLocaleString()} over 20 years (per ₹1L invested)</p>
 {directRegular.note && (
 <p className="text-xs mt-2" style={{ color: 'var(--text-secondary)' }}>{directRegular.note}</p>
 )}
 {directRegular.switch_recommended && (
 <p className="text-green-500 font-semibold mt-2">✅ Switching to Direct plan recommended</p>
 )}
 </div>
 ) : (
 <div className="mt-3 animate-pulse space-y-2">
 <div className="h-5 w-48 rounded" style={{ backgroundColor: 'var(--bg-secondary)' }} />
 <div className="h-5 w-64 rounded" style={{ backgroundColor: 'var(--bg-secondary)' }} />
 <div className="h-5 w-56 rounded" style={{ backgroundColor: 'var(--bg-secondary)' }} />
 </div>
 )}
 </details>

 {/* Credit Quality - F07 */}
 {selectedFund && (
 <details className="mt-4" onToggle={e => e.target.open && !creditQuality && fetchCreditQuality(selectedFund)}>
 <summary className="cursor-pointer font-semibold">🏦 Credit Quality (Debt Funds)</summary>
 {creditQuality?.is_debt ? (
 <div className="mt-2 grid grid-cols-2 md:grid-cols-4 gap-3">
 {Object.entries(creditQuality.credit_distribution || {}).map(([k, v]) => (
 <div key={k} className="p-3 rounded-lg text-center" style={{ backgroundColor: 'var(--page-bg)' }}>
 <div className="text-xs text-gray-400">{k}</div>
 <div className="text-lg font-bold">{v}%</div>
 </div>
 ))}
 <div className="p-3 rounded-lg text-center" style={{ backgroundColor: 'var(--page-bg)' }}>
 <div className="text-xs text-gray-400">Duration</div>
 <div className="text-lg font-bold">{creditQuality.estimated_duration_years}Y</div>
 </div>
 <div className="p-3 rounded-lg text-center" style={{ backgroundColor: 'var(--page-bg)' }}>
 <div className="text-xs text-gray-400">Rate Sensitivity</div>
 <div className="text-lg font-bold">{creditQuality.rate_sensitivity_1pct}%</div>
 </div>
 </div>
 ) : <p className="text-sm mt-2" style={{ color: 'var(--text-secondary)' }}>{creditQuality?.message || "Not a debt fund"}</p>}
 </details>
 )}

 {/* Style Drift - F18 */}
 {selectedFund && (
 <details className="mt-4" onToggle={e => e.target.open && !styleDrift && fetchStyleDrift(selectedFund)}>
 <summary className="cursor-pointer font-semibold">
 🎯 Style Drift {styleDrift?.drift_detected && <span className=" text-sm ml-2">⚠️ Drift Detected</span>}
 </summary>
 {styleDrift && !styleDrift.message ? (
 <div className="mt-2">
 <div className="grid grid-cols-3 gap-2 text-center text-sm">
 {["large_cap", "mid_cap", "small_cap"].map(k => (
 <div key={k} className="p-2 rounded" style={{ backgroundColor: 'var(--page-bg)' }}>
 <div className="text-xs text-gray-400">{k.replace("_"," ").replace(/\b\w/g, l=>l.toUpperCase())}</div>
 <div>Mandate: {styleDrift.mandate?.[k]}%</div>
 <div>Actual: {styleDrift.actual?.[k]}%</div>
 <div className={`font-bold ${Math.abs(styleDrift.drift?.[k]||0) > 10 ? '' : ''}`}>
 {styleDrift.drift?.[k] > 0 ? '+' : ''}{styleDrift.drift?.[k]}%
 </div>
 </div>
 ))}
 </div>
 {styleDrift.warning && <p className=" text-sm mt-2">⚠️ {styleDrift.warning}</p>}
 </div>
 ) : <p className="text-sm mt-2" style={{ color: 'var(--text-secondary)' }}>{styleDriftLoading ? 'Loading...' : (styleDrift?.message || 'Open to load style drift analysis')}</p>}
 </details>
 )}

 {/* Time Machine (i20) */}
 {selectedFund && (
 <details className="mt-4">
 <summary className="cursor-pointer font-semibold">⏰ Time Machine</summary>
 <div className="mt-2 p-3 border rounded-lg">
 <div className="flex gap-3 mb-3">
 <div><label className="text-xs text-gray-400">Monthly SIP (₹)</label>
 <input type="number" value={tmForm.monthly_sip} onChange={e => setTmForm({...tmForm, monthly_sip: +e.target.value})}
 className="w-full p-2 border rounded" /></div>
 <div><label className="text-xs text-gray-400">Years Ago</label>
 <input type="number" value={tmForm.years_ago} onChange={e => setTmForm({...tmForm, years_ago: +e.target.value})}
 className="w-full p-2 border rounded" /></div>
 <div className="flex items-end">
 <button onClick={() => runTimeMachine(selectedFund)}
 className="bg-purple-600 text-white px-4 py-2 rounded hover:bg-purple-700">Simulate</button>
 </div>
 </div>
 {timeMachine?.error && <p className="text-sm text-gray-400">{timeMachine.error}</p>}
 {timeMachine && !timeMachine.error && (
 <div className=" p-3 rounded-lg">
 <p className="font-semibold ">{timeMachine.insight}</p>
 <div className="grid grid-cols-3 gap-2 mt-2 text-center text-sm">
 <div><div className="text-xs text-gray-400">Invested</div><div className="font-bold">₹{timeMachine.total_invested?.toLocaleString()}</div></div>
 <div><div className="text-xs text-gray-400">Current Value</div><div className="font-bold ">₹{timeMachine.current_value?.toLocaleString()}</div></div>
 <div><div className="text-xs text-gray-400">Return</div><div className="font-bold">{timeMachine.total_return_pct}%</div></div>
 </div>
 </div>
 )}
 </div>
 </details>
 )}

 {/* Prediction Backtesting */}
 {selectedFund && (
 <details className="rounded-2xl border p-6 shadow-sm" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }} onToggle={e => { if (e.target.open && !backtestResult && !backtestLoading) runBacktest(selectedFund) }}>
 <summary className="cursor-pointer text-lg font-semibold" style={{ color: 'var(--text-secondary)' }}>🔬 Prediction Backtest</summary>
 {backtestLoading && <p className="text-sm mt-2" style={{ color: 'var(--text-secondary)' }}>Running walk-forward validation...</p>}
 {backtestResult?.error && <p className="text-sm mt-2" style={{ color: 'var(--text-secondary)' }}>{backtestResult.error}</p>}
 {backtestResult && !backtestResult.error && (
 <div className="mt-3 space-y-3">
 <p className="text-sm" style={{ color: 'var(--text-secondary)' }}>{backtestResult.insight}</p>
 <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
 <div className="p-3 rounded-lg text-center" style={{ backgroundColor: 'var(--page-bg)' }}>
 <div className="text-xs text-gray-400">Direction Accuracy</div>
 <div className={`text-lg font-bold ${(backtestResult.direction_accuracy_pct ?? 0) >= 60 ? '' : ''}`}>
 {backtestResult.direction_accuracy_pct ?? '—'}%
 </div>
 </div>
 <div className="p-3 rounded-lg text-center" style={{ backgroundColor: 'var(--page-bg)' }}>
 <div className="text-xs text-gray-400">Avg Error</div>
 <div className="text-lg font-bold">{backtestResult.mean_absolute_error_pct ?? '—'}%</div>
 </div>
 <div className="p-3 rounded-lg text-center" style={{ backgroundColor: 'var(--page-bg)' }}>
 <div className="text-xs text-gray-400">CI Coverage</div>
 <div className={`text-lg font-bold ${(backtestResult.ci_coverage_pct ?? 0) >= 80 ? '' : ''}`}>
 {backtestResult.ci_coverage_pct ?? '—'}%
 </div>
 </div>
 <div className="p-3 rounded-lg text-center" style={{ backgroundColor: 'var(--page-bg)' }}>
 <div className="text-xs text-gray-400">Prediction Bias</div>
 <div className={`text-lg font-bold ${Math.abs(backtestResult.bias_pct ?? 0) < 3 ? '' : ''}`}>
 {(backtestResult.bias_pct ?? 0) > 0 ? '+' : ''}{backtestResult.bias_pct ?? '—'}%
 </div>
 </div>
 </div>
 {backtestResult.horizons && (
 <div className="overflow-x-auto">
 <table className="w-full text-sm">
 <thead><tr style={{ backgroundColor: 'var(--page-bg)' }}>
 <th className="p-2 text-left">Horizon</th>
 <th className="p-2 text-center">Windows</th>
 <th className="p-2 text-center">Direction %</th>
 <th className="p-2 text-center">MAE %</th>
 <th className="p-2 text-center">CI Coverage %</th>
 </tr></thead>
 <tbody>
 {Object.entries(backtestResult.horizons).map(([h, s]) => (
 <tr key={h} className="border-t">
 <td className="p-2 font-medium">{h}</td>
 <td className="p-2 text-center">{s.count}</td>
 <td className={`p-2 text-center font-bold ${s.direction_accuracy_pct >= 60 ? '' : ''}`}>{s.direction_accuracy_pct}%</td>
 <td className="p-2 text-center">{s.mae_pct}%</td>
 <td className={`p-2 text-center ${s.ci_coverage_pct >= 80 ? '' : ''}`}>{s.ci_coverage_pct}%</td>
 </tr>
 ))}
 </tbody>
 </table>
 </div>
 )}
 </div>
 )}
 </details>
 )}

 {/* SIP vs Lumpsum Backtest */}
 {selectedFund && (
 <details className="rounded-2xl border p-6 shadow-sm" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }} onToggle={e => { if (e.target.open && !sipBacktest) runSipBacktest(selectedFund) }}>
 <summary className="cursor-pointer text-lg font-semibold" style={{ color: 'var(--text-secondary)' }}>📊 SIP vs Lumpsum Backtest</summary>
 {sipBacktest?.error && <p className="text-sm mt-2" style={{ color: 'var(--text-secondary)' }}>{sipBacktest.error}</p>}
 {sipBacktest && !sipBacktest.error && (
 <div className="mt-3 space-y-3">
 <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
 <div className="p-3 rounded-lg text-center" style={{ backgroundColor: 'var(--page-bg)' }}>
 <div className="text-xs text-gray-400">Total Invested</div>
 <div className="text-lg font-bold">₹{sipBacktest.total_invested?.toLocaleString('en-IN')}</div>
 </div>
 <div className="p-3 rounded-lg text-center" style={{ backgroundColor: 'var(--page-bg)' }}>
 <div className="text-xs text-gray-400">Current Value</div>
 <div className="text-lg font-bold ">₹{sipBacktest.current_value?.toLocaleString('en-IN')}</div>
 </div>
 <div className="p-3 rounded-lg text-center" style={{ backgroundColor: 'var(--page-bg)' }}>
 <div className="text-xs text-gray-400">XIRR</div>
 <div className="text-lg font-bold">{sipBacktest.xirr_pct != null ? Number(sipBacktest.xirr_pct).toFixed(2) : '—'}%</div>
 </div>
 <div className="p-3 rounded-lg text-center" style={{ backgroundColor: 'var(--page-bg)' }}>
 <div className="text-xs text-gray-400">Max Drawdown</div>
 <div className="text-lg font-bold ">{sipBacktest.max_drawdown_pct != null ? Number(sipBacktest.max_drawdown_pct).toFixed(2) : '—'}%</div>
 </div>
 </div>
 {sipBacktest.sip_vs_lumpsum && (
 <div className="p-3 rounded-lg">
 <p className="text-sm font-semibold ">
 {sipBacktest.sip_vs_lumpsum.better_strategy} wins by ₹{Math.abs(sipBacktest.sip_vs_lumpsum.sip_value - sipBacktest.sip_vs_lumpsum.lumpsum_value).toLocaleString('en-IN')}
 </p>
 <p className="text-xs text-blue-400 mt-1">SIP: {sipBacktest.sip_vs_lumpsum.sip_return_pct}% | Lumpsum: {sipBacktest.sip_vs_lumpsum.lumpsum_return_pct}%</p>
 </div>
 )}
 </div>
 )}
 </details>
 )}

 {/* NAV History Chart */}
 {fundDetail.historical_nav && fundDetail.historical_nav.length > 10 && (
 <section className="rounded-2xl border p-6 shadow-sm" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
 <h2 className="mb-4 text-lg font-semibold" style={{ color: 'var(--text-secondary)' }}>📈 NAV History</h2>
 <ResponsiveContainer width="100%" height={280}>
 <LineChart data={
 [...fundDetail.historical_nav].reverse().slice(-365).map(d => ({
 date: d.date,
 nav: Number(d.nav || d.value || 0),
 }))
 }>
 <defs>
 <linearGradient id="navGrad" x1="0" y1="0" x2="0" y2="1">
 <stop offset="0%" stopColor="#6366f1" stopOpacity={0.15} />
 <stop offset="100%" stopColor="#6366f1" stopOpacity={0} />
 </linearGradient>
 </defs>
 <CartesianGrid strokeDasharray="3 3" stroke="var(--border-primary)" />
 <XAxis dataKey="date" tick={{ fontSize: 10 }} interval="preserveStartEnd" />
 <YAxis domain={['auto', 'auto']} tick={{ fontSize: 11 }} tickFormatter={v => `₹${v}`} label={{ value: '₹ NAV', angle: -90, position: 'insideLeft', style: { fontSize: 11, fill: '#94a3b8' } }} />
 <RechartsTooltip formatter={v => [`₹${Number(v).toFixed(2)}`, 'NAV']} labelStyle={{ fontSize: 11 }} />
 <Line type="monotone" dataKey="nav" stroke="#6366f1" strokeWidth={2} dot={false} fill="url(#navGrad)" />
 </LineChart>
 </ResponsiveContainer>
 </section>
 )}

 {/* Returns Comparison Bar Chart */}
 {(fundDetail.return_1y != null || fundDetail.return_3y != null || fundDetail.return_5y != null) && (
 <section className="rounded-2xl border p-6 shadow-sm" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
 <h2 className="mb-4 text-lg font-semibold" style={{ color: 'var(--text-secondary)' }}>Returns Comparison</h2>
 <ResponsiveContainer width="100%" height={260}>
 <BarChart data={[
 { period: '1Y', return: fundDetail.return_1y ?? 0 },
 { period: '3Y', return: fundDetail.return_3y ?? 0 },
 { period: '5Y', return: fundDetail.return_5y ?? 0 },
 { period: '10Y', return: fundDetail.return_10y ?? 0 },
 ]}>
 <CartesianGrid strokeDasharray="3 3" stroke="#94a3b8" />
 <XAxis dataKey="period" />
 <YAxis tickFormatter={(v) => `${v}%`} />
 <RechartsTooltip formatter={(v) => [`${Number(v).toFixed(2)}%`, 'Return']} />
 <Bar dataKey="return" radius={[6, 6, 0, 0]}>
 {[fundDetail.return_1y, fundDetail.return_3y, fundDetail.return_5y, fundDetail.return_10y].map((val, i) => (
 <Cell key={i} fill={val != null && val >= 0 ? '#10b981' : '#ef4444'} />
 ))}
 </Bar>
 </BarChart>
 </ResponsiveContainer>
 </section>
 )}

 {/* ── ML Insights ────────────────────────────────────────── */}
 {(mlScore || mlRisk || mlForecast || mlAnomalies || loadingMl) && (
 <section className="space-y-5">
 <div className="flex items-center gap-2">
 <FiTrendingUp className="text-purple-600" size={20} />
 <h2 className="text-lg font-bold" style={{ color: 'var(--text-primary)' }}>Quantitative Insights</h2>
 <Tooltip text="Deterministic analysis computed from NAV history. Fund quality and risk are historical measurements; statistical projections are experimental and unvalidated." />
 </div>

 {loadingMl && (
 <div className="flex items-center gap-3 rounded-xl border-2 border-purple-200 px-5 py-4">
 <div className="h-5 w-5 animate-spin rounded-full border-[3px] border-purple-300 border-t-purple-600" />
 <p className="text-base font-bold text-purple-700">🧠 Computing quantitative analysis…</p>
 </div>
 )}

 {/* ML Score Breakdown */}
 {mlScore && (
 <div className="rounded-2xl border border-purple-200 p-6 shadow-sm" style={{ backgroundColor: 'var(--card-bg)' }}>
 <ScoringEngineNote className="mb-4" />
 {/* Beginner explainer */}
 <div className="mb-4 rounded-xl border border-purple-100 px-4 py-3">
 <p className="text-base font-bold mb-1">📖 How to read ML Scores</p>
 <p className="text-xs text-purple-700 leading-relaxed">
 The five factor scores are combined into the displayed verdict. Treat the result as
 historical evidence, not a buy/sell instruction; when NAV history is insufficient,
 the score is shown as unavailable rather than as zero.
 </p>
 </div>
 <div className="mb-4 flex items-center gap-3">
 <h3 className="font-semibold" style={{ color: 'var(--text-secondary)' }}>ML Fund Score</h3>
 <span className={`rounded-full px-3 py-1 text-sm font-bold ${
 mlScore.verdict === 'Excellent' ? ' ' :
 mlScore.verdict === 'Good' ? 'bg-emerald-100 text-emerald-700' :
 mlScore.verdict === 'Average' ? ' text-yellow-800' :
 mlScore.verdict === 'Below Average' ? 'bg-orange-100 text-orange-700' :
 ' '
 }`}>
 {mlScore.verdict === 'Insufficient Data'
 ? `— — ${mlScore.verdict}`
 : `${Number(mlScore.overall_score).toFixed(1)}/10 — ${mlScore.verdict}`}
 </span>
 </div>
 {mlScore.verdict !== 'Insufficient Data' && (
 <div className="grid gap-3 sm:grid-cols-5">
 {[
 { label: 'Returns', value: mlScore.returns_score, tip: 'Score based on CAGR, 1Y and 3Y returns' },
 { label: 'Risk', value: mlScore.risk_score, tip: 'Score based on volatility, Sharpe, Sortino, max drawdown, VaR' },
 { label: 'Consistency', value: mlScore.consistency_score, tip: 'Score based on return consistency and positive day ratio' },
 { label: 'Cost', value: mlScore.cost_score, tip: 'Score based on expense ratio' },
 { label: 'Quality', value: mlScore.quality_score, tip: 'Score based on AUM size and fund manager tenure' },
 ].map(({ label, value, tip }) => (
 <div key={label} className="text-center">
 <div className="flex items-center justify-center gap-1">
 <span className="text-xs" style={{ color: 'var(--text-secondary)' }}>{label}</span>
 <Tooltip text={tip} />
 </div>
 <div className="mt-1 mx-auto h-2 w-full max-w-[100px] rounded-full" style={{ backgroundColor: 'var(--bg-secondary)' }}>
 <div
 className={`h-2 rounded-full transition-all ${
 (value ?? 0) >= 7 ? 'bg-green-500' : (value ?? 0) >= 4 ? 'bg-yellow-500' : 'bg-red-500'
 }`}
 style={{ width: `${((value ?? 0) / 10) * 100}%` }}
 />
 </div>
 <span className="mt-0.5 text-sm font-bold" style={{ color: 'var(--text-secondary)' }}>{value?.toFixed(1) ?? '—'}</span>
 </div>
 ))}
 </div>
 )}
 {/* Key metric verdicts */}
 {mlScore?.metric_verdicts && typeof mlScore.metric_verdicts === 'object' && Object.keys(mlScore.metric_verdicts).some(metric => !metric.startsWith('_')) && (
 <div className="mt-4 flex flex-wrap gap-2">
 {Object.entries(mlScore.metric_verdicts).filter(([metric]) => !metric.startsWith('_')).map(([metric, mv]) => {
 const vText = (typeof mv === 'object' && mv) ? mv.verdict : mv
 return (
 <span key={metric} className="rounded-full px-2 py-0.5 text-xs font-semibold"
 style={VERDICT_STYLE_MAP[vText] && Object.keys(VERDICT_STYLE_MAP[vText]).length > 0 ? VERDICT_STYLE_MAP[vText] : { backgroundColor: 'var(--card-bg)', color: 'var(--text-secondary)' }}>
 {metric.replace(/_/g, ' ')}: {vText}
 </span>
 )
 })}
 </div>
 )}
 {mlScore?.metric_verdicts?._warning && (
 <div className="mt-4 rounded-xl border px-4 py-3 text-sm" style={{ borderColor: 'rgba(245,158,11,0.3)', backgroundColor: 'rgba(245,158,11,0.08)', color: '#92400e' }}>
 <strong>Data warning:</strong>{' '}
 {typeof mlScore.metric_verdicts._warning === 'object'
 ? mlScore.metric_verdicts._warning.value
 : mlScore.metric_verdicts._warning}
 </div>
 )}
 {mlScore?.cost_efficiency != null && mlScore.cost_efficiency !== 0 && (
 <div className="mt-3 flex items-center gap-2 rounded-lg px-3 py-2" style={{ backgroundColor: 'var(--page-bg)' }}>
 <span className="text-sm" style={{ color: 'var(--text-secondary)' }}>Cost Efficiency:</span>
 <span className={`text-sm font-bold ${mlScore.cost_efficiency >= 2 ? '' : mlScore.cost_efficiency >= 0 ? 'text-yellow-600' : ''}`}>
 {mlScore.cost_efficiency.toFixed(1)}x
 </span>
 <Tooltip text="Alpha generated per unit of expense ratio. >2x means the fund earns significantly more than it charges. Higher is better." />
 </div>
 )}
 </div>
 )}
 {mlRisk && (
 <div className="rounded-2xl border p-6 shadow-sm" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
 <div className="mb-4 flex items-center gap-3">
 <h3 className="font-semibold" style={{ color: 'var(--text-secondary)' }}>Risk Profile</h3>
 <Tooltip text="Multi-dimensional risk classification using volatility, tail risk, drawdown severity, recovery speed, and downside deviation." />
 </div>
 <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
 <div className="text-center">
 <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>Classification</p>
 <span className={`mt-1 inline-block rounded-full px-3 py-1 text-sm font-bold ${
 mlRisk.classification === 'Low' ? ' ' :
 mlRisk.classification === 'Medium' ? ' text-yellow-800' :
 mlRisk.classification === 'High' ? 'bg-orange-100 text-orange-700' :
 ' '
 }`}>
 {mlRisk.classification}
 </span>
 <p className="mt-1 text-lg font-bold" style={{ color: 'var(--text-secondary)' }}>{mlRisk.risk_score?.toFixed(0)}/100</p>
 </div>
 <div className="text-center">
 <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>Volatility Regime</p>
 <p className="mt-1 text-sm font-semibold" style={{ color: 'var(--text-primary)' }}>{mlRisk.volatility_regime}</p>
 </div>
 <div className="text-center">
 <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>Tail Risk</p>
 <p className="mt-1 text-sm font-semibold" style={{ color: 'var(--text-primary)' }}>{mlRisk.tail_risk}</p>
 </div>
 <div className="text-center">
 <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>Drawdown Risk</p>
 <p className="mt-1 text-sm font-semibold" style={{ color: 'var(--text-primary)' }}>{mlRisk.drawdown_risk}</p>
 </div>
 </div>
 <div className="mt-4 grid gap-3 sm:grid-cols-4 text-sm">
 {mlRisk.var_95 != null && (
 <div className="rounded-lg p-3 text-center" style={{ backgroundColor: 'var(--page-bg)' }}>
 <p className="text-xs" style={{ color: 'var(--text-secondary)' }}><JargonTip term="var">VaR</JargonTip> (95%)</p>
 <p className="font-bold" style={{ color: 'var(--text-primary)' }}>{(Number(mlRisk.var_95) || 0).toFixed(2)}%</p>
 <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>Max daily loss (95% confidence)</p>
 </div>
 )}
 {mlRisk.cvar_95 != null && (
 <div className="rounded-lg p-3 text-center" style={{ backgroundColor: 'var(--page-bg)' }}>
 <p className="text-xs" style={{ color: 'var(--text-secondary)' }}><JargonTip term="cvar">CVaR</JargonTip> (95%)</p>
 <p className="font-bold" style={{ color: 'var(--text-primary)' }}>{(Number(mlRisk.cvar_95) || 0).toFixed(2)}%</p>
 <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>Average loss beyond VaR</p>
 </div>
 )}
 {mlRisk.max_drawdown_pct != null && (
 <div className="rounded-lg p-3 text-center" style={{ backgroundColor: 'var(--page-bg)' }}>
 <p className="text-xs" style={{ color: 'var(--text-secondary)' }}><JargonTip term="max drawdown">Max Drawdown</JargonTip></p>
 <p className="font-bold ">{(Number(mlRisk.max_drawdown_pct) || 0).toFixed(2)}%</p>
 <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>Worst peak-to-trough decline</p>
 </div>
 )}
 {mlRisk.recovery_days_avg != null && (
 <div className="rounded-lg p-3 text-center" style={{ backgroundColor: 'var(--page-bg)' }}>
 <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>Avg Recovery</p>
 <p className="font-bold" style={{ color: 'var(--text-primary)' }}>{Math.round(mlRisk.recovery_days_avg)} days</p>
 <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>Days to recover from drawdowns</p>
 </div>
 )}
 </div>
 </div>
 )}

 {/* Experimental statistical projections */}
 {mlForecast?.forecasts?.length > 0 && (
 <div className="rounded-2xl border p-6 shadow-sm" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
 <div className="mb-4 flex items-center gap-3">
 <h3 className="font-semibold" style={{ color: 'var(--text-secondary)' }}>Experimental Statistical Projections</h3>
 <Tooltip text="Holt/EMA/SMA projections from historical NAV patterns. The displayed ranges are uncalibrated historical simulations, not 95% confidence guarantees." />
 </div>
 <div className="grid gap-4 sm:grid-cols-3">
 {mlForecast.forecasts.map((f) => {
 const trendColor = f.trend === 'Bullish' ? '' : f.trend === 'Bearish' ? '' : 'text-yellow-600'
 const trendIcon = f.trend === 'Bullish' ? '📈' : f.trend === 'Bearish' ? '📉' : '➡️'
 return (
 <div key={f.horizon} className="rounded-xl border p-4 text-center" style={{ borderColor: 'var(--border-primary)' }}>
 <p className="text-sm font-medium uppercase" style={{ color: 'var(--text-secondary)' }}>{f.horizon}</p>
 <p className={`mt-1 text-2xl font-bold ${f.predicted_return_pct >= 0 ? '' : ''}`}>
 {(f.predicted_return_pct ?? 0) >= 0 ? '+' : ''}{(Number(f.predicted_return_pct) || 0).toFixed(2)}%
 </p>
 <p className="mt-1 text-xs" style={{ color: 'var(--text-secondary)' }}>
 Simulation range: {(Number(f.confidence_low_pct) || 0).toFixed(1)}% to {(Number(f.confidence_high_pct) || 0).toFixed(1)}%
 </p>
 <div className="mt-1 mx-auto w-full max-w-[120px]">
 <div className="relative h-2 rounded-full" style={{ backgroundColor: 'var(--bg-secondary)' }}>
 {(() => {
 const lo = f.confidence_low_pct, hi = f.confidence_high_pct
 const range = hi - lo || 1
 const mid = ((f.predicted_return_pct - lo) / range) * 100
 return (
 <>
 <div className="absolute h-2 rounded-full bg-indigo-200" style={{ left: '0%', width: '100%' }} />
 <div className="absolute h-2 w-2 rounded-full bg-indigo-600" style={{ left: `${Math.max(0, Math.min(100, mid))}%`, transform: 'translateX(-50%)' }} />
 </>
 )
 })()}
 </div>
 </div>
 <p className={`mt-2 text-sm font-semibold ${trendColor}`}>{trendIcon} {f.trend}</p>
 </div>
 )
 })}
 </div>
 <p className="mt-3 text-xs text-center" style={{ color: 'var(--text-secondary)' }}>
 ⚠️ Experimental and not validated for future-return accuracy. Macro events are not included; past patterns may not persist.
 </p>
 </div>
 )}

 {/* ML Anomalies */}
 {mlAnomalies?.anomalies?.length > 0 && (
 <div className="rounded-2xl border border-amber-200 bg-amber-50 p-6 shadow-sm">
 <div className="mb-2 flex items-center gap-3">
 <h3 className="font-semibold" style={{ color: 'var(--text-secondary)' }}>⚡ Anomaly Alerts</h3>
 <Tooltip text="Unusual patterns detected in the fund's NAV behavior using Z-score analysis. These may indicate market events, style drift, or data issues." />
 <span className="rounded-full bg-amber-200 px-2.5 py-1 text-xs font-bold text-amber-800">
 {mlAnomalies.anomalies.length} detected
 </span>
 </div>
 {/* Beginner-friendly explainer */}
 <div className="mb-4 rounded-lg border border-amber-100 px-4 py-3" style={{ backgroundColor: 'var(--card-bg)' }}>
 <p className="text-sm leading-relaxed" style={{ color: 'var(--text-secondary)' }}>
 <span className="font-bold">📖 What are anomalies?</span> These are days when the fund's price moved <em>unusually</em> compared to its normal behavior — like a sudden spike or drop. Think of it like your heart rate monitor beeping when something unexpected happens.
 </p>
 <div className="mt-2 grid grid-cols-1 sm:grid-cols-2 gap-2 text-xs" style={{ color: 'var(--text-secondary)' }}>
 <div className="flex items-start gap-1.5">
 <span className="mt-0.5">📊</span>
 <div><span className="font-bold" style={{ color: 'var(--text-secondary)' }}>Abnormal Return</span> — The fund gained or lost much more than usual in a single day</div>
 </div>
 <div className="flex items-start gap-1.5">
 <span className="mt-0.5">📈</span>
 <div><span className="font-bold" style={{ color: 'var(--text-secondary)' }}>Volatility Spike</span> — The fund became much more unpredictable than its normal pattern</div>
 </div>
 <div className="flex items-start gap-1.5">
 <span className="mt-0.5">⏸️</span>
 <div><span className="font-bold" style={{ color: 'var(--text-secondary)' }}>NAV Gap</span> — A large price jump after a period of no trading data</div>
 </div>
 <div className="flex items-start gap-1.5">
 <span className="mt-0.5">🔄</span>
 <div><span className="font-bold" style={{ color: 'var(--text-secondary)' }}>Regime Change</span> — The fund's risk behavior shifted significantly</div>
 </div>
 </div>
 <p className="mt-2 text-xs" style={{ color: 'var(--text-secondary)' }}>
 <span className="font-semibold">Z-score</span> measures how unusual the move was. Higher = more unusual. Below ±2.5 is normal; above ±3 is noteworthy; above ±4 is rare.
 </p>
 </div>
 {/* Severity legend */}
 <div className="flex items-center gap-3 mb-3">
 <span className="text-xs font-medium" style={{ color: 'var(--text-secondary)' }}>Severity:</span>
 <span className="inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-bold ">🔴 Critical</span>
 <span className="inline-flex items-center gap-1 rounded-full bg-orange-100 px-2 py-0.5 text-xs font-bold ">🟠 High</span>
 <span className="inline-flex items-center gap-1 rounded-full bg-amber-100 px-2 py-0.5 text-xs font-bold ">🟡 Medium</span>
 <span className="inline-flex items-center gap-1 rounded-full bg-yellow-50 border border-yellow-200 px-2 py-0.5 text-xs font-bold text-yellow-700">⚪ Low</span>
 </div>
 {/* Anomaly list */}
 <div className="space-y-2.5">
 {mlAnomalies.anomalies.slice(0, 20).map((a, i) => {
 const sevColor = a.severity === 'critical' || a.severity === 'Critical' ? 'border-red-300 bg-red-50/80' :
 a.severity === 'high' || a.severity === 'High' ? 'border-orange-300 bg-orange-50/80' :
 a.severity === 'medium' || a.severity === 'Medium' ? 'border-amber-200' :
 'border-yellow-200'
 const sevBadge = a.severity === 'critical' || a.severity === 'Critical' ? ' ' :
 a.severity === 'high' || a.severity === 'High' ? 'bg-orange-100 ' :
 a.severity === 'medium' || a.severity === 'Medium' ? 'bg-amber-100 ' :
 'bg-yellow-50 text-yellow-700 border border-yellow-200'
 const typeInfo = a.type === 'abnormal_return'
 ? { icon: '📊', label: 'Abnormal Return', hint: 'Unusual daily price move' }
 : a.type === 'volatility_spike'
 ? { icon: '📈', label: 'Volatility Spike', hint: 'Sharp increase in price swings' }
 : a.type === 'nav_gap'
 ? { icon: '⏸️', label: 'NAV Gap', hint: 'Price jump after data pause' }
 : a.type === 'regime_change'
 ? { icon: '🔄', label: 'Regime Change', hint: 'Behavioral shift detected' }
 : { icon: '⚠️', label: a.type?.replace(/_/g, ' ') || 'Unknown', hint: '' }
 const zAbs = a.z_score != null ? Math.abs(a.z_score) : null
 const zColor = zAbs >= 4 ? ' font-extrabold' : zAbs >= 3 ? ' font-bold' : 'font-semibold'
 return (
 <div key={i} className={`rounded-xl border p-4 transition-colors hover:shadow-sm ${sevColor}`}>
 <div className="flex items-center justify-between mb-2">
 <div className="flex items-center gap-2">
 <span className="text-lg">{typeInfo.icon}</span>
 <div>
 <span className="text-sm font-bold" style={{ color: 'var(--text-primary)' }}>{typeInfo.label}</span>
 {typeInfo.hint && <span className="text-xs ml-1.5" style={{ color: 'var(--text-secondary)' }}>— {typeInfo.hint}</span>}
 </div>
 </div>
 <div className="flex items-center gap-2">
 <span className={`rounded-full px-2.5 py-0.5 text-xs font-bold uppercase ${sevBadge}`}>{a.severity}</span>
 {a.date && (
 <span className="rounded px-2 py-0.5 text-xs font-medium" style={{ backgroundColor: 'var(--card-bg)', color: 'var(--text-secondary)' }}>📅 {a.date}</span>
 )}
 </div>
 </div>
 <p className="text-sm leading-relaxed" style={{ color: 'var(--text-secondary)' }}>{a.description}</p>
 {zAbs != null && (
 <div className="mt-2 flex items-center gap-2">
 <span className="text-xs" style={{ color: 'var(--text-secondary)' }}>Z-score:</span>
 <span className={`text-sm font-mono ${zColor}`} style={zAbs < 3 ? { color: 'var(--text-secondary)' } : undefined}>{(Number(a.z_score) || 0).toFixed(2)}</span>
 <span className="text-xs" style={{ color: 'var(--text-secondary)' }}>
 ({zAbs >= 4 ? '🔴 Very rare event' : zAbs >= 3 ? '🟠 Significant deviation' : '🟡 Mild deviation'})
 </span>
 </div>
 )}
 </div>
 )
 })}
 </div>
 {mlAnomalies.anomalies.length > 20 && (
 <p className="mt-3 text-xs text-center" style={{ color: 'var(--text-secondary)' }}>
 Showing 20 of {mlAnomalies.anomalies.length} anomalies. Most recent events are shown first.
 </p>
 )}
 </div>
 )}
 </section>
 )}

 {/* Top Holdings */}
 {fundDetail.top_holdings && fundDetail.top_holdings.length > 0 && (
 <section className="rounded-2xl border p-6 shadow-sm" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
 <div className="mb-4 flex items-center gap-2">
 <h2 className="text-lg font-semibold" style={{ color: 'var(--text-primary)' }}>Top Holdings</h2>
 <Tooltip text="These are the largest individual stocks or bonds in the fund's portfolio. Higher concentration in a single holding means more risk tied to that company." />
 </div>
 <div className="overflow-x-auto">
 <table className="w-full text-left text-sm">
 <thead className="border-b text-sm font-semibold uppercase tracking-wide" style={{ borderColor: 'var(--border-primary)', backgroundColor: 'var(--page-bg)', color: 'var(--text-secondary)' }}>
 <tr>
 <th className="px-4 py-3">#</th>
 <th className="px-4 py-3">Holding Name</th>
 <th className="px-4 py-3 text-right">Allocation (%)</th>
 </tr>
 </thead>
 <tbody className="divide-y" style={{ borderColor: 'var(--border-primary)' }}>
 {fundDetail.top_holdings.map((h, i) => (
 <tr key={i}>
 <td className="px-4 py-3" style={{ color: 'var(--text-secondary)' }}>{i + 1}</td>
 <td className="px-4 py-3 font-medium" style={{ color: 'var(--text-primary)' }}>{h.name}</td>
 <td className="px-4 py-3 text-right" style={{ color: 'var(--text-secondary)' }}>{h.percentage != null ? `${h.percentage.toFixed(2)}%` : '—'}</td>
 </tr>
 ))}
 </tbody>
 </table>
 </div>
 </section>
 )}

 {/* Sector Allocation Pie Chart */}
 {fundDetail.sector_allocation && fundDetail.sector_allocation.length > 0 && (
 <section className="rounded-2xl border p-6 shadow-sm" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
 <div className="mb-4 flex items-center gap-2">
 <h2 className="text-lg font-semibold" style={{ color: 'var(--text-primary)' }}>Sector Allocation</h2>
 <Tooltip text="Shows how the fund's investments are spread across different industry sectors. Good diversification across sectors reduces risk." />
 </div>
 <ResponsiveContainer width="100%" height={320}>
 <PieChart>
 <Pie
 data={fundDetail.sector_allocation.map((s) => ({ name: s.sector, value: s.percentage }))}
 dataKey="value"
 nameKey="name"
 cx="50%"
 cy="50%"
 outerRadius={110}
 label={({ name, percent }) => `${name && name.length > 18 ? name.slice(0, 18) + '…' : name} (${(percent * 100).toFixed(1)}%)`}
 >
 {fundDetail.sector_allocation.map((_, i) => (
 <Cell key={i} fill={PIE_COLORS[i % PIE_COLORS.length]} />
 ))}
 </Pie>
 <RechartsTooltip formatter={(v) => `${Number(v).toFixed(2)}%`} />
 <Legend />
 </PieChart>
 </ResponsiveContainer>
 </section>
 )}

 {/* Market Cap Allocation Bar Chart */}
 {fundDetail.market_cap_allocation && (
 <section className="rounded-2xl border p-6 shadow-sm" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
 <div className="mb-4 flex items-center gap-2">
 <h2 className="text-lg font-semibold" style={{ color: 'var(--text-primary)' }}>Market Cap Allocation</h2>
 <Tooltip text="Shows distribution across Large Cap (stable, big companies), Mid Cap (growing medium companies), and Small Cap (high-risk, high-reward smaller companies)." />
 </div>
 <ResponsiveContainer width="100%" height={260}>
 <BarChart data={[
 { cap: 'Large Cap', pct: fundDetail.market_cap_allocation.large_cap ?? 0 },
 { cap: 'Mid Cap', pct: fundDetail.market_cap_allocation.mid_cap ?? 0 },
 { cap: 'Small Cap', pct: fundDetail.market_cap_allocation.small_cap ?? 0 },
 ]}>
 <CartesianGrid strokeDasharray="3 3" stroke="#94a3b8" />
 <XAxis dataKey="cap" />
 <YAxis tickFormatter={(v) => `${v}%`} />
 <RechartsTooltip formatter={(v) => [`${Number(v).toFixed(2)}%`, 'Allocation']} />
 <Bar dataKey="pct" radius={[6, 6, 0, 0]}>
 <Cell fill="#6366f1" />
 <Cell fill="#f59e0b" />
 <Cell fill="#10b981" />
 </Bar>
 </BarChart>
 </ResponsiveContainer>
 </section>
 )}
 </>
 )}

 {/* Add to Portfolio Modal */}
 {showAddForm && <AddHoldingModal form={holdingForm} setForm={setHoldingForm} submitting={submittingHolding} onSubmit={submitHolding} onClose={() => setShowAddForm(false)} />}
 </div>
 )
 }

 // ────── Explorer List View ──────
 return (
 <div className="mx-auto max-w-6xl space-y-6">
 <SEO path="/explorer" />
 {toast && <Toast message={toast.message} type={toast.type} onClose={() => setToast(null)} />}

 {/* Page header */}
 <div className="rounded-2xl px-6 py-5 shadow-lg relative overflow-hidden" style={{ background: 'linear-gradient(135deg, #0891b2 0%, #2563eb 50%, #4f46e5 100%)' }}>
 <div className="absolute inset-0 opacity-10">
 <div className="absolute -top-8 -right-8 w-36 h-36 rounded-full bg-white/20" />
 </div>
 <div className="relative">
 <h1 className="text-3xl font-extrabold text-white tracking-tight">🔍 Find &amp; Compare Funds</h1>
 <p className="mt-1 text-white/80 text-sm font-medium">Search, explore, and compare mutual funds across categories.</p>
 </div>
 </div>

 <FundToolTabs />

 <MarketDisclaimer compact />

 {/* Search bar */}
 <div className="relative" ref={dropdownRef}>
 <div className="flex items-center gap-2">
 <div className="relative flex-1">
 <FiSearch className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2" style={{ color: 'var(--text-secondary)' }} size={18} />
 <input
 type="text"
 placeholder="Search by fund name or AMC…"
 aria-label="Search mutual funds by name or AMC"
 value={query}
 onChange={(e) => handleSearchChange(e.target.value)}
 onKeyDown={(e) => e.key === 'Enter' && applySearch()}
 onFocus={() => { if (dropdownItems.length > 0) setShowDropdown(true) }}
 className="w-full rounded-xl border border-gray-300 py-3 pl-10 pr-4 text-sm shadow-sm focus:border-indigo-400 focus:ring-2 focus:ring-indigo-200 focus:outline-none"
 style={{ backgroundColor: 'var(--card-bg)', color: 'var(--text-primary)' }}
 />
 </div>
 <button
 type="button"
 onClick={applySearch}
 aria-label="Search funds"
 className="cursor-pointer rounded-xl bg-indigo-600 px-5 py-3 text-sm font-medium text-white shadow hover:bg-indigo-700"
 >
 Search
 </button>
 </div>
 {!query.trim() && (
 <p className="mt-1.5 text-xs" style={{ color: 'var(--text-secondary)' }}>💡 Try searching for 'SBI', 'HDFC', 'Nifty 50', or 'ELSS' to get started</p>
 )}

 {/* Dropdown */}
 {showDropdown && (
 <div className="absolute z-30 mt-1 max-h-80 w-full overflow-y-auto rounded-xl border shadow-lg" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
 {searching ? (
 <p className="px-4 py-3 text-sm" style={{ color: 'var(--text-secondary)' }}>Searching…</p>
 ) : dropdownItems.length === 0 ? (
 <p className="px-4 py-3 text-sm" style={{ color: 'var(--text-secondary)' }}>No results found</p>
 ) : (
 dropdownItems.map((f) => (
 <button
 key={f.scheme_code}
 type="button"
 onClick={() => selectFund(f)}
 className="flex w-full cursor-pointer items-center justify-between px-4 py-3 text-left text-sm hover:bg-indigo-50"
 >
 <div className="min-w-0 flex-1">
 <p className="font-medium break-words" style={{ color: 'var(--text-primary)' }}>{f.scheme_name}</p>
 <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>
 {f.amc ?? ''}{f.category ? ` • ${f.category}` : ''}{f.scheme_code ? ` • ${f.scheme_code}` : ''}
 </p>
 </div>
 {f.source === 'live' && (
 <span className="rounded-full bg-amber-100 px-2 py-0.5 text-xs font-semibold ">Live</span>
 )}
 </button>
 ))
 )}
 </div>
 )}
 </div>

 {/* Category chips */}
 {categories.length > 0 && (
 <div className="flex flex-nowrap overflow-x-auto md:flex-wrap gap-2 pb-2 md:pb-0 scrollbar-thin">
 <button
 type="button"
 aria-label="Filter by All categories"
 onClick={() => setActiveCategory(null)}
 className={`cursor-pointer rounded-full px-3.5 py-1.5 text-xs font-semibold transition-colors ${
 activeCategory === null ? 'bg-indigo-600 text-white' : ''
 }`}
 style={activeCategory !== null ? { backgroundColor: 'var(--page-bg)', color: 'var(--text-secondary)' } : {}}
 >
 All
 </button>
 {categories.map((cat) => (
 <button
 key={cat}
 type="button"
 aria-label={`Filter by ${cat}`}
 onClick={() => setActiveCategory(activeCategory === cat ? null : cat)}
 className={`cursor-pointer rounded-full px-3.5 py-1.5 text-xs font-semibold transition-colors ${
 activeCategory === cat ? 'bg-indigo-600 text-white' : ''
 }`}
 style={activeCategory !== cat ? { backgroundColor: 'var(--page-bg)', color: 'var(--text-secondary)' } : {}}
 >
 {cat}
 </button>
 ))}
 </div>
 )}

 {/* Fund Cards grid */}
 {!query.trim() && displayedFunds.length > 0 && (
 <div className="flex items-start gap-3 rounded-xl border px-4 py-3" style={{ borderColor: 'var(--border-primary)', backgroundColor: 'var(--page-bg)' }}>
 <span className="mt-0.5 text-lg">💡</span>
 <div className="text-sm">
 <p className="font-semibold" style={{ color: 'var(--text-primary)' }}>Showing {displayedFunds.length} cached fund{displayedFunds.length !== 1 ? 's' : ''} from your portfolio &amp; previous searches</p>
 <p className="mt-0.5" style={{ color: 'var(--text-secondary)' }}>Search by name or AMC above to explore 3,700+ Indian mutual funds. Results are cached for faster access next time.</p>
 </div>
 </div>
 )}
 {displayedFunds.length === 0 ? (
 <div className="rounded-2xl border py-10 text-center shadow-sm" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
 <p className="text-4xl">🔍</p>
 <p className="mt-3 text-lg font-semibold" style={{ color: 'var(--text-primary)' }}>
 {query.trim() ? 'No funds match your search' : 'Explore 3,700+ mutual funds'}
 </p>
 <p className="mt-1 text-sm" style={{ color: 'var(--text-secondary)' }}>
 {query.trim() ? 'Try a different keyword or clear filters.' : 'Search by fund name, AMC, or category above.'}
 </p>
 {!query.trim() && (
 <div className="mt-4 flex flex-wrap justify-center gap-2 px-4">
 {['HDFC Mid Cap', 'Parag Parikh Flexi', 'Bandhan Small Cap', 'SBI Contra', 'Nifty 50 Index'].map(term => (
 <button key={term} onClick={() => handleSearchChange(term)}
 className="rounded-full px-3 py-1.5 text-xs font-medium border transition-colors"
 style={{ borderColor: 'var(--border-primary)', color: 'var(--text-secondary)', backgroundColor: 'var(--bg-secondary)' }}>
 {term}
 </button>
 ))}
 </div>
 )}
 </div>
 ) : (
 <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
 {displayedFunds.map((fund) => (
 <div
 key={fund.scheme_code}
 className="flex flex-col justify-between rounded-2xl border p-5 shadow-sm transition-shadow hover:shadow-md"
 style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}
 >
 <div>
 <h3 className="font-semibold leading-snug" style={{ color: 'var(--text-primary)' }}>{fund.scheme_name}</h3>
 <div className="mt-2 flex flex-wrap items-center gap-2 text-xs" style={{ color: 'var(--text-secondary)' }}>
 {fund.amc && <span>{fund.amc}</span>}
 {fund.category && (
 <span className="rounded-full px-2 py-0.5 font-semibold ">
 {fund.category}
 </span>
 )}
 </div>
 <div className="mt-2">
 <Stars count={fund.rating_value_research} />
 </div>

 {/* NAV & Expense */}
 <div className="mt-3 flex items-end justify-between">
 <div>
 <span className="text-xs" style={{ color: 'var(--text-secondary)' }}>Latest NAV</span>
 <p className="text-lg font-bold ">{formatINR(fund.latest_nav)}</p>
 </div>
 {fund.expense_ratio != null && (
 <div className="text-right">
 <span className="text-xs" style={{ color: 'var(--text-secondary)' }}>Expense Ratio</span>
 <p className={`text-sm font-semibold ${fund.expense_ratio <= 1 ? '' : fund.expense_ratio <= 1.5 ? 'text-yellow-600' : ''}`}>
 {(Number(fund.expense_ratio) || 0).toFixed(2)}%
 </p>
 </div>
 )}
 </div>

 {/* Returns row */}
 <div className="mt-3 flex gap-2">
 {[
 { label: '1Y', val: fund.return_1y },
 { label: '3Y', val: fund.return_3y },
 { label: '5Y', val: fund.return_5y },
 ].map(({ label, val }) => (
 <span key={label} className="rounded-md px-2 py-1 text-xs font-semibold" style={returnBgStyle(val)}>
 {label}: {val != null ? `${val >= 0 ? '+' : ''}${val.toFixed(1)}%` : '—'}
 </span>
 ))}
 </div>

 {/* NAV Sparkline */}
 {fund.historical_nav && fund.historical_nav.length > 5 && (
 <div className="mt-2 h-10">
 <ResponsiveContainer width="100%" height={40}>
 <LineChart data={[...fund.historical_nav].reverse().slice(-90).map(d => ({ nav: Number(d.nav || d.value || 0) }))}>
 <Line type="monotone" dataKey="nav" stroke="#6366f1" strokeWidth={1.5} dot={false} />
 </LineChart>
 </ResponsiveContainer>
 </div>
 )}
 </div>

 {/* Card actions */}
 <div className="mt-4 flex gap-2">
 <button
 type="button"
 onClick={() => selectFund(fund)}
 aria-label={`View details for ${fund.scheme_name}`}
 className="flex-1 cursor-pointer rounded-lg bg-indigo-600 py-2 text-center text-sm font-medium text-white hover:bg-indigo-700"
 >
 <FiTrendingUp className="mr-1 inline" size={13} /> View Details
 </button>
 <button
 type="button"
 onClick={() => toggleWatchlist(fund)}
 aria-label={watchlistCodes.has(fund.scheme_code) ? `Remove ${fund.scheme_name} from watchlist` : `Add ${fund.scheme_name} to watchlist`}
 className={`cursor-pointer rounded-lg border px-3 py-2 text-sm font-medium transition-colors ${
 watchlistCodes.has(fund.scheme_code)
 ? 'border-amber-400 bg-amber-50 '
 : 'border-gray-300 text-gray-400 hover:border-amber-300 hover:text-amber-500'
 }`}
 style={watchlistCodes.has(fund.scheme_code) ? {} : { borderColor: 'var(--border-primary)' }}
 >
 {watchlistCodes.has(fund.scheme_code) ? '★' : '☆'}
 </button>
 <button
 type="button"
 onClick={() => openAddHolding(fund)}
 aria-label={`Add ${fund.scheme_name} to portfolio`}
 className="cursor-pointer rounded-lg border px-3 py-2 text-sm font-medium"
 style={{ borderColor: 'var(--border-primary)', backgroundColor: 'var(--card-bg)', color: 'var(--text-primary)' }}
 >
 <FiPlus className="inline" size={13} />
 </button>
 </div>
 </div>
 ))}
 </div>
 )}

 {/* Add to Portfolio Modal */}
 {showAddForm && <AddHoldingModal form={holdingForm} setForm={setHoldingForm} submitting={submittingHolding} onSubmit={submitHolding} onClose={() => setShowAddForm(false)} />}

 {/* Watchlist Alert Modal */}
 {alertModal && (
 <div className="fixed inset-0 z-40 flex items-center justify-center bg-black/40" onClick={() => setAlertModal(null)}>
 <div className="relative mx-4 w-full max-w-sm rounded-2xl border p-6 shadow-xl" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }} onClick={e => e.stopPropagation()}>
 <button type="button" onClick={() => setAlertModal(null)} className="absolute right-4 top-4 cursor-pointer hover:text-red-500" style={{ color: 'var(--text-secondary)' }}>✕</button>
 <h3 className="text-lg font-bold mb-1" style={{ color: 'var(--text-primary)' }}>⭐ Add to Watchlist</h3>
 <p className="text-sm mb-4 truncate" style={{ color: 'var(--text-secondary)' }}>{alertModal.fund.scheme_name}</p>

 {alertModal.nav && (
 <p className="text-xs mb-3 px-3 py-2 rounded-lg" style={{ backgroundColor: 'var(--page-bg)', color: 'var(--text-secondary)' }}>
 Current NAV: <b style={{ color: 'var(--text-primary)' }}>₹{Number(alertModal.nav).toFixed(2)}</b>
 </p>
 )}

 <div className="space-y-3 mb-4">
 <label className="text-sm font-medium" style={{ color: 'var(--text-primary)' }}>Set Price Alert (optional)</label>
 <div className="flex gap-2">
 <select id="alert-dir" defaultValue="below" className="rounded-lg border px-3 py-2 text-sm" style={{ borderColor: 'var(--border-primary)', backgroundColor: 'var(--page-bg)', color: 'var(--text-primary)' }}>
 <option value="below">NAV drops below</option>
 <option value="above">NAV rises above</option>
 </select>
 <input id="alert-nav" type="number" step="0.01" placeholder="₹ target" className="flex-1 rounded-lg border px-3 py-2 text-sm" style={{ borderColor: 'var(--border-primary)', backgroundColor: 'var(--page-bg)', color: 'var(--text-primary)' }} />
 </div>
 <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>We'll notify you when the NAV hits your target.</p>
 </div>

 <div className="flex gap-2">
 <button onClick={() => {
 const nav = document.getElementById('alert-nav')?.value;
 const dir = document.getElementById('alert-dir')?.value;
 addToWatchlistWithAlert(nav ? parseFloat(nav) : null, dir)
 }} className="flex-1 rounded-lg bg-indigo-600 py-2.5 text-sm font-semibold text-white hover:bg-indigo-700">
 {document.getElementById('alert-nav')?.value ? '🔔 Watch + Alert' : '⭐ Watch Only'}
 </button>
 <button onClick={() => { addToWatchlistWithAlert(null) }} className="rounded-lg border px-4 py-2.5 text-sm font-medium" style={{ borderColor: 'var(--border-primary)', color: 'var(--text-secondary)' }}>
 Skip Alert
 </button>
 </div>
 </div>
 </div>
 )}
 </div>
 )
}

/* ── Reusable Add Holding Modal ── */
function AddHoldingModal({ form, setForm, submitting, onSubmit, onClose }) {
 return (
 <div className="fixed inset-0 z-40 flex items-center justify-center bg-black/40" onClick={onClose}>
 <div
 className="relative mx-4 max-h-[90vh] w-full max-w-lg overflow-y-auto rounded-2xl border p-6 shadow-xl"
 style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}
 onClick={(e) => e.stopPropagation()}
 >
 <button type="button" onClick={onClose} className="absolute right-4 top-4 cursor-pointer hover:text-red-500" style={{ color: 'var(--text-secondary)' }}>✕</button>
 <h2 className="mb-4 text-lg font-semibold" style={{ color: 'var(--text-secondary)' }}>Add to Portfolio</h2>
 <form onSubmit={onSubmit} className="space-y-4">
 <div>
 <label className="mb-1 flex items-center gap-2 text-sm font-medium" style={{ color: 'var(--text-secondary)' }}>
 Scheme Code
 <Tooltip text="The AMFI scheme code uniquely identifies this mutual fund." />
 </label>
 <input type="text" required value={form.scheme_code} readOnly className="w-full rounded-lg border border-gray-300 px-4 py-2.5 shadow-sm" style={{ backgroundColor: 'var(--page-bg)', color: 'var(--text-secondary)' }} />
 </div>
 <div>
 <label className="mb-1 text-sm font-medium" style={{ color: 'var(--text-secondary)' }}>Scheme Name</label>
 <input type="text" required value={form.scheme_name} readOnly className="w-full rounded-lg border border-gray-300 px-4 py-2.5 shadow-sm" style={{ backgroundColor: 'var(--page-bg)', color: 'var(--text-secondary)' }} />
 </div>
 <div>
 <label className="mb-1 flex items-center gap-2 text-sm font-medium" style={{ color: 'var(--text-secondary)' }}>
 Units Purchased
 <Tooltip text="Number of mutual fund units you hold. Check your fund statement for the exact number." />
 </label>
 <input type="number" step="0.001" min="0.001" required placeholder="e.g., 125.432" value={form.units} onChange={(e) => setForm((f) => ({ ...f, units: e.target.value }))} className="w-full rounded-lg border border-gray-300 px-4 py-2.5 shadow-sm focus:border-indigo-400 focus:ring-2 focus:ring-indigo-200 focus:outline-none" style={{ color: 'var(--text-primary)' }} />
 </div>
 <div>
 <label className="mb-1 flex items-center gap-2 text-sm font-medium" style={{ color: 'var(--text-secondary)' }}>
 Purchase Date
 <Tooltip text="Date when you purchased or started the SIP. Used for return calculations." />
 </label>
 <input type="date" required value={form.purchase_date} onChange={(e) => setForm((f) => ({ ...f, purchase_date: e.target.value }))} className="w-full rounded-lg border border-gray-300 px-4 py-2.5 shadow-sm focus:border-indigo-400 focus:ring-2 focus:ring-indigo-200 focus:outline-none" style={{ color: 'var(--text-primary)' }} />
 </div>
 <div>
 <label className="mb-1 flex items-center gap-2 text-sm font-medium" style={{ color: 'var(--text-secondary)' }}>
 Purchase NAV (optional)
 <Tooltip text="NAV at which you bought. Leave blank if unknown." />
 </label>
 <input type="number" step="0.0001" min="0" placeholder="e.g., 45.67" value={form.purchase_nav} onChange={(e) => setForm((f) => ({ ...f, purchase_nav: e.target.value }))} className="w-full rounded-lg border border-gray-300 px-4 py-2.5 shadow-sm focus:border-indigo-400 focus:ring-2 focus:ring-indigo-200 focus:outline-none" style={{ color: 'var(--text-primary)' }} />
 </div>
 <div>
 <label className="mb-1 flex items-center gap-2 text-sm font-medium" style={{ color: 'var(--text-secondary)' }}>
 Invested Amount (₹)
 <Tooltip text="Total money you invested in this fund." />
 </label>
 <input type="number" min="1" required placeholder="e.g., 50000" value={form.invested_amount} onChange={(e) => setForm((f) => ({ ...f, invested_amount: e.target.value }))} className="w-full rounded-lg border border-gray-300 px-4 py-2.5 shadow-sm focus:border-indigo-400 focus:ring-2 focus:ring-indigo-200 focus:outline-none" style={{ color: 'var(--text-primary)' }} />
 </div>
 <div className="flex items-center gap-3">
 <label className="flex items-center gap-2 text-sm font-medium" style={{ color: 'var(--text-secondary)' }}>
 Is SIP?
 <Tooltip text="Toggle ON if this is a Systematic Investment Plan (monthly auto-investment)." />
 </label>
 <button type="button" onClick={() => setForm((f) => ({ ...f, is_sip: !f.is_sip, sip_amount: f.is_sip ? '' : f.sip_amount }))} className={`relative inline-flex h-6 w-11 shrink-0 cursor-pointer rounded-full border-2 border-transparent transition-colors ${form.is_sip ? 'bg-indigo-600' : 'bg-gray-300'}`}>
 <span className={`pointer-events-none inline-block h-5 w-5 rounded-full bg-white shadow transition-transform ${form.is_sip ? 'translate-x-5' : 'translate-x-0'}`} />
 </button>
 </div>
 {form.is_sip && (
 <div>
 <label className="mb-1 flex items-center gap-2 text-sm font-medium" style={{ color: 'var(--text-secondary)' }}>
 SIP Amount (₹/month)
 <Tooltip text="Monthly SIP instalment amount." />
 </label>
 <input type="number" min="100" placeholder="e.g., 5000" value={form.sip_amount} onChange={(e) => setForm((f) => ({ ...f, sip_amount: e.target.value }))} className="w-full rounded-lg border border-gray-300 px-4 py-2.5 shadow-sm focus:border-indigo-400 focus:ring-2 focus:ring-indigo-200 focus:outline-none" style={{ color: 'var(--text-primary)' }} />
 </div>
 )}
 <button type="submit" disabled={submitting} className="w-full cursor-pointer rounded-lg bg-indigo-600 px-6 py-2.5 text-sm font-semibold text-white shadow hover:bg-indigo-700 disabled:opacity-50">
 {submitting ? 'Adding…' : 'Add to Portfolio'}
 </button>
 </form>
 </div>
 </div>
 )
}
