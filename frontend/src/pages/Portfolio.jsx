import { useState, useEffect, useCallback, useRef, useContext } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { PieChart, Pie, Cell, Tooltip as RechartsTooltip, ResponsiveContainer, AreaChart, Area, XAxis, YAxis, CartesianGrid, Legend } from 'recharts'
import api from '../lib/api'
import SEO from '../components/SEO'
import { trackPortfolioAction, trackFunnelStep, bumpSessionEngagement } from '../lib/analytics'
import Tooltip from '../components/Tooltip'
import JargonTip from '../components/JargonTip'
import { useToast } from '../lib/ToastContext'
import { formatINR, formatINRFull } from '../lib/format'
import SaveDataBanner from '../components/SaveDataBanner'
import SignInToSaveModal from '../components/SignInToSaveModal'
import { AuthContext } from '../lib/AuthContext'
import { exportHoldingsCSV, exportPortfolioPDF, exportSummaryPNG } from '../lib/exporters'

const PIE_COLORS = ['#6366f1', '#f59e0b', '#10b981', '#ef4444', '#3b82f6', '#8b5cf6', '#ec4899', '#14b8a6']
const VERIFIED_IMPORT_MATCH_TYPES = new Set(['exact', 'exact_amfi', 'exact_isin', 'normalized'])

function Toast({ message, type, onClose }) {
 useEffect(() => {
 const timer = setTimeout(onClose, 3000)
 return () => clearTimeout(timer)
 }, [onClose])

 const bg = type === 'success' ? 'bg-green-600' : 'bg-red-600'
 return (
 <div className={`fixed right-6 top-6 z-50 rounded-lg ${bg} px-5 py-3 text-sm text-white shadow-lg`}>
 {message}
 </div>
 )
}

/* ── Fund Search Autocomplete ── */
function FundSearch({ onSelect, initialCode, initialName }) {
 const [query, setQuery] = useState(initialName || initialCode || '')
 const [results, setResults] = useState([])
 const [searching, setSearching] = useState(false)
 const [showDropdown, setShowDropdown] = useState(false)
 const [selected, setSelected] = useState(!!(initialCode && initialName))
 const debounceRef = useRef(null)
 const containerRef = useRef(null)

 // Clean up debounce on unmount
 useEffect(() => {
 return () => { if (debounceRef.current) clearTimeout(debounceRef.current) }
 }, [])

 // Close dropdown on outside click
 useEffect(() => {
 function handleClick(e) {
 if (containerRef.current && !containerRef.current.contains(e.target)) {
 setShowDropdown(false)
 }
 }
 document.addEventListener('mousedown', handleClick)
 return () => document.removeEventListener('mousedown', handleClick)
 }, [])

 function handleChange(e) {
 const val = e.target.value
 setQuery(val)
 setSelected(false)
 onSelect('', '')

 if (debounceRef.current) clearTimeout(debounceRef.current)
 if (val.length < 2) {
 setResults([])
 setShowDropdown(false)
 return
 }
 debounceRef.current = setTimeout(async () => {
 setSearching(true)
 try {
 const res = await api.get('/funds/search-live', { params: { q: val } })
 setResults(res.data ?? [])
 setShowDropdown(true)
 } catch {
 setResults([])
 } finally {
 setSearching(false)
 }
 }, 350)
 }

 function handleSelect(fund) {
 setQuery(fund.scheme_name)
 setSelected(true)
 setShowDropdown(false)
 setResults([])
 onSelect(String(fund.scheme_code), fund.scheme_name)
 }

 return (
 <div ref={containerRef} className="relative">
 <label className="mb-1 flex items-center gap-2 text-sm font-medium" style={{ color: 'var(--text-secondary)' }}>
 Search Fund
 <Tooltip position="bottom" text="Type at least 2 characters to search by fund name, AMC, or scheme code. Select a fund from the results to auto-fill all details." />
 </label>
 <div className="relative">
 <input
 type="text"
 placeholder="e.g., Axis Bluechip, HDFC Mid-Cap, 119551…"
 value={query}
 onChange={handleChange}
 onFocus={() => results.length > 0 && !selected && setShowDropdown(true)}
 className="w-full rounded-lg border px-4 py-2.5 pr-10 shadow-sm focus:border-indigo-400 focus:ring-2 focus:ring-indigo-200 focus:outline-none"
 style={{
 color: 'var(--text-primary)',
 ...(selected
 ? { borderColor: 'rgba(22,163,74,0.5)', backgroundColor: 'rgba(22,163,74,0.1)' }
 : { borderColor: 'var(--border-primary)' })
 }}
 />
 {searching && (
 <span className="absolute right-3 top-1/2 -translate-y-1/2 text-xs animate-pulse" style={{ color: 'var(--text-secondary)' }}>
 Searching…
 </span>
 )}
 {selected && (
 <span className="absolute right-3 top-1/2 -translate-y-1/2 text-green-500">✓</span>
 )}
 </div>

 {showDropdown && results.length > 0 && (
 <ul className="absolute z-50 mt-1 max-h-60 w-full overflow-y-auto rounded-lg border border-gray-200 shadow-xl" style={{ backgroundColor: 'var(--card-bg)' }}>
 {results.map((fund) => (
 <li
 key={fund.scheme_code}
 onClick={() => handleSelect(fund)}
 className="flex cursor-pointer items-start gap-3 border-b px-4 py-3 last:border-b-0 transition-colors"
 style={{ borderColor: 'var(--border-primary)' }}
 onMouseEnter={e => e.currentTarget.style.backgroundColor = 'rgba(99,102,241,0.06)'}
 onMouseLeave={e => e.currentTarget.style.backgroundColor = 'transparent'}
 >
 <div className="min-w-0 flex-1">
 <p className="text-sm font-medium break-words" style={{ color: 'var(--text-primary)' }} title={fund.scheme_name}>{fund.scheme_name}</p>
 <p className="mt-0.5 text-xs" style={{ color: 'var(--text-secondary)' }}>
 Code: {fund.scheme_code}
 {fund.category && <span className="ml-2">• {fund.category}</span>}
 {fund.latest_nav != null && <span className="ml-2">• NAV: ₹{fund.latest_nav}</span>}
 </p>
 </div>
 <span className="mt-0.5 shrink-0 rounded-full px-2 py-0.5 text-xs font-semibold"
 style={fund.source === 'cache'
 ? { backgroundColor: 'rgba(22,163,74,0.1)', color: '#15803d' }
 : { backgroundColor: 'rgba(59,130,246,0.1)', color: '#1d4ed8' }
 }>
 {fund.source === 'cache' ? 'Cached' : 'Live'}
 </span>
 </li>
 ))}
 </ul>
 )}

 {showDropdown && results.length === 0 && !searching && query.length >= 2 && (
 <div className="absolute z-50 mt-1 w-full rounded-lg border border-gray-200 px-4 py-3 text-sm shadow-lg" style={{ backgroundColor: 'var(--card-bg)', color: 'var(--text-secondary)' }}>
 No funds found. You can enter details manually below.
 </div>
 )}

 <p className="mt-1 text-xs" style={{ color: 'var(--text-secondary)' }}>
 {selected ? '✅ Fund selected — scheme code & name auto-filled' : 'Search by fund name, AMC, or enter scheme code manually below'}
 </p>
 </div>
 )
}

const emptyForm = {
 scheme_code: '',
 scheme_name: '',
 units: '',
 purchase_date: '',
 purchase_nav: '',
 invested_amount: '',
 current_value: '',
 is_sip: false,
 sip_amount: '',
 sip_day: '',
 sip_start_date: '',
}

function formatHoldingDate(value) {
 if (!value) return '—'
 const datePart = typeof value === 'string' ? value.slice(0, 10) : value
 const date = typeof datePart === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(datePart)
  ? new Date(`${datePart}T00:00:00`)
  : new Date(datePart)
 return Number.isNaN(date.getTime())
  ? '—'
  : date.toLocaleDateString('en-IN', { day: '2-digit', month: 'short', year: 'numeric' })
}

export default function Portfolio() {
 const navigate = useNavigate()
 const _auth = useContext(AuthContext)
 const isGuest = _auth?.isGuest
 const [holdings, setHoldings] = useState([])
 const [loading, setLoading] = useState(true)
 const { success: toastSuccess, error: toastError } = useToast()
 const [showForm, setShowForm] = useState(false)
 const [form, setForm] = useState({ ...emptyForm })
 const [editingId, setEditingId] = useState(null)
 const [submitting, setSubmitting] = useState(false)
 const [showSignInPrompt, setShowSignInPrompt] = useState(false)
 const [showExportMenu, setShowExportMenu] = useState(false)

 // Import modal state
 const [showImport, setShowImport] = useState(false)
 const [importTab, setImportTab] = useState('csv')
 const [importLoading, setImportLoading] = useState(false)
 const [importStatus, setImportStatus] = useState(null)
 const [importResults, setImportResults] = useState(null)
 const [importSelected, setImportSelected] = useState(new Set())

 // Deep-link / hand-off: open the import modal when arriving with ?import=1
 // (used by the onboarding wizard and as a shareable link). We open whenever the
 // param is present — and clear it only when the modal is closed — so it's
 // robust to the Layout's AnimatePresence remount (a one-shot flag would be
 // consumed by the transient instance and lost).
 const [searchParams, setSearchParams] = useSearchParams()
 const clearImportParam = useCallback(() => {
   if (searchParams.get('import')) {
     const next = new URLSearchParams(searchParams)
     next.delete('import')
     setSearchParams(next, { replace: true })
   }
 }, [searchParams, setSearchParams])
 const closeImport = useCallback(() => {
   setShowImport(false)
   setCasPassword('')
   setImportStatus(null)
   clearImportParam()
 }, [clearImportParam])
 useEffect(() => {
   if (searchParams.get('import') === '1') {
     setShowImport(true)
     setImportResults(null)
     setImportTab('csv')
   }
 }, [searchParams])
 const [casPassword, setCasPassword] = useState('')
 const [confirmLoading, setConfirmLoading] = useState(false)
 const [holdingsPage, setHoldingsPage] = useState(0)
 const [emergencyDismissed, setEmergencyDismissed] = useState(() => localStorage.getItem('dismiss_emergency_alert') === '1')
 const HOLDINGS_PER_PAGE = 50

 const showToast = useCallback((message, type = 'success') => {
 if (type === 'error') toastError(message)
 else toastSuccess(message)
 }, [toastSuccess, toastError])

 // Performance snapshots
 const [snapshots, setSnapshots] = useState([])
 const [snapshotsLoading, setSnapshotsLoading] = useState(false)
 const [xirr, setXirr] = useState(null)

 // Load holdings
 useEffect(() => {
 async function load() {
 try {
 const res = await api.get('/portfolio/holdings')
 setHoldings(res.data ?? [])
 } catch (err) {
 if (err.response?.status !== 404) {
 showToast('Failed to load holdings', 'error')
 }
 } finally {
 setLoading(false)
 }
 }
 load()
 }, [showToast])

 // Load snapshots + XIRR
 useEffect(() => {
 if (holdings.length === 0) return
 async function loadPerformance() {
 setSnapshotsLoading(true)
 try {
 // Trigger snapshot + backfill, then fetch
 await api.post('/portfolio/snapshots/take').catch(() => {})
 const [snapRes, xirrRes] = await Promise.all([
 api.get('/portfolio/snapshots', { params: { days: 90 } }),
 api.get('/portfolio/xirr'),
 ])
 setSnapshots(snapRes.data ?? [])
 setXirr(xirrRes.data)
 } catch { /* ignore */ } finally {
 setSnapshotsLoading(false)
 }
 }
 loadPerformance()
 }, [holdings.length])

 // Computed summary
 const totalInvested = holdings.reduce((s, h) => s + Number(h.invested_amount || 0), 0)
 const valueOf = (h) => h.current_value != null ? h.current_value : (h.current_nav != null && h.units ? h.current_nav * h.units : null)
 const valuedHoldings = holdings.filter((h) => valueOf(h) != null)
 const unvaluedCount = holdings.length - valuedHoldings.length
 const hasNav = valuedHoldings.length > 0
 const totalCurrentValue = holdings.reduce((s, h) => {
 const v = valueOf(h)
 return s + (v != null ? v : Number(h.invested_amount || 0))
 }, 0)
 const valuedInvested = valuedHoldings.reduce((s, h) => s + Number(h.invested_amount || 0), 0)
 const valuedCurrent = valuedHoldings.reduce((s, h) => s + valueOf(h), 0)
 const totalGain = hasNav ? valuedCurrent - valuedInvested : null
 const totalGainPct = (totalGain != null && valuedInvested > 0) ? (totalGain / valuedInvested) * 100 : null

 // Pie chart data — shorten names for display
 const pieData = holdings.map((h) => {
 const full = h.scheme_name || `Scheme ${h.scheme_code}`
 // Shorten: strip AMC prefix before " - ", remove "Fund", "Growth", "Plan", "Direct", "Regular"
 let short = full.replace(/^.*?\s-\s/, '').replace(/\s*(Fund|Growth|Plan|Option|Direct|Regular)\s*/gi, ' ').trim()
 if (short.length > 28) short = short.slice(0, 26) + '…'
 return { name: short, fullName: full, code: h.scheme_code, value: Number(h.invested_amount || 0) }
 })

 function openAddForm() {
 setForm({ ...emptyForm })
 setEditingId(null)
 setShowForm(true)
 }

 function openEditForm(h) {
 setForm({
 scheme_code: h.scheme_code ?? '',
 scheme_name: h.scheme_name ?? '',
 units: h.units ?? '',
 purchase_date: h.purchase_date?.split('T')[0] ?? '',
 purchase_nav: h.purchase_nav ?? '',
 invested_amount: h.invested_amount ?? '',
 current_value: h.current_value ?? '',
 is_sip: h.is_sip ?? false,
 sip_amount: h.sip_amount ?? '',
 sip_day: h.sip_day ?? '',
 sip_start_date: h.sip_start_date?.split('T')[0] ?? '',
 })
 setEditingId(h.id)
 setShowForm(true)
 }

 async function handleSubmit(e) {
 e.preventDefault()
 if (!form.scheme_code || !form.scheme_name) {
 showToast('Please search and select a fund, or enter scheme code & name manually', 'error')
 return
 }
 const parsedUnits = Number(form.units)
 const parsedInvested = Number(form.invested_amount)
 if (!parsedUnits || !parsedInvested || isNaN(parsedUnits) || isNaN(parsedInvested) || parsedUnits <= 0 || parsedInvested <= 0) {
 showToast('Units and invested amount must be valid numbers greater than 0', 'error')
 return
 }
 // Duplicate fund detection
 if (!editingId && holdings.some(h => h.scheme_code === form.scheme_code)) {
 showToast(`You already hold ${form.scheme_name}. Edit the existing holding instead.`, 'error')
 return
 }
 setSubmitting(true)
 try {
 const payload = {
 scheme_code: form.scheme_code,
 scheme_name: form.scheme_name,
 units: Number(form.units),
 purchase_date: form.purchase_date || undefined,
 purchase_nav: form.purchase_nav ? Number(form.purchase_nav) : undefined,
 invested_amount: Number(form.invested_amount),
 current_value: form.current_value ? Number(form.current_value) : undefined,
 is_sip: form.is_sip,
 sip_amount: form.is_sip && form.sip_amount ? Number(form.sip_amount) : undefined,
 sip_day: form.is_sip && form.sip_day ? Number(form.sip_day) : undefined,
 sip_start_date: form.is_sip && form.sip_start_date ? form.sip_start_date : undefined,
 }
 if (editingId) {
 const res = await api.put(`/portfolio/holdings/${editingId}`, payload)
 setHoldings((prev) => prev.map((h) => (h.id === editingId ? res.data : h)))
 showToast('Holding updated!')
 trackPortfolioAction('edit', payload.scheme_name)
 } else {
 const res = await api.post('/portfolio/holdings', payload)
 setHoldings((prev) => [...prev, res.data])
 showToast('Holding added!')
 trackPortfolioAction('add', payload.scheme_name)
 trackFunnelStep('first_holding_added', { fund: payload.scheme_name })
 bumpSessionEngagement()
 // Data-loss protection: prompt anonymous users to sign in at the moment
 // they first have something to lose. Shown once (then the passive banner
 // remains). See SignInToSaveModal.
 if (isGuest && !localStorage.getItem('signin_prompt_shown')) {
 localStorage.setItem('signin_prompt_shown', '1')
 setShowSignInPrompt(true)
 }
 }
 setForm({ ...emptyForm })
 setEditingId(null)
 setShowForm(false)
 } catch {
 showToast(editingId ? 'Failed to update holding' : 'Failed to add holding', 'error')
 } finally {
 setSubmitting(false)
 }
 }

 async function handleDelete(id) {
 const holding = holdings.find((h) => h.id === id)
 try {
 await api.delete(`/portfolio/holdings/${id}`)
 setHoldings((prev) => prev.filter((h) => h.id !== id))
 showToast('Holding removed')
 trackPortfolioAction('delete', holding?.scheme_name)
 } catch {
 showToast('Failed to delete holding', 'error')
 }
 }

 // ── Import handlers ──
 async function handleImportFile(e) {
 const input = e.currentTarget
 const file = e.target.files?.[0]
 if (!file) return
 setImportLoading(true)
 setImportStatus({ fileName: file.name, phase: 'uploading', progress: 0 })
 setImportResults(null)

 const formData = new FormData()
 formData.append('file', file)
 formData.append(
   'import_type',
   importTab === 'cas' ? 'cas_pdf' : importTab === 'screenshot' ? 'screenshot' : 'auto',
 )
 if (importTab === 'cas' && casPassword) {
  formData.append('password', casPassword)
 }

 try {
 const res = await api.post('/portfolio/import', formData, {
 headers: { 'Content-Type': 'multipart/form-data' },
 timeout: 120000,
 onUploadProgress: (event) => {
  const progress = event.total
   ? Math.min(100, Math.round((event.loaded / event.total) * 100))
   : null
  setImportStatus((current) => current ? {
   ...current,
   phase: progress === 100 ? 'processing' : 'uploading',
   progress,
  } : current)
 },
 })
 setImportResults(res.data)
 // Reconstructed ledger rows require an explicit selection after review.
 const matched = new Set()
 res.data.holdings?.forEach((h, i) => {
  if (
   h.scheme_code
   && VERIFIED_IMPORT_MATCH_TYPES.has(h.match_type)
   && !h.match_conflict
   && !h.cost_basis_unavailable
   && !h.cost_basis_method
  ) matched.add(i)
 })
 setImportSelected(matched)
 } catch (err) {
 showToast(err.response?.data?.detail || 'Import failed — check file format', 'error')
 } finally {
 setImportLoading(false)
 setImportStatus(null)
 input.value = ''
 }
 }

 function toggleImportSelect(idx) {
 setImportSelected(prev => {
 const next = new Set(prev)
 next.has(idx) ? next.delete(idx) : next.add(idx)
 return next
 })
 }

 async function confirmImport() {
 if (!importResults?.holdings) return
 setConfirmLoading(true)
 const selected = importResults.holdings.filter(
  (holding, i) => (
   importSelected.has(i)
   && holding.scheme_code
   && !holding.match_conflict
   && !holding.cost_basis_unavailable
  ),
 )

 try {
 const res = await api.post('/portfolio/import/confirm', selected)
 showToast(`Imported ${res.data.saved} funds!${res.data.skipped ? ` (${res.data.skipped} skipped)` : ''}${res.data.transactions_saved ? ` · ${res.data.transactions_saved} transactions` : ''}`)
 setShowImport(false)
 setImportResults(null)
 setCasPassword('')
 // Refresh holdings
 const holdingsRes = await api.get('/portfolio/holdings')
 setHoldings(holdingsRes.data)
 if (isGuest && !localStorage.getItem('signin_prompt_shown')) {
 localStorage.setItem('signin_prompt_shown', '1')
 setShowSignInPrompt(true)
 }
 } catch {
 showToast('Failed to save imported holdings', 'error')
 } finally {
 setConfirmLoading(false)
 }
 }

 if (loading) {
 return (
 <div className="mx-auto max-w-5xl space-y-6 animate-pulse">
 <SEO path="/portfolio" />
 <span className="sr-only">Loading portfolio…</span>
 {/* Skeleton gradient header */}
 <div className="rounded-2xl px-6 py-5 shadow-lg" style={{ background: 'linear-gradient(135deg, rgba(79,70,229,0.15) 0%, rgba(124,58,237,0.1) 50%, rgba(168,85,247,0.08) 100%)' }}>
 <div className="skeleton h-7 w-36 mb-2" />
 <div className="skeleton h-3 w-56" />
 </div>
 {/* Skeleton holding cards */}
 <div className="space-y-4">
 {[...Array(3)].map((_, i) => (
 <div key={i} className="rounded-xl border p-5" style={{ borderColor: 'var(--border-primary)', backgroundColor: 'var(--card-bg)' }}>
 <div className="flex items-center justify-between mb-3">
 <div>
 <div className="skeleton h-5 w-56 mb-2" />
 <div className="skeleton h-3 w-32" />
 </div>
 <div className="text-right">
 <div className="skeleton h-6 w-24 mb-1" />
 <div className="skeleton h-3 w-16" />
 </div>
 </div>
 <div className="flex gap-4 mt-3">
 <div className="skeleton h-3 w-20" />
 <div className="skeleton h-3 w-20" />
 <div className="skeleton h-3 w-20" />
 </div>
 </div>
 ))}
 </div>
 </div>
 )
 }

 return (
 <div className="mx-auto max-w-5xl space-y-8">
 <SEO path="/portfolio" />
 {/* Toast notifications now handled by global ToastContext */}

 <SaveDataBanner show={holdings.length > 0} />
 <SignInToSaveModal open={showSignInPrompt} onClose={() => setShowSignInPrompt(false)} />

 {/* Page Header */}
 <div className="rounded-2xl px-6 py-5 shadow-lg relative" style={{ background: 'linear-gradient(135deg, #4f46e5 0%, #7c3aed 50%, #a855f7 100%)' }}>
 <div className="absolute inset-0 opacity-10 overflow-hidden rounded-2xl">
 <div className="absolute -top-8 -right-8 w-36 h-36 rounded-full bg-white/20" />
 <div className="absolute -bottom-4 -left-4 w-24 h-24 rounded-full bg-white/15" />
 </div>
 <div className="relative flex flex-wrap items-center justify-between gap-2">
 <div>
 <h1 className="text-2xl sm:text-3xl font-extrabold text-white tracking-tight">💼 Portfolio</h1>
 <p className="mt-0.5 text-sm text-white/80 font-medium">View and manage your mutual fund portfolio.</p>
 </div>
 <div className="flex gap-2">
 <div className="relative">
 <button
 type="button"
 onClick={() => setShowExportMenu((v) => !v)}
 disabled={holdings.length === 0}
 aria-haspopup="menu"
 aria-expanded={showExportMenu}
 className="cursor-pointer rounded-lg px-3 py-2 text-xs sm:text-sm font-bold text-white shadow-sm transition-all disabled:opacity-40"
 style={{ backgroundColor: 'rgba(0,0,0,0.25)', backdropFilter: 'blur(4px)' }}
 >
 📤 Export ▾
 </button>
 {showExportMenu && holdings.length > 0 && (
 <div role="menu" className="absolute right-0 z-20 mt-1 w-44 overflow-hidden rounded-lg border shadow-xl"
 style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
 <button role="menuitem" type="button"
 onClick={() => { try { exportHoldingsCSV(holdings); showToast('CSV downloaded ✓') } catch { showToast('CSV export failed', 'error') } setShowExportMenu(false) }}
 className="block w-full px-4 py-2.5 text-left text-sm cursor-pointer hover:bg-black/5" style={{ color: 'var(--text-primary)' }}>
 📄 Download CSV
 </button>
 <button role="menuitem" type="button"
 onClick={() => { try { exportPortfolioPDF(holdings); showToast('Opening PDF…') } catch { showToast('PDF export failed', 'error') } setShowExportMenu(false) }}
 className="block w-full px-4 py-2.5 text-left text-sm cursor-pointer hover:bg-black/5" style={{ color: 'var(--text-primary)' }}>
 🧾 Export PDF
 </button>
 <button role="menuitem" type="button"
 onClick={async () => { try { await exportSummaryPNG(holdings); showToast('Image downloaded ✓') } catch { showToast('Image export failed', 'error') } setShowExportMenu(false) }}
 className="block w-full px-4 py-2.5 text-left text-sm cursor-pointer hover:bg-black/5" style={{ color: 'var(--text-primary)' }}>
 🖼️ Save as Image
 </button>
 </div>
 )}
 </div>
 <button
 type="button"
 onClick={() => { setShowImport(true); setImportResults(null); setImportStatus(null); setImportTab('csv') }}
 className="cursor-pointer rounded-lg px-3 py-2 text-xs sm:text-sm font-bold text-white shadow-sm transition-all"
 style={{ backgroundColor: 'rgba(0,0,0,0.25)', backdropFilter: 'blur(4px)' }}
 >
 📥 Import
 </button>
 <button
 type="button"
 onClick={openAddForm}
 className="cursor-pointer rounded-lg px-3 py-2 text-xs sm:text-sm font-bold text-white shadow-lg transition-all"
 style={{ backgroundColor: 'rgba(0,0,0,0.3)', backdropFilter: 'blur(4px)' }}
 >
 + Add Fund
 </button>
 </div>
 </div>
 </div>

 {/* ── Portfolio Summary ── */}
 <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
 <div className="rounded-xl p-3 sm:p-5 border min-w-0" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
 <span className="text-sm font-medium" style={{ color: 'var(--text-secondary)' }}>Total Invested</span>
 <p className="mt-2 text-lg sm:text-2xl font-bold text-indigo-400 truncate">{formatINR(totalInvested)}</p>
 </div>
 <div className="rounded-xl p-3 sm:p-5 border min-w-0" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
 <div className="flex items-center gap-2">
 <span className="text-sm font-medium" style={{ color: 'var(--text-secondary)' }}>Current Value</span>
 {unvaluedCount > 0 && <Tooltip text={`${unvaluedCount} of ${holdings.length} funds have no live NAV; those are shown at invested cost.`} />}
 </div>
 <p className="mt-2 text-lg sm:text-2xl font-bold text-blue-400 truncate">{formatINR(totalCurrentValue)}</p>
 </div>
 <div className="rounded-xl p-3 sm:p-5 border min-w-0" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
 <span className="text-sm font-medium" style={{ color: 'var(--text-secondary)' }}>Total Gain/Loss</span>
 {totalGain == null ? (
 <p className="mt-2 text-lg sm:text-2xl font-bold truncate" style={{ color: 'var(--text-secondary)' }}>—</p>
 ) : (
 <>
 <p className={`mt-2 text-lg sm:text-2xl font-bold truncate ${totalGain >= 0 ? 'text-green-400' : 'text-red-400'}`}>
 {totalGain >= 0 ? '+' : ''}{formatINR(totalGain)}
 </p>
 <p className={`mt-1 text-sm font-semibold ${totalGain >= 0 ? 'text-green-400' : 'text-red-400'}`}>
 {(totalGainPct ?? 0) >= 0 ? '+' : ''}{(totalGainPct ?? 0).toFixed(2)}%
 </p>
 </>
 )}
 {unvaluedCount > 0 && (
 <p className="mt-1 text-xs" style={{ color: 'var(--text-secondary)' }}>
 {totalGain == null ? 'Live NAV not available yet' : `Across ${valuedHoldings.length} of ${holdings.length} funds with live NAV`}
 </p>
 )}
 </div>
 <div className="rounded-xl p-3 sm:p-5 border min-w-0" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
 <span className="text-sm font-medium" style={{ color: 'var(--text-secondary)' }}>Number of Funds</span>
 <p className="mt-2 text-lg sm:text-2xl font-bold text-yellow-400">{holdings.length}</p>
 </div>
 </div>

 {/* ── Add / Edit Fund Modal ── */}
 {showForm && (
 <div className="fixed inset-0 z-40 flex items-center justify-center bg-black/40" onClick={() => setShowForm(false)}>
 <div
 className="relative mx-4 max-h-[90vh] w-full max-w-lg overflow-visible rounded-2xl border border-gray-200 shadow-xl" style={{ backgroundColor: 'var(--card-bg)' }}
 onClick={(e) => e.stopPropagation()}
 >
 <div className="max-h-[90vh] overflow-y-auto p-6">
 <button
 type="button"
 onClick={() => setShowForm(false)}
 className="absolute right-4 top-4 z-10 cursor-pointer hover:text-red-500" style={{ color: 'var(--text-secondary)' }}
 >
 ✕
 </button>
 <h2 className="mb-4 text-lg font-semibold" style={{ color: 'var(--text-secondary)' }}>
 {editingId ? 'Edit Holding' : 'Add New Fund'}
 </h2>
 <form onSubmit={handleSubmit} className="space-y-4">
 {/* Fund Search — replaces manual scheme code + name entry */}
 <FundSearch
 key={editingId ?? 'new'}
 initialCode={form.scheme_code}
 initialName={form.scheme_name}
 onSelect={(code, name) => setForm((f) => ({ ...f, scheme_code: code, scheme_name: name }))}
 />

 {/* Manual scheme code fallback (collapsed by default) */}
 <details className="rounded-lg border border-gray-200 px-4 py-2" style={{ backgroundColor: 'var(--page-bg)' }}>
 <summary className="cursor-pointer text-sm font-medium select-none" style={{ color: 'var(--text-secondary)' }}>
 Or enter scheme code manually
 </summary>
 <div className="mt-3 space-y-3">
 <div>
 <label className="mb-1 flex items-center gap-2 text-sm font-medium" style={{ color: 'var(--text-secondary)' }}>
 Scheme Code
 <Tooltip position="bottom" text="Enter the AMFI scheme code (e.g., 119551). You can find this on the AMFI website or your fund statement." />
 </label>
 <input
 type="text"
 placeholder="e.g., 119551"
 value={form.scheme_code}
 onChange={(e) => setForm((f) => ({ ...f, scheme_code: e.target.value }))}
 className="w-full rounded-lg border border-gray-300 px-4 py-2.5 shadow-sm focus:border-indigo-400 focus:ring-2 focus:ring-indigo-200 focus:outline-none" style={{ color: 'var(--text-primary)' }}
 />
 </div>
 <div>
 <label className="mb-1 flex items-center gap-2 text-sm font-medium" style={{ color: 'var(--text-secondary)' }}>
 Scheme Name
 <Tooltip position="bottom" text="Name of the mutual fund scheme." />
 </label>
 <input
 type="text"
 placeholder="e.g., Axis Bluechip Fund - Growth"
 value={form.scheme_name}
 onChange={(e) => setForm((f) => ({ ...f, scheme_name: e.target.value }))}
 className="w-full rounded-lg border border-gray-300 px-4 py-2.5 shadow-sm focus:border-indigo-400 focus:ring-2 focus:ring-indigo-200 focus:outline-none" style={{ color: 'var(--text-primary)' }}
 />
 </div>
 </div>
 </details>

 {/* Units */}
 <div>
 <label className="mb-1 flex items-center gap-2 text-sm font-medium" style={{ color: 'var(--text-secondary)' }}>
 Units Purchased
 <Tooltip text="Number of mutual fund units you hold. Check your fund statement or account for the exact number." />
 </label>
 <input
 type="text"
 inputMode="decimal"
 pattern="[0-9]*\.?[0-9]*"
 required
 placeholder="e.g., 125.432"
 value={form.units}
 onChange={(e) => { const v = e.target.value; if (v === '' || /^\d*\.?\d*$/.test(v)) setForm((f) => ({ ...f, units: v })); }}
 className="w-full rounded-lg border border-gray-300 px-4 py-2.5 shadow-sm focus:border-indigo-400 focus:ring-2 focus:ring-indigo-200 focus:outline-none" style={{ color: 'var(--text-primary)' }}
 />
 </div>

 {/* Purchase Date */}
 <div>
 <label className="mb-1 flex items-center gap-2 text-sm font-medium" style={{ color: 'var(--text-secondary)' }}>
 Purchase Date (optional)
 <Tooltip text="Date when you purchased or started the SIP. Used for return calculations (XIRR/CAGR). Leave blank if unknown — basic tracking still works." />
 </label>
 <input
 type="date"
 value={form.purchase_date}
 onChange={(e) => setForm((f) => ({ ...f, purchase_date: e.target.value }))}
 className="w-full rounded-lg border border-gray-300 px-4 py-2.5 shadow-sm focus:border-indigo-400 focus:ring-2 focus:ring-indigo-200 focus:outline-none" style={{ color: 'var(--text-primary)' }}
 />
 </div>

 {/* Purchase NAV */}
 <div>
 <label className="mb-1 flex items-center gap-2 text-sm font-medium" style={{ color: 'var(--text-secondary)' }}>
 Purchase <JargonTip term="nav">NAV</JargonTip> (optional)
 <Tooltip text="NAV at which you bought. Leave blank if unknown. You can find this on your fund statement." />
 </label>
 <input
 type="text"
 inputMode="decimal"
 pattern="[0-9]*\.?[0-9]*"
 placeholder="e.g., 45.6789"
 value={form.purchase_nav}
 onChange={(e) => { const v = e.target.value; if (v === '' || /^\d*\.?\d*$/.test(v)) setForm((f) => ({ ...f, purchase_nav: v })); }}
 className="w-full rounded-lg border border-gray-300 px-4 py-2.5 shadow-sm focus:border-indigo-400 focus:ring-2 focus:ring-indigo-200 focus:outline-none" style={{ color: 'var(--text-primary)' }}
 />
 <p className="mt-1 text-xs" style={{ color: 'var(--text-secondary)' }}>NAV at which you bought. Leave blank if unknown.</p>
 </div>

 {/* Invested Amount */}
 <div>
 <label className="mb-1 flex items-center gap-2 text-sm font-medium" style={{ color: 'var(--text-secondary)' }}>
 Invested Amount (₹)
 <Tooltip text="Total money you invested in this fund. For SIPs, enter the cumulative amount invested so far." />
 </label>
 <input
 type="text"
 inputMode="decimal"
 pattern="[0-9]*\.?[0-9]*"
 required
 placeholder="e.g., 50000"
 value={form.invested_amount}
 onChange={(e) => { const v = e.target.value; if (v === '' || /^\d*\.?\d*$/.test(v)) setForm((f) => ({ ...f, invested_amount: v })); }}
 className="w-full rounded-lg border border-gray-300 px-4 py-2.5 shadow-sm focus:border-indigo-400 focus:ring-2 focus:ring-indigo-200 focus:outline-none" style={{ color: 'var(--text-primary)' }}
 />
 </div>

 {/* Current Value */}
 <div>
 <label className="mb-1 flex items-center gap-2 text-sm font-medium" style={{ color: 'var(--text-secondary)' }}>
 Current Value (₹) (optional)
 <Tooltip text="The current market value of this holding as shown in your fund app or statement. If left blank, we'll compute it from units × latest NAV." />
 </label>
 <input
 type="text"
 inputMode="decimal"
 pattern="[0-9]*\.?[0-9]*"
 placeholder="e.g., 55000"
 value={form.current_value}
 onChange={(e) => { const v = e.target.value; if (v === '' || /^\d*\.?\d*$/.test(v)) setForm((f) => ({ ...f, current_value: v })); }}
 className="w-full rounded-lg border border-gray-300 px-4 py-2.5 shadow-sm focus:border-indigo-400 focus:ring-2 focus:ring-indigo-200 focus:outline-none" style={{ color: 'var(--text-primary)' }}
 />
 <p className="mt-1 text-xs" style={{ color: 'var(--text-secondary)' }}>Optional — check your mutual fund app for this value. We'll auto-calculate if left blank.</p>
 </div>

 {/* SIP Toggle */}
 <div className="flex items-center gap-3">
 <label className="flex items-center gap-2 text-sm font-medium" style={{ color: 'var(--text-secondary)' }}>
 Is <JargonTip term="sip" inline>SIP</JargonTip>?
 <Tooltip text="Toggle ON if this is a Systematic Investment Plan (monthly auto-investment). Toggle OFF for a one-time lump sum purchase." />
 </label>
 <button
 type="button"
 onClick={() => setForm((f) => ({ ...f, is_sip: !f.is_sip, sip_amount: f.is_sip ? '' : f.sip_amount }))}
 className={`relative inline-flex h-6 w-11 shrink-0 cursor-pointer rounded-full border-2 border-transparent transition-colors ${form.is_sip ? 'bg-indigo-600' : 'bg-gray-300'}`}
 >
 <span className={`pointer-events-none inline-block h-5 w-5 rounded-full bg-white shadow transition-transform ${form.is_sip ? 'translate-x-5' : 'translate-x-0'}`} />
 </button>
 </div>

 {/* SIP Amount */}
 {form.is_sip && (
 <div className="space-y-3">
 <div>
 <label className="mb-1 flex items-center gap-2 text-sm font-medium" style={{ color: 'var(--text-secondary)' }}>
 <JargonTip term="sip" inline>SIP</JargonTip> Amount (₹/month)
 <Tooltip text="Monthly SIP instalment amount. This is the fixed amount debited each month." />
 </label>
 <input
 type="text"
 inputMode="decimal"
 pattern="[0-9]*\.?[0-9]*"
 placeholder="e.g., 5000"
 value={form.sip_amount}
 onChange={(e) => { const v = e.target.value; if (v === '' || /^\d*\.?\d*$/.test(v)) setForm((f) => ({ ...f, sip_amount: v })); }}
 className="w-full rounded-lg border border-gray-300 px-4 py-2.5 shadow-sm focus:border-indigo-400 focus:ring-2 focus:ring-indigo-200 focus:outline-none" style={{ color: 'var(--text-primary)' }}
 />
 </div>
 <div className="grid grid-cols-2 gap-3">
 <div>
 <label className="mb-1 flex items-center gap-2 text-sm font-medium" style={{ color: 'var(--text-secondary)' }}>
 SIP Day
 <Tooltip text="Day of the month your SIP is debited (1-28). Check your mutual fund app for the exact date." />
 </label>
 <input
 type="number"
 min="1"
 max="28"
 placeholder="e.g., 15"
 aria-label="SIP Day of Month"
 value={form.sip_day}
 onChange={(e) => setForm((f) => ({ ...f, sip_day: e.target.value }))}
 className="w-full rounded-lg border border-gray-300 px-4 py-2.5 shadow-sm focus:border-indigo-400 focus:ring-2 focus:ring-indigo-200 focus:outline-none" style={{ color: 'var(--text-primary)' }}
 />
 <p className="text-xs mt-0.5" style={{ color: 'var(--text-secondary)' }}>💡 Day of month (1-28)</p>
 </div>
 <div>
 <label className="mb-1 flex items-center gap-2 text-sm font-medium" style={{ color: 'var(--text-secondary)' }}>
 SIP Start Date
 <Tooltip text="When did you start this SIP? This helps calculate how many installments have been invested so far." />
 </label>
 <input
 type="date"
 aria-label="SIP Start Date"
 value={form.sip_start_date}
 onChange={(e) => setForm((f) => ({ ...f, sip_start_date: e.target.value }))}
 className="w-full rounded-lg border border-gray-300 px-4 py-2.5 shadow-sm focus:border-indigo-400 focus:ring-2 focus:ring-indigo-200 focus:outline-none" style={{ color: 'var(--text-primary)' }}
 />
 <p className="text-xs mt-0.5" style={{ color: 'var(--text-secondary)' }}>💡 When your first SIP was debited</p>
 </div>
 </div>
 </div>
 )}

 <button
 type="submit"
 disabled={submitting}
 className="w-full cursor-pointer rounded-lg bg-indigo-600 px-6 py-2.5 text-sm font-semibold text-white shadow hover:bg-indigo-700 disabled:opacity-50"
 >
 {submitting ? <><svg className="inline-block w-4 h-4 mr-1 animate-spin" viewBox="0 0 24 24" fill="none"><circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4"/><path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8v4a4 4 0 00-4 4H4z"/></svg>Saving…</> : editingId ? 'Update Holding' : 'Add Holding'}
 </button>
 </form>
 </div>{/* end inner scroll */}
 </div>
 </div>
 )}

 {/* ── Import Portfolio Modal ── */}
 {showImport && (
 <div className="fixed inset-0 z-40 flex items-center justify-center bg-black/40" onClick={closeImport}>
 <div className="relative mx-4 max-h-[90vh] w-full max-w-2xl overflow-hidden rounded-2xl border border-gray-200 shadow-xl" style={{ backgroundColor: 'var(--card-bg)' }}
 onClick={(e) => e.stopPropagation()}>
 <div className="max-h-[90vh] overflow-y-auto p-6">
 <button type="button" onClick={closeImport}
 className="absolute right-4 top-4 z-10 cursor-pointer hover:text-red-500" style={{ color: 'var(--text-secondary)' }}>✕</button>

 <h2 className="mb-1 text-lg font-semibold" style={{ color: 'var(--text-secondary)' }}>📥 Import Portfolio</h2>
 <p className="mb-4 text-xs" style={{ color: 'var(--text-secondary)' }}>Upload a provider holdings file (CSV/XLS/XLSX), a clear portfolio screenshot, or a Detailed CAS PDF.</p>

 {/* Tabs */}
 <div className="mb-4 flex gap-1 rounded-lg p-1" style={{ backgroundColor: 'var(--card-bg)' }}>
 {[
 { id: 'csv', label: '📄 CSV / Excel', hint: 'Provider holdings · .csv/.xls/.xlsx' },
 { id: 'screenshot', label: '📷 Screenshot', hint: 'Any app screenshot' },
 { id: 'cas', label: '📋 CAS PDF', hint: 'CAMS / KFintech / MFCentral / NSDL / CDSL' },
 ].map(tab => (
 <button key={tab.id} type="button"
 disabled={importLoading}
 className={`flex-1 rounded-md px-3 py-2 text-center text-sm font-medium transition disabled:cursor-not-allowed disabled:opacity-60 ${importTab === tab.id ? 'shadow-sm' : ''}`} style={importTab === tab.id ? { backgroundColor: 'var(--card-bg)', color: 'var(--accent)' } : { color: 'var(--text-secondary)' }}
 onClick={() => { setImportTab(tab.id); setImportResults(null); setImportStatus(null) }}>
 <span className="block">{tab.label}</span>
 <span className="block text-xs font-normal" style={{ color: 'var(--text-secondary)' }}>{tab.hint}</span>
 </button>
 ))}
 </div>

 {/* Upload area */}
 {!importResults && (
 <div className="space-y-4">
 <label className={`flex flex-col items-center gap-3 rounded-xl border-2 border-dashed p-8 transition ${importLoading ? 'cursor-wait' : 'cursor-pointer'}`} style={{ backgroundColor: 'var(--page-bg)', borderColor: 'var(--border-primary)' }}
 onMouseEnter={e => { e.currentTarget.style.borderColor = 'rgba(99,102,241,0.5)'; e.currentTarget.style.backgroundColor = 'rgba(99,102,241,0.04)' }}
 onMouseLeave={e => { e.currentTarget.style.borderColor = 'var(--border-primary)'; e.currentTarget.style.backgroundColor = 'var(--page-bg)' }}>
 <input
 type="file"
 className="hidden"
 disabled={importLoading}
 onChange={handleImportFile}
 aria-label={importTab === 'csv'
   ? 'Upload portfolio CSV or Excel file'
   : importTab === 'screenshot'
     ? 'Upload portfolio screenshot'
     : 'Upload CAS PDF'}
 accept={importTab === 'csv'
   ? '.csv,.tsv,.txt,.xls,.xlsx,text/csv,application/vnd.ms-excel,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
   : importTab === 'screenshot' ? 'image/*' : '.pdf,application/pdf'}
 />
 {importLoading ? (
 <div className="flex w-full flex-col items-center gap-3 text-center" role="status" aria-live="polite" aria-label="Import status">
 <div className="h-8 w-8 animate-spin rounded-full border-3 border-indigo-200 border-t-indigo-600" />
 <span className="text-sm font-semibold text-indigo-500">
 {importStatus?.phase === 'processing'
  ? importTab === 'screenshot'
   ? 'Upload complete — analyzing screenshot…'
   : importTab === 'cas'
    ? 'Upload complete — processing CAS PDF…'
    : 'Upload complete — processing workbook…'
  : `Uploading ${importStatus?.fileName || 'statement'}${importStatus?.progress != null ? ` — ${importStatus.progress}%` : '…'}`}
 </span>
 {importStatus?.phase === 'uploading' && importStatus.progress != null && (
  <div className="h-2 w-full max-w-sm overflow-hidden rounded-full bg-indigo-100"
   role="progressbar" aria-label="File upload progress" aria-valuemin="0" aria-valuemax="100" aria-valuenow={importStatus.progress}>
   <div className="h-full rounded-full bg-indigo-600 transition-all" style={{ width: `${importStatus.progress}%` }} />
  </div>
 )}
 <span className="max-w-md text-xs" style={{ color: 'var(--text-secondary)' }}>
 {importStatus?.phase === 'processing'
  ? importTab === 'screenshot'
   ? 'Extracting holdings and preparing them for your review.'
   : importTab === 'cas'
    ? 'Reading holdings and transactions, then matching schemes with official AMFI identifiers. Large statements can take up to two minutes.'
    : 'Reading every workbook sheet, reconciling holdings and transactions, then matching schemes with official AMFI identifiers.'
  : 'Your file is being uploaded securely. Keep this window open.'}
 </span>
 </div>
 ) : (
 <>
 <span className="text-3xl">{importTab === 'csv' ? '📄' : importTab === 'screenshot' ? '📷' : '📋'}</span>
 <span className="text-sm font-medium" style={{ color: 'var(--text-secondary)' }}>
 {importTab === 'csv' ? 'Choose a CSV, XLS, or XLSX portfolio file' :
 importTab === 'screenshot' ? 'Drop portfolio screenshot or click to browse' :
 'Drop CAS PDF here or click to browse'}
 </span>
 <span className="text-xs" style={{ color: 'var(--text-secondary)' }}>
 {importTab === 'csv' ? 'Supports provider holdings files and Detailed CAS Excel exports' :
 importTab === 'screenshot' ? 'Supported: PNG, JPEG, WebP — uses AI to extract fund data' :
 'CAS from CAMS, KFintech, MFCentral, NSDL, or CDSL'}
 </span>
 </>
 )}
 </label>

 {/* Format-specific hints */}
 {importTab === 'csv' && (
 <div className="rounded-lg p-3 text-xs" style={{ backgroundColor: 'rgba(59,130,246,0.1)', color: '#1d4ed8' }}>
 <p className="font-semibold mb-1">💡 Download the holdings report — not an order or cash statement:</p>
 <ul className="ml-4 list-disc space-y-0.5">
 <li><strong>Groww:</strong> Profile → Reports → Mutual Funds - Holdings statement → Download XLSX</li>
 <li><strong>Zerodha:</strong> Console → Portfolio → Holdings → XLSX beside Download</li>
 <li><strong>Kuvera:</strong> Download the Portfolio Snapshot and use the Excel version when offered</li>
 <li><strong>MFCentral:</strong> Sign in → Statements / CAS → Detailed CAS → Download XLSX</li>
 <li><strong>CAMS / KFintech:</strong> Request a Detailed CAS. If the portal offers Excel, upload it here; otherwise use the secure PDF sent by email.</li>
 </ul>
 <p className="mt-2 font-medium">Use a current holdings/portfolio statement. Order history, transaction history alone, and balance/cash statements may omit units or contain no mutual-fund holdings.</p>
 </div>
 )}
 {importTab === 'screenshot' && (
 <div className="rounded-lg p-3 text-xs" style={{ backgroundColor: 'rgba(59,130,246,0.1)', color: '#1d4ed8' }}>
 <p className="font-semibold mb-1">💡 Tips for best results:</p>
 <ul className="ml-4 list-disc space-y-0.5">
 <li>Use a clear, high-resolution screenshot</li>
 <li>Include the full fund names and amounts in the frame</li>
 <li>Works with Groww, Zerodha, Kuvera, ET Money, Paytm Money & more</li>
 <li>Multiple screenshots? Import one at a time</li>
 </ul>
 </div>
 )}
 {importTab === 'cas' && (
 <div className="space-y-3">
 <div className="rounded-lg p-3 text-xs" style={{ backgroundColor: 'rgba(59,130,246,0.1)', color: '#1d4ed8' }}>
 <label htmlFor="cas-pdf-password" className="mb-1 block font-semibold">🔒 CAS PDF Password</label>
 <p id="cas-password-help" className="mb-2">Enter the exact password used when downloading. Passwords are case-sensitive and may contain lowercase letters, spaces, or symbols.</p>
 <input id="cas-pdf-password" type="password" placeholder="Enter the exact PDF password" value={casPassword} onChange={e => setCasPassword(e.target.value)}
 className="w-full rounded-md border px-3 py-2 text-sm font-mono tracking-wider"
 autoCapitalize="none" autoCorrect="off" spellCheck={false} aria-describedby="cas-password-help"
 style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)', color: 'var(--text-primary)' }} />
 </div>
 <details className="rounded-lg p-3 text-xs" style={{ backgroundColor: 'rgba(16,185,129,0.1)', color: '#047857' }}>
 <summary className="cursor-pointer font-semibold">📥 How to get the correct Detailed CAS PDF</summary>
 <ol className="ml-4 mt-2 list-decimal space-y-1">
 <li>Open the official <a href="https://www.camsonline.com/Investors/Statements/Consolidated-Account-Statement" target="_blank" rel="noopener noreferrer" className="underline font-medium">CAMS CAS request</a>, <a href="https://mfs.kfintech.com/investor/General/ConsolidatedAccountStatement" target="_blank" rel="noopener noreferrer" className="underline font-medium">KFintech CAS request</a>, or <a href="https://app.mfcentral.com/investor/signin" target="_blank" rel="noopener noreferrer" className="underline font-medium">MFCentral sign-in</a>.</li>
 <li>Select <strong>&quot;Detailed&quot;</strong>, not Summary, and choose the widest date range you need.</li>
 <li><strong>CAMS / KFintech:</strong> enter the registered email/PAN and create any password the portal accepts. The secure PDF is sent to your registered email.</li>
 <li><strong>MFCentral:</strong> open Statements / CAS, generate Detailed CAS, and choose PDF. If XLSX is offered, upload it under CSV / Excel for reliable cost basis.</li>
 <li><strong>NSDL / CDSL:</strong> upload the depository CAS PDF. Mutual-fund holdings are imported, but these PDFs do not provide a parser-verifiable transaction ledger.</li>
 <li>Upload the PDF here and enter the exact password you created, including its original case, spaces, and symbols.</li>
 </ol>
 <p className="mt-2 font-medium">Detailed RTA CAS provides the best available history. NSDL/CDSL and some other PDFs may omit reliable cost basis or transactions; review stays available, but rows without cost basis cannot be saved.</p>
 </details>
 </div>
 )}
 </div>
 )}

 {/* Import results / review */}
 {importResults && (
 <div className="space-y-4">
 <div className="flex items-center gap-3 rounded-lg p-3" style={{ backgroundColor: 'rgba(22,163,74,0.1)' }}>
 <span className="text-xl">✅</span>
 <div>
 <p className="text-sm font-semibold" style={{ color: '#15803d' }}>Found {importResults.total_found} funds</p>
 <p className="text-xs" style={{ color: '#15803d' }}>
 {importResults.matched} matched to AMFI database
 {importResults.unmatched > 0 && ` · ${importResults.unmatched} need manual mapping`}
 {` · Format: ${importResults.import_type}`}
 </p>
 {importResults.investor_info?.name && (
 <p className="text-xs mt-0.5" style={{ color: '#15803d' }}>👤 {importResults.investor_info.name}
 {importResults.statement_period?.from && ` · ${importResults.statement_period.from} to ${importResults.statement_period.to}`}
 </p>
 )}
 </div>
 </div>

 {importResults.holdings.some((h) => h.match_type === 'fuzzy') && (
 <div className="rounded-lg border p-3 text-xs" style={{ borderColor: 'rgba(217,119,6,0.35)', backgroundColor: 'rgba(245,158,11,0.1)', color: '#92400e' }}>
 <p className="font-semibold">Why some scheme matches need review</p>
 <p className="mt-1">Some provider scheme names differ from the current AMFI name. We compare the fund house, scheme identity, plan, option, NAV, and official ISIN when available. Fuzzy matching affects only the scheme name-to-code mapping — your units and statement values are not estimated.</p>
 </div>
 )}

 {importResults.holdings.some((h) => h.cost_basis_method === 'weighted_average_from_transactions') && (
 <div className="rounded-lg border p-3 text-xs" style={{ borderColor: 'rgba(217,119,6,0.35)', backgroundColor: 'rgba(245,158,11,0.1)', color: '#92400e' }}>
 <p className="font-semibold">Transaction history detected</p>
 <p className="mt-1">The invested amount is the remaining weighted-average cost reconstructed from purchases and redemptions. These rows are not selected automatically and usually do not include today&apos;s market value, so review the figures before saving.</p>
 </div>
 )}

 {importResults.holdings.some((h) => h.cost_basis_unavailable) && (
 <div className="rounded-lg border p-3 text-xs" style={{ borderColor: 'rgba(217,119,6,0.35)', backgroundColor: 'rgba(245,158,11,0.1)', color: '#92400e' }}>
 <p className="font-semibold">Invested amount unavailable in this PDF</p>
 <p className="mt-1">Review is available, but saving is disabled because the PDF does not contain a reliable cost basis. Upload the matching MFCentral Excel statement to import these holdings safely.</p>
 </div>
 )}

 {/* Fund review list */}
 <div className="space-y-2 max-h-80 overflow-y-auto">
 {importResults.holdings.map((h, i) => (
 <div key={i} className="flex items-start gap-3 rounded-lg border p-3 transition"
 style={
 h.scheme_code
 ? importSelected.has(i)
 ? { borderColor: 'rgba(99,102,241,0.3)', backgroundColor: 'var(--page-bg)' }
 : { borderColor: 'var(--border-primary)' }
 : { borderColor: 'rgba(220,38,38,0.25)', backgroundColor: 'var(--page-bg)' }
 }>
 {h.scheme_code && !h.cost_basis_unavailable && !h.match_conflict ? (
 <input type="checkbox" checked={importSelected.has(i)} onChange={() => toggleImportSelect(i)}
 className="mt-1 h-4 w-4 rounded border-gray-300 text-indigo-400 accent-indigo-600" />
 ) : h.match_conflict ? (
 <span className="mt-0.5 text-sm text-amber-600" title="Scheme identifier conflict">⚠️</span>
 ) : h.cost_basis_unavailable ? (
 <span className="mt-0.5 text-sm text-amber-600" title="Invested amount unavailable">⚠️</span>
 ) : (
 <span className="mt-0.5 text-sm text-red-400" title="No AMFI match found">⚠️</span>
 )}
 <div className="min-w-0 flex-1">
 <p className="text-sm font-medium leading-snug" style={{ color: 'var(--text-primary)' }}>{h.scheme_name}</p>
 <div className="mt-1 flex flex-wrap gap-x-3 gap-y-0.5 text-xs" style={{ color: 'var(--text-secondary)' }}>
 {h.scheme_code && <span>Code: {h.scheme_code}</span>}
 {h.units != null && <span>Units: {h.units}</span>}
 {h.invested_amount != null && <span>Invested: ₹{Number(h.invested_amount).toLocaleString('en-IN')}</span>}
 {h.current_value != null && <span>Value: ₹{Number(h.current_value).toLocaleString('en-IN')}</span>}
 {h.is_sip && <span className="text-blue-400">SIP{h.sip_amount ? `: ₹${h.sip_amount}/mo` : ''}</span>}
 {h.folio && <span>Folio: {h.folio}</span>}
 {h.transaction_count > 0 && (
 <span className="text-emerald-500">
 {h.transaction_count} txns{h.transaction_history_complete === false ? ' (partial)' : ''}
 </span>
 )}
 </div>
 {['exact', 'exact_amfi', 'exact_isin'].includes(h.match_type) && (
 <p className="mt-0.5 text-xs" style={{ color: '#15803d' }}>✓ Verified AMFI scheme match</p>
 )}
 {h.match_type === 'normalized' && (
 <p className="mt-0.5 text-xs" style={{ color: '#15803d' }}>✓ AMFI name matched after formatting differences</p>
 )}
 {h.match_type === 'fuzzy' && (
 <>
 <p className="mt-0.5 text-xs" style={{ color: '#92400e' }}>Closest AMFI name match ({Math.round((h.match_score ?? 0) * 100)}% name similarity) — not selected automatically</p>
 {h.source_scheme_name && h.source_scheme_name !== h.scheme_name && (
  <p className="mt-0.5 text-xs break-words" style={{ color: 'var(--text-secondary)' }}>Statement name: {h.source_scheme_name}</p>
 )}
 {h.match_warning && (
  <p className="mt-0.5 text-xs font-medium" style={{ color: '#b45309' }}>{h.match_warning}</p>
 )}
 {h.match_conflict && (
  <p className="mt-0.5 text-xs font-medium" style={{ color: '#b45309' }}>Cannot save this row until the scheme is verified. Add it manually using the confirmed AMFI scheme.</p>
 )}
 </>
 )}
 {!h.scheme_code && (
 <p className="mt-0.5 text-xs text-red-500">Could not match to AMFI database — add manually after import</p>
 )}
 {h.cost_basis_unavailable && (
 <p className="mt-0.5 text-xs" style={{ color: '#92400e' }}>Cannot save safely without invested amount — use the MFCentral Excel statement</p>
 )}
 </div>
 </div>
 ))}
 </div>

 {/* Actions */}
 <div className="flex items-center justify-between border-t border-gray-100 pt-4">
 <button type="button" onClick={() => setImportResults(null)}
 className="text-sm" style={{ color: 'var(--text-secondary)' }}>← Upload different file</button>
 <div className="flex gap-2">
 <span className="self-center text-xs" style={{ color: 'var(--text-secondary)' }}>{importSelected.size} selected</span>
 <button type="button" onClick={confirmImport} disabled={importSelected.size === 0 || confirmLoading}
 className="rounded-lg bg-indigo-600 px-5 py-2 text-sm font-semibold text-white shadow hover:bg-indigo-700 disabled:opacity-50">
 {confirmLoading ? 'Importing…' : `Import ${importSelected.size} Funds`}
 </button>
 </div>
 </div>
 </div>
 )}
 </div>
 </div>
 </div>
 )}

 {/* ── Emergency Fund Alert ── */}
 {holdings.length > 0 && !emergencyDismissed && !holdings.some(h =>
  /(liquid|overnight|money\s*market|ultra\s*short)/i.test((h.category || '') + ' ' + (h.scheme_name || ''))
 ) && (
 <div className="rounded-xl border px-4 py-3 flex flex-wrap items-start gap-3" style={{ borderColor: 'rgba(245,158,11,0.4)', backgroundColor: 'rgba(245,158,11,0.08)' }}>
  <div className="flex-1 min-w-0">
  <p className="text-sm font-semibold" style={{ color: '#92400e' }}>
   ⚠️ No emergency buffer detected
  </p>
  <p className="text-xs mt-1 leading-relaxed" style={{ color: '#92400e' }}>
   Consider keeping 3-6 months' expenses in a liquid or overnight fund for instant access during emergencies.
  </p>
  <button onClick={() => navigate('/glossary')} className="mt-1 text-xs font-semibold text-amber-700 hover:underline">Learn why →</button>
  </div>
  <button
  onClick={() => { setEmergencyDismissed(true); localStorage.setItem('dismiss_emergency_alert', '1') }}
  className="text-xs px-2 py-1 rounded hover:bg-amber-100 transition-colors shrink-0"
  style={{ color: '#92400e' }}
  aria-label="Dismiss emergency fund alert"
  >✕</button>
 </div>
 )}

 {/* ── Holdings Table / Empty State ── */}
 {holdings.length === 0 ? (
 <div className="rounded-2xl border border-gray-200 py-12 text-center shadow-sm px-6" style={{ backgroundColor: 'var(--card-bg)' }}>
 <p className="text-4xl">📂</p>
 <p className="mt-4 text-lg font-semibold" style={{ color: 'var(--text-secondary)' }}>No holdings yet</p>
 <p className="mt-1 text-sm" style={{ color: 'var(--text-secondary)' }}>Add your first mutual fund or import from Groww, Zerodha, Kuvera & more.</p>
 <div className="mt-6 flex justify-center gap-3">
 <button type="button" onClick={() => { setShowImport(true); setImportResults(null); setImportStatus(null) }}
 className="cursor-pointer rounded-lg border px-5 py-2.5 text-sm font-semibold shadow-sm transition-colors"
 style={{ backgroundColor: 'var(--card-bg)', borderColor: 'rgba(99,102,241,0.3)', color: 'var(--accent)' }}
 onMouseEnter={e => e.currentTarget.style.backgroundColor = 'rgba(99,102,241,0.06)'}
 onMouseLeave={e => e.currentTarget.style.backgroundColor = 'var(--card-bg)'}
 aria-label="Import portfolio from file">
 📥 Import Portfolio
 </button>
 <button type="button" onClick={openAddForm}
 className="cursor-pointer rounded-lg bg-indigo-600 px-6 py-2.5 text-sm font-semibold text-white shadow hover:bg-indigo-700"
 aria-label="Add a mutual fund holding manually">
 + Add Manually
 </button>
 </div>
 <div className="mt-6 mx-auto max-w-lg text-left space-y-3">
 <div className="rounded-xl border px-4 py-3" style={{ borderColor: 'rgba(59,130,246,0.25)', backgroundColor: 'rgba(59,130,246,0.1)' }}>
 <p className="text-sm" style={{ color: '#1d4ed8' }}>
 📱 <strong>Import from your provider</strong>: Use Groww&apos;s Mutual Funds - Holdings statement, a supported broker CSV/Excel export, or a CAMS/KFintech CAS PDF.
 </p>
 </div>
 <div className="rounded-xl border px-4 py-3" style={{ borderColor: 'rgba(59,130,246,0.25)', backgroundColor: 'rgba(59,130,246,0.1)' }}>
 <p className="text-sm" style={{ color: '#1d4ed8' }}>
 ✏️ <strong>Manual Entry</strong>: Use the Add Holding form to add funds one by one — search by fund name and we'll auto-fill the details.
 </p>
 </div>
 </div>
 </div>
 ) : (
 <div className="rounded-2xl border shadow-sm" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
 <table className="w-full text-left text-sm">
 <thead className="border-b text-xs font-semibold uppercase tracking-wide" style={{ backgroundColor: 'var(--page-bg)', color: 'var(--text-secondary)', borderColor: 'var(--border-primary)' }}>
 <tr>
 <th className="px-2 sm:px-3 py-2.5 text-left">Fund</th>
 <th className="px-2 sm:px-3 py-2.5 text-right hidden sm:table-cell">Units</th>
 <th className="px-2 sm:px-3 py-2.5 text-right">Inv.</th>
 <th className="px-2 sm:px-3 py-2.5 text-right hidden md:table-cell"><JargonTip term="nav">NAV</JargonTip></th>
 <th className="px-2 sm:px-3 py-2.5 text-right">Val.</th>
 <th className="px-2 sm:px-3 py-2.5 text-right hidden sm:table-cell">Gain</th>
 <th className="px-2 sm:px-3 py-2.5 hidden lg:table-cell">Date</th>
 <th className="px-2 sm:px-3 py-2.5 hidden lg:table-cell">Type</th>
 <th className="px-1 sm:px-3 py-2.5 text-center">⚙</th>
 </tr>
 </thead>
 <tbody className="divide-y divide-gray-100 dark:divide-gray-700">
 {holdings.slice(holdingsPage * HOLDINGS_PER_PAGE, (holdingsPage + 1) * HOLDINGS_PER_PAGE).map((h) => {
 const invested = Number(h.invested_amount || 0)
 const currentValue = h.current_value != null ? h.current_value : (h.current_nav != null && h.units ? h.current_nav * h.units : null)
 const gain = currentValue != null ? currentValue - invested : null
 const gainPct = gain != null && invested > 0 ? (gain / invested) * 100 : null

 return (
 <tr key={h.id} style={{ backgroundColor: 'var(--card-bg)' }}>
 <td className="px-2 sm:px-3 py-2.5 font-medium text-sm">
 <span className="mr-1" title={gainPct != null ? `${gainPct >= 0 ? '+' : ''}${gainPct.toFixed(1)}% gain` : 'No data'}>
 {gainPct == null ? '⚪' : gainPct > 10 ? '🟢' : gainPct >= 0 ? '🟡' : '🔴'}
 </span>
 <button
 type="button"
 onClick={() => navigate(`/fund/${h.scheme_code}`)}
 className="cursor-pointer text-left text-indigo-400 hover:text-indigo-800 hover:underline"
 >
 {h.scheme_name || h.scheme_code}
 </button>
 {h.nav_stale && (
 <span className="ml-1 inline-flex items-center rounded-full px-1.5 py-0.5 text-[10px] font-medium" style={{ backgroundColor: 'rgba(245,158,11,0.1)', color: '#92400e' }} title={`NAV data is ${h.nav_age_days} days old`}>
 ⚠ {h.nav_age_days}d old
 </span>
 )}
 </td>
 <td className="px-2 sm:px-3 py-2.5 text-right text-sm hidden sm:table-cell" style={{ color: 'var(--text-secondary)' }}>{(Number(h.units) || 0).toFixed(4)}</td>
 <td className="px-2 sm:px-3 py-2.5 text-right text-sm" style={{ color: 'var(--text-secondary)' }}>
 <span title={invested ? `₹${invested.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}` : ''}>
 {formatINR(invested)}
 </span>
 </td>
 <td className="px-2 sm:px-3 py-2.5 text-right text-sm hidden md:table-cell" style={{ color: 'var(--text-secondary)' }}>
 {h.current_nav != null ? `₹${Number(h.current_nav).toLocaleString('en-IN', { minimumFractionDigits: 4, maximumFractionDigits: 4 })}` : '—'}
 </td>
 <td className="px-2 sm:px-3 py-2.5 text-right text-sm" style={{ color: 'var(--text-secondary)' }}>
 <span title={currentValue != null ? `₹${currentValue.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}` : ''}>
 {currentValue != null ? formatINR(currentValue) : '—'}
 </span>
 </td>
 <td className="px-2 sm:px-3 py-2.5 text-right text-sm whitespace-nowrap hidden sm:table-cell">
 {gain != null ? (
 <div style={{ color: gain >= 0 ? '#15803d' : '#b91c1c' }}
 title={`Exact P&L: ${gain >= 0 ? '+' : ''}₹${gain.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })} (${(gainPct ?? 0) >= 0 ? '+' : ''}${(gainPct ?? 0).toFixed(2)}%)`}>
 <div className="font-medium">{gain >= 0 ? '+' : ''}{formatINR(gain)}</div>
 <div className="text-xs opacity-75">
 {(gainPct ?? 0) >= 0 ? '+' : ''}{(gainPct ?? 0).toFixed(2)}%
 </div>
 </div>
 ) : '—'}
 </td>
 <td className="px-2 sm:px-3 py-2.5 text-sm hidden lg:table-cell" style={{ color: 'var(--text-secondary)' }}>{formatHoldingDate(h.purchase_date)}</td>
 <td className="px-2 sm:px-3 py-2.5 hidden lg:table-cell">
 <span className="inline-block rounded-full px-2 py-0.5 text-xs font-semibold" style={h.is_sip ? { backgroundColor: 'rgba(99,102,241,0.12)', color: 'var(--accent)' } : { backgroundColor: 'var(--card-bg)', color: 'var(--text-secondary)' }}>
 {h.is_sip ? 'SIP' : 'Lump'}
 </span>
 </td>
 <td className="px-1 sm:px-3 py-2.5 text-center">
 <button
 type="button"
 onClick={() => openEditForm(h)}
 className="cursor-pointer text-indigo-500 hover:text-indigo-700"
 title="Edit"
 >
 ✎
 </button>
 <button
 type="button"
 onClick={() => handleDelete(h.id)}
 className="ml-3 cursor-pointer text-red-400 hover:text-red-600"
 title="Delete"
 >
 🗑
 </button>
 </td>
 </tr>
 )
 })}
 </tbody>
 </table>
 {holdings.length > HOLDINGS_PER_PAGE && (
 <div className="flex items-center justify-between px-4 py-3 text-sm" style={{ color: 'var(--text-secondary)' }}>
 <span>Showing {holdingsPage * HOLDINGS_PER_PAGE + 1}–{Math.min((holdingsPage + 1) * HOLDINGS_PER_PAGE, holdings.length)} of {holdings.length} funds</span>
 <div className="flex gap-2">
 <button disabled={holdingsPage === 0} onClick={() => setHoldingsPage(p => p - 1)}
 className="rounded px-3 py-1 text-xs font-medium disabled:opacity-30" style={{ backgroundColor: 'var(--page-bg)' }}>← Prev</button>
 <button disabled={(holdingsPage + 1) * HOLDINGS_PER_PAGE >= holdings.length} onClick={() => setHoldingsPage(p => p + 1)}
 className="rounded px-3 py-1 text-xs font-medium disabled:opacity-30" style={{ backgroundColor: 'var(--page-bg)' }}>Next →</button>
 </div>
 </div>
 )}
 </div>
 )}

 {/* ── Allocation Donut Chart ── */}
 {holdings.length > 0 && pieData.reduce((s, d) => s + d.value, 0) > 0 && (
 <section className="rounded-2xl border border-gray-200 p-6 shadow-sm" style={{ backgroundColor: 'var(--card-bg)' }}>
 <h2 className="mb-4 text-lg font-semibold" style={{ color: 'var(--text-secondary)' }}>Portfolio Allocation</h2>
 <div className="flex flex-col items-center gap-6 md:flex-row md:items-start">
 {/* Donut */}
 <div className="w-full md:w-1/2">
 <ResponsiveContainer width="100%" height={340}>
 <PieChart margin={{ top: 20, right: 20, bottom: 20, left: 20 }}>
 <Pie
 data={pieData}
 dataKey="value"
 nameKey="name"
 cx="50%"
 cy="50%"
 innerRadius={55}
 outerRadius={100}
 paddingAngle={2}
 label={({ percent, x, y, textAnchor }) => (
 <text x={x} y={y} textAnchor={textAnchor} dominantBaseline="central" className="fill-gray-700 dark:fill-gray-300 text-xs font-semibold">
 {(percent * 100).toFixed(1)}%
 </text>
 )}
 labelLine={{ stroke: '#9ca3af', strokeWidth: 1 }}
 >
 {pieData.map((_, idx) => (
 <Cell key={idx} fill={PIE_COLORS[idx % PIE_COLORS.length]} />
 ))}
 </Pie>
 <RechartsTooltip
 formatter={(value, _name, props) => [formatINRFull(value), props.payload.fullName]}
 />
 </PieChart>
 </ResponsiveContainer>
 </div>
 {/* Legend list */}
 <div className="w-full md:w-1/2 space-y-2 overflow-y-auto max-h-[340px]">
 {(() => {
 const total = pieData.reduce((s, p) => s + p.value, 0)
 return pieData.map((d, idx) => {
 const pct = total > 0 ? ((d.value / total) * 100).toFixed(1) : '0.0'
 return (
 <div
 key={idx}
 className="flex cursor-pointer items-start gap-2 rounded-lg px-3 py-2 transition-colors"
 onMouseEnter={e => e.currentTarget.style.backgroundColor = 'rgba(99,102,241,0.06)'}
 onMouseLeave={e => e.currentTarget.style.backgroundColor = 'transparent'}
 title={d.fullName}
 onClick={() => navigate(`/fund/${d.code}`)}
 >
 <span
 className="mt-1 inline-block h-3 w-3 shrink-0 rounded-sm"
 style={{ backgroundColor: PIE_COLORS[idx % PIE_COLORS.length] }}
 />
 <div className="min-w-0 flex-1">
 <p className="text-sm leading-snug break-words hover:underline" style={{ color: 'var(--accent)' }}>{d.fullName}</p>
 <p className="mt-0.5 text-xs" style={{ color: 'var(--text-secondary)' }}>
 {formatINR(d.value)} · <span className="font-semibold" style={{ color: 'var(--text-secondary)' }}>{pct}%</span>
 </p>
 </div>
 </div>
 )
 })
 })()}
 </div>
 </div>
 </section>
 )}

 {/* ── Performance Chart ── */}
 {holdings.length > 0 && (
 <section className="rounded-2xl border border-gray-200 p-6 shadow-sm" style={{ backgroundColor: 'var(--card-bg)' }}>
 <div className="mb-4 flex items-center justify-between">
 <div>
 <h2 className="text-lg font-semibold" style={{ color: 'var(--text-primary)' }}>Portfolio Performance</h2>
 <p className="text-xs mt-0.5" style={{ color: 'var(--text-secondary)' }}>Daily portfolio value over time — auto-tracked each day the server runs</p>
 </div>
 <div className="flex items-center gap-3">
 {xirr?.xirr != null && (
 <div className="text-right" title="Extended Internal Rate of Return — your true annualized return accounting for the timing of all investments">
 <span className="text-xs" style={{ color: 'var(--text-secondary)' }}><JargonTip term="xirr" /></span>
 <p className="text-lg font-bold" style={{ color: xirr.xirr >= 0 ? '#15803d' : '#b91c1c' }}>
 {xirr.xirr >= 0 ? '+' : ''}{Number(xirr.xirr).toFixed(2)}%
 </p>
 </div>
 )}
 </div>
 </div>

 {snapshotsLoading ? (
 <div className="flex items-center justify-center py-12">
 <div className="h-6 w-6 animate-spin rounded-full border-2 border-indigo-300 border-t-indigo-600" />
 <span className="ml-3 text-sm" style={{ color: 'var(--text-secondary)' }}>Loading performance data…</span>
 </div>
 ) : snapshots.length > 1 ? (
 <ResponsiveContainer width="100%" height={300}>
 <AreaChart data={snapshots} margin={{ top: 10, right: 10, bottom: 0, left: 10 }}>
 <defs>
 <linearGradient id="gradInvested" x1="0" y1="0" x2="0" y2="1">
 <stop offset="5%" stopColor="#6366f1" stopOpacity={0.15} />
 <stop offset="95%" stopColor="#6366f1" stopOpacity={0} />
 </linearGradient>
 <linearGradient id="gradCurrent" x1="0" y1="0" x2="0" y2="1">
 <stop offset="5%" stopColor="#10b981" stopOpacity={0.2} />
 <stop offset="95%" stopColor="#10b981" stopOpacity={0} />
 </linearGradient>
 </defs>
 <CartesianGrid strokeDasharray="3 3" stroke="#f0f0f0" />
 <XAxis
 dataKey="date"
 tickFormatter={(d) => { const dt = new Date(d); return `${dt.getDate()}/${dt.getMonth() + 1}` }}
 tick={{ fontSize: 11 }}
 stroke="#9ca3af"
 />
 <YAxis
 tickFormatter={(v) => `₹${(v / 100000).toFixed(1)}L`}
 tick={{ fontSize: 11 }}
 stroke="#9ca3af"
 width={70}
 />
 <RechartsTooltip
 formatter={(value, name) => [formatINRFull(value), name === 'total_invested' ? 'Invested' : 'Current Value']}
 labelFormatter={(d) => new Date(d).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' })}
 />
 <Legend
 formatter={(value) => value === 'total_invested' ? 'Invested' : 'Current Value'}
 wrapperStyle={{ fontSize: '12px' }}
 />
 <Area type="monotone" dataKey="total_invested" stroke="#6366f1" fill="url(#gradInvested)" strokeWidth={2} dot={false} />
 <Area type="monotone" dataKey="total_current_value" stroke="#10b981" fill="url(#gradCurrent)" strokeWidth={2} dot={false} />
 </AreaChart>
 </ResponsiveContainer>
 ) : (
 <div className="rounded-lg py-10 text-center" style={{ backgroundColor: 'var(--page-bg)' }}>
 <p className="text-3xl">📈</p>
 <p className="mt-2 text-sm font-medium" style={{ color: 'var(--text-secondary)' }}>Performance chart will appear after 2+ days of data</p>
 <p className="mt-1 text-xs" style={{ color: 'var(--text-secondary)' }}>
 A snapshot of your portfolio value is captured daily. Keep the server running or visit again tomorrow.
 </p>
 </div>
 )}

 {xirr?.message && !xirr?.xirr && (
 <p className="mt-3 text-xs text-center" style={{ color: 'var(--text-secondary)' }}>ℹ️ {xirr.message}. Add transaction history for accurate XIRR calculation.</p>
 )}
 </section>
 )}
 </div>
 )
}
