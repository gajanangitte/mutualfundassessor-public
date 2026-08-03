import { useState, useEffect, useCallback } from 'react'
import { Link } from 'react-router-dom'
import api from '../lib/api'
import SEO from '../components/SEO'
import { trackProfileUpdate, trackFunnelStep, bumpSessionEngagement } from '../lib/analytics'
import Tooltip from '../components/Tooltip'
import { useToast } from '../lib/ToastContext'
import { useAuth } from '../lib/AuthContext'
import { deleteAccount as firebaseDeleteAccount } from '../lib/firebase'
import { CONTACT_EMAIL } from '../lib/publicConfig'

const RISK_OPTIONS = [
  {
    value: 'conservative',
    label: 'Conservative',
    icon: '🛡️',
    color: 'conservative-risk',
    colorStyle: { borderColor: 'rgba(22,163,74,0.4)', backgroundColor: 'rgba(22,163,74,0.1)', color: '#15803d' },
    selectedRing: 'ring-green-400',
    description:
      'Lower risk, stable returns (6-10% per year). Best for short-term goals or risk-averse investors.',
  },
  {
    value: 'moderate',
    label: 'Moderate',
    icon: '⚖️',
    color: 'moderate-risk',
    colorStyle: { borderColor: 'rgba(234,179,8,0.4)', backgroundColor: 'rgba(234,179,8,0.1)', color: '#a16207' },
    selectedRing: 'ring-yellow-400',
    description:
      'Balanced risk-return (10-15% per year). Mix of equity and debt. Good for medium-term goals.',
  },
  {
    value: 'aggressive',
    label: 'Aggressive',
    icon: '🚀',
    color: 'aggressive-risk',
    colorStyle: { borderColor: 'rgba(220,38,38,0.4)', backgroundColor: 'rgba(220,38,38,0.1)', color: '#b91c1c' },
    selectedRing: 'ring-red-400',
    description:
      'Higher risk, potentially higher returns (15%+ per year). Mostly equity. Best for long-term goals.',
  },
]

const GOAL_TYPES = [
  { value: 'retirement', label: 'Retirement', icon: '🏖️', example: 'e.g., ₹2 Cr in 25 years' },
  {
    value: 'house_purchase',
    label: 'House Purchase',
    icon: '🏠',
    example: 'e.g., ₹50 Lakh (₹50,00,000) down payment in 5 years',
  },
  {
    value: 'children_education',
    label: "Children's Education",
    icon: '🎓',
    example: 'e.g., ₹30 Lakh in 15 years',
  },
  {
    value: 'emergency_fund',
    label: 'Emergency Fund',
    icon: '🆘',
    example: 'e.g., 6 months expenses = ₹3 Lakh',
  },
  {
    value: 'wealth_building',
    label: 'Wealth Building',
    icon: '💰',
    example: 'e.g., ₹1 Cr corpus in 10 years',
  },
  {
    value: 'tax_saving',
    label: 'Tax Saving',
    icon: '📋',
    example: 'e.g., ₹1.5 Lakh/year ELSS (tax-saving fund) investment',
  },
]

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

const emptyGoal = { goal_type: '', target_amount: '', timeline_years: '', description: '' }

export default function Profile() {
  const [profile, setProfile] = useState({
    monthly_salary: '',
    monthly_commitment: '',
    risk_tolerance: 'moderate',
    tax_regime: 'new',
  })
  const [goals, setGoals] = useState([])
  const [holdings, setHoldings] = useState([])
  const [profileExists, setProfileExists] = useState(false)
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const { success: toastSuccess, error: toastError } = useToast()
  const [showGoalForm, setShowGoalForm] = useState(false)
  const [newGoal, setNewGoal] = useState({ ...emptyGoal })
  const [addingGoal, setAddingGoal] = useState(false)
  const [notifications, setNotifications] = useState({
    weekly_digest: false,
    nav_alerts: true,
    email: '',
    email_available: false,
    delivery_available: false,
    last_digest_sent_at: null,
  })
  const [notificationSaving, setNotificationSaving] = useState(false)
  const [exporting, setExporting] = useState(false)
  const [deleting, setDeleting] = useState(false)
  const { user, logout } = useAuth()

  const showToast = useCallback((message, type = 'success') => {
    if (type === 'error') toastError(message)
    else toastSuccess(message)
  }, [toastSuccess, toastError])

  // Load profile on mount
  useEffect(() => {
    async function load() {
      try {
        const res = await api.get('/user/profile')
        const data = res.data
        setProfile({
          monthly_salary: data.monthly_salary || '',
          monthly_commitment: data.monthly_commitment || '',
          risk_tolerance: data.risk_tolerance ?? 'moderate',
          tax_regime: data.tax_regime ?? 'new',
        })
        setGoals(data.goals ?? [])
        setProfileExists(true)
      } catch (err) {
        if (err.response?.status !== 404) {
          showToast('Failed to load profile', 'error')
        }
      } finally {
        setLoading(false)
      }
    }
    load()
    // Load holdings for goal-fund mapping
    api.get('/portfolio/holdings').then(res => {
      const data = res.data
      setHoldings(Array.isArray(data) ? data : data?.funds ?? [])
    }).catch(e => console.warn('Holdings load failed:', e?.message))
    api.get('/user/notification-preferences').then(res => {
      const data = res.data || {}
      setNotifications({
        weekly_digest: Boolean(data.weekly_digest),
        nav_alerts: data.nav_alerts !== false,
        email: data.email || '',
        email_available: Boolean(data.email_available),
        delivery_available: Boolean(data.delivery_available),
        last_digest_sent_at: data.last_digest_sent_at || null,
      })
    }).catch(e => console.warn('Notification preferences load failed:', e?.message))
  }, [showToast])

  async function handleSaveProfile(e) {
    e.preventDefault()
    const salary = Number(profile.monthly_salary)
    const commitment = Number(profile.monthly_commitment)
    if (salary < 0 || commitment < 0) {
      showToast('Salary and SIP commitment cannot be negative', 'error')
      return
    }
    if (commitment > salary) {
      showToast('SIP commitment should not exceed your salary', 'error')
      return
    }
    setSaving(true)
    try {
      const payload = {
        monthly_salary: salary,
        monthly_commitment: commitment,
        risk_tolerance: profile.risk_tolerance,
        tax_regime: profile.tax_regime,
      }
      if (profileExists) {
        await api.put('/user/profile', payload)
      } else {
        await api.post('/user/profile', payload)
        setProfileExists(true)
      }
      showToast('Profile saved! ✅ Next: add your mutual fund holdings in Portfolio →', 'success')
      trackProfileUpdate(Object.keys(payload))
      trackFunnelStep('profile_created', { fields: Object.keys(payload).length })
      bumpSessionEngagement()
    } catch {
      showToast('Failed to save profile', 'error')
    } finally {
      setSaving(false)
    }
  }

  function addGoalTemplate(type) {
    const templates = {
      retirement: { goal_type: 'retirement', target_amount: '20000000', timeline_years: '25', description: 'Retirement corpus' },
      emergency: { goal_type: 'emergency_fund', target_amount: '500000', timeline_years: '1', description: 'Emergency fund' },
      tax: { goal_type: 'tax_saving', target_amount: '150000', timeline_years: '3', description: 'ELSS tax saving' },
    }
    setNewGoal({ ...emptyGoal, ...templates[type] })
    setShowGoalForm(true)
  }

  async function handleAddGoal(e) {
    e.preventDefault()
    setAddingGoal(true)
    try {
      const payload = {
        goal_type: newGoal.goal_type,
        target_amount: Number(newGoal.target_amount),
        timeline_years: Number(newGoal.timeline_years),
        description: newGoal.description || undefined,
      }
      const res = await api.post('/user/goals', payload)
      setGoals((prev) => [...prev, res.data])
      setNewGoal({ ...emptyGoal })
      setShowGoalForm(false)
      showToast('Goal added!')
    } catch {
      showToast('Failed to add goal', 'error')
    } finally {
      setAddingGoal(false)
    }
  }

  async function handleDeleteGoal(goalId) {
    try {
      await api.delete(`/user/goals/${goalId}`)
      setGoals((prev) => prev.filter((g) => g.id !== goalId))
      showToast('Goal removed')
    } catch {
      showToast('Failed to delete goal', 'error')
    }
  }

  async function handleSaveNotifications(e) {
    e.preventDefault()
    const form = e.currentTarget
    const preferences = {
      weekly_digest: Boolean(form.elements.namedItem('weekly_digest')?.checked),
      nav_alerts: Boolean(form.elements.namedItem('nav_alerts')?.checked),
    }
    setNotificationSaving(true)
    try {
      const res = await api.put('/user/notification-preferences', preferences)
      setNotifications((current) => ({ ...current, ...res.data }))
      showToast('Email reminder preferences saved')
      trackProfileUpdate(['email_reminders'])
      bumpSessionEngagement()
    } catch (err) {
      showToast(
        err.response?.data?.detail || 'Failed to save email reminders',
        'error',
      )
    } finally {
      setNotificationSaving(false)
    }
  }

  async function handleDownloadData() {
    setExporting(true)
    try {
      const res = await api.get('/user/export')
      const blob = new Blob([JSON.stringify(res.data, null, 2)], { type: 'application/json' })
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = `mutual-fund-assessor-my-data-${new Date().toISOString().slice(0, 10)}.json`
      document.body.appendChild(a)
      a.click()
      a.remove()
      URL.revokeObjectURL(url)
      showToast('Your data has been downloaded')
    } catch (err) {
      showToast(err.response?.data?.detail || 'Could not export your data', 'error')
    } finally {
      setExporting(false)
    }
  }

  async function handleDeleteAccount() {
    const confirmed = window.confirm(
      'This permanently deletes your account and ALL your data — profile, goals, holdings, transactions, and history. This cannot be undone. Continue?',
    )
    if (!confirmed) return
    setDeleting(true)
    try {
      // 1. Erase server-side data while still authenticated as this principal.
      await api.delete('/user/account')
      // 2. Remove the Firebase auth account for signed-in users.
      if (user) {
        try {
          await firebaseDeleteAccount()
        } catch (fbErr) {
          if (fbErr?.code === 'auth/requires-recent-login') {
            showToast('Your data was deleted. Please sign in again to fully remove your login.', 'error')
          }
        }
      }
      // 3. Clear the local session and return home.
      await logout()
      showToast('Your account and data have been deleted')
      window.location.assign('/')
    } catch (err) {
      showToast(err.response?.data?.detail || 'Could not delete your account', 'error')
      setDeleting(false)
    }
  }

  const selectedGoalType = GOAL_TYPES.find((g) => g.value === newGoal.goal_type)

  if (loading) {
    return (
      <div className="mx-auto max-w-3xl space-y-6 p-4 animate-pulse">
        <SEO path="/profile" />
        <span className="sr-only">Loading profile…</span>
        {/* Skeleton header */}
        <div className="rounded-2xl px-6 py-5" style={{ background: 'linear-gradient(135deg, rgba(79,70,229,0.15) 0%, rgba(168,85,247,0.1) 100%)' }}>
          <div className="skeleton h-7 w-48 mb-2" />
          <div className="skeleton h-3 w-64" />
        </div>
        {/* Skeleton form fields */}
        <div className="rounded-xl border p-6 space-y-5" style={{ borderColor: 'var(--border-primary)', backgroundColor: 'var(--card-bg)' }}>
          {[...Array(4)].map((_, i) => (
            <div key={i}>
              <div className="skeleton h-3 w-32 mb-2" />
              <div className="skeleton h-10 w-full rounded-lg" />
            </div>
          ))}
        </div>
        {/* Skeleton goals */}
        <div className="rounded-xl border p-6" style={{ borderColor: 'var(--border-primary)', backgroundColor: 'var(--card-bg)' }}>
          <div className="skeleton h-5 w-36 mb-4" />
          <div className="space-y-3">
            {[...Array(2)].map((_, i) => (
              <div key={i} className="flex items-center gap-3">
                <div className="skeleton h-8 w-8 rounded-full" />
                <div className="skeleton h-4 w-48" />
              </div>
            ))}
          </div>
        </div>
      </div>
    )
  }

  return (
    <div className="mx-auto max-w-3xl space-y-10">
      <SEO path="/profile" />
      {/* Toast handled by global ToastContext */}

      {/* Page Header */}
      <div className="rounded-2xl px-6 py-5 shadow-lg relative" style={{ background: 'linear-gradient(135deg, #059669 0%, #0d9488 50%, #0891b2 100%)' }}>
        <div className="absolute inset-0 opacity-10">
          <div className="absolute -top-8 -right-8 w-36 h-36 rounded-full bg-white/20" />
        </div>
        <div className="relative">
          <h1 className="text-3xl font-extrabold text-white tracking-tight">👤 Investor Profile</h1>
          <p className="mt-1 text-white/80 text-sm font-medium">
            Manage your investor profile, risk preferences, and financial goals.
          </p>
        </div>
      </div>

      {/* ── Profile Form ── */}
      <form
        onSubmit={handleSaveProfile}
        className="space-y-8 rounded-2xl border p-4 sm:p-6 shadow-sm"
        style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}
      >
        <h2 className="text-lg font-semibold" style={{ color: 'var(--text-secondary)' }}>Investor Details</h2>

        {/* Monthly Salary */}
        <div>
          <label className="mb-1 flex items-center gap-2 text-sm font-medium" style={{ color: 'var(--text-secondary)' }}>
            Monthly Salary (₹)
            <Tooltip text="Your monthly in-hand salary after tax deductions" />
          </label>
          <input
            type="number"
            step="0.01"
            min="0"
            required
            placeholder="e.g., 80000"
            value={profile.monthly_salary}
            onChange={(e) => setProfile((p) => ({ ...p, monthly_salary: e.target.value }))}
            className="w-full rounded-lg border px-4 py-2.5 shadow-sm focus:border-indigo-400 focus:ring-2 focus:ring-indigo-200 focus:outline-none"
            style={{ color: 'var(--text-primary)', backgroundColor: 'var(--page-bg)', borderColor: 'var(--border-primary)' }}
          />
          <p className="mt-1 text-xs" style={{ color: 'var(--text-secondary)' }}>
            💡 Average software engineer salary in India is ₹8-15 Lakh/year. Enter your monthly in-hand salary.
          </p>
        </div>

        {/* Monthly SIP */}
        <div>
          <label className="mb-1 flex items-center gap-2 text-sm font-medium" style={{ color: 'var(--text-secondary)' }}>
            Monthly SIP Commitment (₹)
            <Tooltip text="Total amount you can invest monthly via SIP (Systematic Investment Plan). Start small — even ₹500/month grows over time!" />
          </label>
          <input
            type="number"
            step="0.01"
            min="0"
            required
            placeholder="e.g., 10000"
            value={profile.monthly_commitment}
            onChange={(e) => setProfile((p) => ({ ...p, monthly_commitment: e.target.value }))}
            className="w-full rounded-lg border px-4 py-2.5 shadow-sm focus:border-indigo-400 focus:ring-2 focus:ring-indigo-200 focus:outline-none"
            style={{ color: 'var(--text-primary)', backgroundColor: 'var(--page-bg)', borderColor: 'var(--border-primary)' }}
          />
          <p className="mt-1 text-xs" style={{ color: 'var(--text-secondary)' }}>
            Total amount you can invest monthly via SIP
          </p>
          {profile.monthly_salary && Number(profile.monthly_salary) > 0 && (
            <p className="mt-1 text-xs text-indigo-400">
              💡 Experts recommend investing 10-30% of salary → ₹{Math.round(Number(profile.monthly_salary) * 0.1).toLocaleString('en-IN')} – ₹{Math.round(Number(profile.monthly_salary) * 0.3).toLocaleString('en-IN')}/month
            </p>
          )}
        </div>

        {/* Risk Tolerance */}
        <div>
          <label className="mb-3 flex items-center gap-2 text-sm font-medium" style={{ color: 'var(--text-secondary)' }}>
            Risk Tolerance
            <Tooltip text="How much market fluctuation you're comfortable with. This decides the mix of equity vs debt funds recommended to you." />
          </label>
          <div className="grid gap-4 sm:grid-cols-3">
            {RISK_OPTIONS.map((opt) => {
              const selected = profile.risk_tolerance === opt.value
              return (
                <button
                  key={opt.value}
                  type="button"
                  onClick={() => setProfile((p) => ({ ...p, risk_tolerance: opt.value }))}
                  aria-pressed={selected}
                  aria-label={`${opt.label} risk tolerance`}
                  className={`cursor-pointer rounded-xl border-2 p-4 text-left transition ${
                    selected ? `ring-2 ${opt.selectedRing} border-transparent` : 'opacity-70'
                  }`}
                  style={opt.colorStyle}
                >
                  <div className="mb-1 text-xl">{opt.icon}</div>
                  <div className="text-sm font-semibold">{opt.label}</div>
                  <p className="mt-1 text-xs leading-relaxed" style={{ color: 'var(--text-secondary)' }}>{opt.description}</p>
                </button>
              )
            })}
          </div>
          <p className="mt-3 text-xs" style={{ color: 'var(--text-secondary)' }}>
            💡 Not sure? Most first-time investors start with <strong>Moderate</strong>. You can always change this later as you learn more.
          </p>
        </div>

        {/* Tax Regime */}
        <div>
          <label className="mb-3 flex items-center gap-2 text-sm font-medium" style={{ color: 'var(--text-secondary)' }}>
            Income Tax Regime
            <Tooltip text="India has two tax regimes. OLD regime lets you claim deductions (80C, 80D, HRA) — ELSS funds give tax benefit here. NEW regime has lower tax rates but NO deductions — ELSS locks your money for 3 years with zero benefit." />
          </label>
          <div className="grid gap-4 sm:grid-cols-2">
            {[
              { value: 'old', label: 'Old Regime', icon: '📋', description: 'Claim deductions under 80C, 80D, HRA etc. ELSS funds save tax up to ₹46,800/year.', color: 'border-amber-200', selectedRing: 'ring-amber-400' },
              { value: 'new', label: 'New Regime', icon: '✨', description: 'Lower tax rates, simpler filing. No deductions allowed — ELSS has 3-year lock-in with ZERO benefit.', color: 'border-indigo-200', selectedRing: 'ring-indigo-400' },
            ].map((opt) => {
              const selected = profile.tax_regime === opt.value
              return (
                <button
                  key={opt.value}
                  type="button"
                  onClick={() => setProfile((p) => ({ ...p, tax_regime: opt.value }))}
                  aria-pressed={selected}
                  className={`cursor-pointer rounded-xl border-2 p-4 text-left transition ${opt.color} ${
                    selected ? `ring-2 ${opt.selectedRing} border-transparent` : 'opacity-70'
                  }`}
                  style={{ backgroundColor: 'var(--card-bg)' }}
                >
                  <div className="mb-1 text-xl">{opt.icon}</div>
                  <div className="text-sm font-semibold" style={{ color: 'var(--text-primary)' }}>{opt.label}</div>
                  <p className="mt-1 text-xs leading-relaxed" style={{ color: 'var(--text-secondary)' }}>{opt.description}</p>
                </button>
              )
            })}
          </div>
          <p className="mt-3 text-xs" style={{ color: 'var(--text-secondary)' }}>
            💡 Not sure? Check your latest ITR or ask your CA. If you filed with standard deduction only (no 80C/HRA claims), you're likely on <strong>New Regime</strong>.
          </p>
        </div>

        <button
          type="submit"
          disabled={saving}
          className="w-full cursor-pointer rounded-lg bg-indigo-600 px-6 py-2.5 text-sm font-semibold text-white shadow hover:bg-indigo-700 disabled:opacity-50"
        >
          {saving ? 'Saving…' : profileExists ? 'Update Profile' : 'Create Profile'}
        </button>
      </form>

      <form
        onSubmit={handleSaveNotifications}
        className="space-y-4 rounded-2xl border p-4 sm:p-6 shadow-sm"
        style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}
      >
        <div>
          <h2 className="text-lg font-semibold" style={{ color: 'var(--text-secondary)' }}>Email reminders</h2>
          <p className="mt-1 text-sm" style={{ color: 'var(--text-secondary)' }}>
            Get useful portfolio updates without daily promotional messages.
          </p>
        </div>

        {notifications.email_available ? (
          <p className="rounded-lg px-3 py-2 text-sm" style={{ backgroundColor: 'rgba(16,185,129,0.1)', color: '#047857' }}>
            Updates will be sent to {notifications.email}.
          </p>
        ) : (
          <p className="rounded-lg px-3 py-2 text-sm" style={{ backgroundColor: 'rgba(245,158,11,0.1)', color: '#92400e' }}>
            Sign in with Google to enable email reminders.
          </p>
        )}

        {!notifications.delivery_available && notifications.email_available && (
          <p className="text-sm text-amber-600">Email delivery is temporarily unavailable. You can still save preferences; reminders will resume when delivery is restored.</p>
        )}

        <label className="flex items-start gap-3 rounded-xl border p-3" style={{ borderColor: 'var(--border-primary)' }}>
          <input
            type="checkbox"
            name="weekly_digest"
            checked={notifications.weekly_digest}
            disabled={!notifications.email_available}
            onChange={(e) => setNotifications((current) => ({ ...current, weekly_digest: e.target.checked }))}
            className="mt-1 h-4 w-4 accent-indigo-600"
          />
          <span>
            <span className="block text-sm font-semibold" style={{ color: 'var(--text-primary)' }}>Weekly portfolio digest</span>
            <span className="block text-xs" style={{ color: 'var(--text-secondary)' }}>Portfolio value, weekly movement, fund count, and triggered watchlist alerts.</span>
          </span>
        </label>

        <label className="flex items-start gap-3 rounded-xl border p-3" style={{ borderColor: 'var(--border-primary)' }}>
          <input
            type="checkbox"
            name="nav_alerts"
            checked={notifications.nav_alerts}
            disabled={!notifications.email_available}
            onChange={(e) => setNotifications((current) => ({ ...current, nav_alerts: e.target.checked }))}
            className="mt-1 h-4 w-4 accent-indigo-600"
          />
          <span>
            <span className="block text-sm font-semibold" style={{ color: 'var(--text-primary)' }}>Watchlist target alerts</span>
            <span className="block text-xs" style={{ color: 'var(--text-secondary)' }}>Email only when a NAV target you explicitly set is crossed.</span>
          </span>
        </label>

        <button
          type="submit"
          disabled={notificationSaving || !notifications.email_available}
          className="rounded-lg bg-indigo-600 px-5 py-2.5 text-sm font-semibold text-white shadow hover:bg-indigo-700 disabled:cursor-not-allowed disabled:opacity-50"
        >
          {notificationSaving ? 'Saving…' : 'Save email reminders'}
        </button>
      </form>

      {/* ── Goals Manager ── */}
      <section className="space-y-6 rounded-2xl border p-4 sm:p-6 shadow-sm" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
        <div className="flex items-center justify-between">
          <h2 className="text-lg font-semibold" style={{ color: 'var(--text-secondary)' }}>
            Financial Goals
            <Tooltip
              text="Define your financial goals so we can recommend the right mutual funds for each timeline and target."
              position="right"
            />
          </h2>
          <button
            type="button"
            onClick={() => setShowGoalForm((v) => !v)}
            className="cursor-pointer rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white shadow hover:bg-indigo-700"
          >
            {showGoalForm ? 'Cancel' : '+ Add Goal'}
          </button>
        </div>

        {/* Quick Goal Templates */}
        <div className="flex flex-wrap gap-2 mt-2">
          <button type="button" onClick={() => addGoalTemplate('retirement')} className="text-xs rounded-full px-3 py-1 cursor-pointer border transition-colors" style={{ borderColor: 'var(--border-primary)', color: 'var(--text-secondary)' }}>
            🏖️ Quick: Retirement (₹2Cr, 25yr)
          </button>
          <button type="button" onClick={() => addGoalTemplate('emergency')} className="text-xs rounded-full px-3 py-1 cursor-pointer border transition-colors" style={{ borderColor: 'var(--border-primary)', color: 'var(--text-secondary)' }}>
            🆘 Quick: Emergency Fund (₹5L, 1yr)
          </button>
          <button type="button" onClick={() => addGoalTemplate('tax')} className="text-xs rounded-full px-3 py-1 cursor-pointer border transition-colors" style={{ borderColor: 'var(--border-primary)', color: 'var(--text-secondary)' }}>
            📋 Quick: Tax Saving (₹1.5L, 3yr)
          </button>
        </div>

        {/* Add Goal Form */}
        {showGoalForm && (
          <form
            onSubmit={handleAddGoal}
            className="space-y-5 rounded-xl border p-5"
            style={{ borderColor: 'rgba(99,102,241,0.25)', backgroundColor: 'var(--page-bg)' }}
          >
            {/* Goal Type */}
            <div>
              <label className="mb-1 flex items-center gap-2 text-sm font-medium" style={{ color: 'var(--text-secondary)' }}>
                Goal Type
                <Tooltip text="Select the financial goal you want to plan for. Each goal type gets tailored fund recommendations." />
              </label>
              <select
                required
                value={newGoal.goal_type}
                onChange={(e) => setNewGoal((g) => ({ ...g, goal_type: e.target.value }))}
                className="w-full rounded-lg border px-4 py-2.5 shadow-sm focus:border-indigo-400 focus:ring-2 focus:ring-indigo-200 focus:outline-none"
                style={{ color: 'var(--text-primary)', backgroundColor: 'var(--card-bg)' }}
              >
                <option value="">Select a goal…</option>
                {GOAL_TYPES.map((gt) => (
                  <option key={gt.value} value={gt.value}>
                    {gt.icon} {gt.label}
                  </option>
                ))}
              </select>
              {selectedGoalType && (
                <p className="mt-1 text-xs text-indigo-500">{selectedGoalType.example}</p>
              )}
            </div>

            {/* Target Amount */}
            <div>
              <label className="mb-1 flex items-center gap-2 text-sm font-medium" style={{ color: 'var(--text-secondary)' }}>
                Target Amount (₹)
                <Tooltip text="The total amount you want to accumulate for this goal." />
              </label>
              <input
                type="number"
                step="0.01"
                min="1"
                required
                placeholder="e.g., 50,00,000 (₹50 Lakh)"
                value={newGoal.target_amount}
                onChange={(e) => setNewGoal((g) => ({ ...g, target_amount: e.target.value }))}
                className="w-full rounded-lg border px-4 py-2.5 shadow-sm focus:border-indigo-400 focus:ring-2 focus:ring-indigo-200 focus:outline-none"
            style={{ color: 'var(--text-primary)', backgroundColor: 'var(--page-bg)', borderColor: 'var(--border-primary)' }}
              />
            </div>

            {/* Timeline */}
            <div>
              <label className="mb-1 flex items-center gap-2 text-sm font-medium" style={{ color: 'var(--text-secondary)' }}>
                Timeline (years)
                <Tooltip text="Number of years you have to reach this goal. Longer timelines allow more aggressive strategies." />
              </label>
              <input
                type="number"
                min="1"
                max="50"
                required
                placeholder="e.g., 10"
                value={newGoal.timeline_years}
                onChange={(e) => setNewGoal((g) => ({ ...g, timeline_years: e.target.value }))}
                className="w-full rounded-lg border px-4 py-2.5 shadow-sm focus:border-indigo-400 focus:ring-2 focus:ring-indigo-200 focus:outline-none"
            style={{ color: 'var(--text-primary)', backgroundColor: 'var(--page-bg)', borderColor: 'var(--border-primary)' }}
              />
            </div>

            {/* Description */}
            <div>
              <label className="mb-1 flex items-center gap-2 text-sm font-medium" style={{ color: 'var(--text-secondary)' }}>
                Description (optional)
                <Tooltip text="Add any notes about this goal for your own reference." />
              </label>
              <input
                type="text"
                placeholder="e.g., Saving for a 3BHK flat in Bangalore"
                value={newGoal.description}
                onChange={(e) => setNewGoal((g) => ({ ...g, description: e.target.value }))}
                className="w-full rounded-lg border px-4 py-2.5 shadow-sm focus:border-indigo-400 focus:ring-2 focus:ring-indigo-200 focus:outline-none"
            style={{ color: 'var(--text-primary)', backgroundColor: 'var(--page-bg)', borderColor: 'var(--border-primary)' }}
              />
            </div>

            <button
              type="submit"
              disabled={addingGoal}
              className="w-full cursor-pointer rounded-lg bg-green-600 px-6 py-2.5 text-sm font-semibold text-white shadow hover:bg-green-700 disabled:opacity-50"
            >
              {addingGoal ? 'Adding…' : 'Save Goal'}
            </button>
          </form>
        )}

        {/* Goals List */}
        {goals.length === 0 ? (
          <p className="py-8 text-center text-sm" style={{ color: 'var(--text-secondary)' }}>
            No goals yet. Click <span className="font-medium text-indigo-500">+ Add Goal</span> to
            get started.
          </p>
        ) : (
          <div className="grid gap-4 sm:grid-cols-2">
            {goals.map((goal) => {
              const meta = GOAL_TYPES.find((g) => g.value === goal.goal_type) ?? {
                icon: '🎯',
                label: goal.goal_type,
              }
              return (
                <div
                  key={goal.id}
                  className="relative rounded-xl border p-4 shadow-sm"
                  style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}
                >
                  <button
                    type="button"
                    onClick={() => handleDeleteGoal(goal.id)}
                    title="Delete goal"
                    aria-label={`Delete ${meta.label} goal`}
                    className="absolute right-3 top-3 cursor-pointer hover:text-red-500"
                    style={{ color: 'var(--text-secondary)' }}
                  >
                    ✕
                  </button>
                  <div className="mb-2 text-2xl">{meta.icon}</div>
                  <h3 className="text-base font-semibold" style={{ color: 'var(--text-secondary)' }}>{meta.label}</h3>
                  <p className="mt-1 text-lg font-bold" style={{ color: 'var(--text-primary)' }}>
                    ₹{Number(goal.target_amount).toLocaleString('en-IN')}
                  </p>
                  <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>
                    Timeline: {goal.timeline_years} year{goal.timeline_years !== 1 ? 's' : ''}
                  </p>
                  {goal.description && (
                    <p className="mt-2 text-xs italic" style={{ color: 'var(--text-secondary)' }}>{goal.description}</p>
                  )}

                  {/* Fund Mapping */}
                  <details className="mt-3 rounded-lg border px-3 py-2" style={{ borderColor: 'var(--border-primary)', backgroundColor: 'var(--page-bg)' }}>
                    <summary className="text-xs font-semibold cursor-pointer" style={{ color: 'var(--text-secondary)' }}>
                      🔗 Link Funds to Goal
                    </summary>
                    <div className="mt-2 space-y-1.5">
                      {holdings.length === 0 ? (
                        <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>Add holdings in Portfolio first to link funds to goals.</p>
                      ) : holdings.map(h => {
                        const mapped = (goal.mapped_funds || []).find(m => m.holding_id === h.id)
                        return (
                          <label key={h.id} className="flex items-center gap-2 text-xs cursor-pointer rounded px-2 py-1.5" style={{ color: 'var(--text-primary)' }}>
                            <input type="checkbox" checked={!!mapped}
                              onChange={async (e) => {
                                try {
                                  if (e.target.checked) {
                                    await api.post(`/user/goals/${goal.id}/funds`, { holding_id: h.id, allocation_pct: 100 })
                                  } else {
                                    await api.delete(`/user/goals/${goal.id}/funds/${h.id}`)
                                  }
                                  // Refresh goals
                                  const res = await api.get('/user/profile')
                                  setGoals(res.data.goals ?? [])
                                } catch {
                                  showToast('Failed to update goal allocation', 'error')
                                }
                              }}
                              className="rounded border"
                            />
                            <span className="truncate flex-1">{h.scheme_name || h.scheme_code}</span>
                            {mapped && <span className="text-green-600 shrink-0">✓</span>}
                          </label>
                        )
                      })}
                    </div>
                  </details>
                </div>
              )
            })}
          </div>
        )}
      </section>

      {/* ── Privacy & your data (DPDP) ── */}
      <section className="space-y-4 rounded-2xl border p-4 sm:p-6 shadow-sm" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
        <div>
          <h2 className="text-lg font-semibold" style={{ color: 'var(--text-secondary)' }}>Privacy &amp; your data</h2>
          <p className="mt-1 text-sm" style={{ color: 'var(--text-secondary)' }}>
            You control the data you give us. Download a copy any time, or permanently delete your account and all
            associated data. See our <Link to="/privacy" className="text-indigo-500 hover:underline">Privacy Policy</Link>.
          </p>
        </div>

        <div className="flex flex-col gap-3 sm:flex-row">
          <button
            type="button"
            onClick={handleDownloadData}
            disabled={exporting}
            className="flex-1 rounded-lg border px-5 py-2.5 text-sm font-semibold transition-colors hover:opacity-80 disabled:cursor-not-allowed disabled:opacity-50"
            style={{ borderColor: 'var(--border-primary)', color: 'var(--text-primary)' }}
          >
            {exporting ? 'Preparing…' : '⬇ Download my data'}
          </button>
          <button
            type="button"
            onClick={handleDeleteAccount}
            disabled={deleting}
            className="flex-1 rounded-lg border border-red-300 px-5 py-2.5 text-sm font-semibold text-red-600 transition-colors hover:bg-red-50 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {deleting ? 'Deleting…' : '🗑 Delete my account'}
          </button>
        </div>

        <p className="text-xs" style={{ color: 'var(--text-tertiary)' }}>
          Questions or a privacy request? Contact our Grievance Officer at{' '}
          <a href={`mailto:${CONTACT_EMAIL}`} className="text-indigo-500 hover:underline">{CONTACT_EMAIL}</a>.
        </p>
      </section>
    </div>
  )
}
