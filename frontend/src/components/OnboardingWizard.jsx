import { useState, useEffect, useRef, useCallback } from 'react'
import { useNavigate } from 'react-router-dom'
import api from '../lib/api'
import { useToast } from '../lib/ToastContext'
import { trackFunnelStep, trackProfileUpdate } from '../lib/analytics'

const SEEN_KEY = 'onboarding_seen'

const RISK = [
  { value: 'conservative', label: 'Conservative', icon: '🛡️', hint: 'Stable, 6–10%/yr' },
  { value: 'moderate', label: 'Moderate', icon: '⚖️', hint: 'Balanced, 10–15%/yr' },
  { value: 'aggressive', label: 'Aggressive', icon: '🚀', hint: 'Growth, 15%+/yr' },
]

/**
 * First-run onboarding wizard. Shows once for users who don't yet have a
 * profile, capturing the 3 essentials inline (income, monthly budget, risk) and
 * handing off to import/manual/starter — so activation doesn't require hopping
 * between pages. Self-gating: fetches the profile and never shows again once the
 * user has one or has dismissed it.
 */
export default function OnboardingWizard() {
  const navigate = useNavigate()
  const { success: showSuccess, error: showError } = useToast()
  const [open, setOpen] = useState(false)
  const [step, setStep] = useState(1)
  const [saving, setSaving] = useState(false)
  const [form, setForm] = useState({ monthly_salary: '', monthly_commitment: '', risk_tolerance: 'moderate' })
  const dialogRef = useRef(null)

  useEffect(() => {
    if (localStorage.getItem(SEEN_KEY) === '1') return
    let cancelled = false
    // Small delay so the guest ID (fetched async by AuthContext) is likely ready.
    const t = setTimeout(() => {
      api.get('/user/profile')
        .then((r) => {
          if (cancelled) return
          if (r?.data && Number(r.data.monthly_salary) > 0) {
            // Existing user — never show, and remember it.
            localStorage.setItem(SEEN_KEY, '1')
          } else {
            setOpen(true)
            trackFunnelStep('onboarding_shown')
          }
        })
        .catch(() => { if (!cancelled) { setOpen(true); trackFunnelStep('onboarding_shown') } })
    }, 900)
    return () => { cancelled = true; clearTimeout(t) }
  }, [])

  const dismiss = useCallback((reason) => {
    localStorage.setItem(SEEN_KEY, '1')
    setOpen(false)
    trackFunnelStep('onboarding_dismissed', { reason, step })
  }, [step])

  // Escape closes the modal.
  useEffect(() => {
    if (!open) return
    const onKey = (e) => { if (e.key === 'Escape') dismiss('escape') }
    window.addEventListener('keydown', onKey)
    dialogRef.current?.focus()
    return () => window.removeEventListener('keydown', onKey)
  }, [open, dismiss])

  const salaryNum = Number(form.monthly_salary)
  const commitNum = Number(form.monthly_commitment)
  const step1Valid = salaryNum > 0 && commitNum >= 0

  const suggestedSip = salaryNum > 0
    ? `₹${Math.round(salaryNum * 0.1).toLocaleString('en-IN')} – ₹${Math.round(salaryNum * 0.3).toLocaleString('en-IN')}`
    : null

  const saveProfile = async () => {
    if (!step1Valid) return
    setSaving(true)
    try {
      const payload = {
        monthly_salary: salaryNum,
        monthly_commitment: commitNum,
        risk_tolerance: form.risk_tolerance,
        tax_regime: 'new',
      }
      // Upsert: try create, fall back to update if it already exists.
      try {
        await api.post('/user/profile', payload)
      } catch {
        await api.put('/user/profile', payload)
      }
      trackProfileUpdate(['monthly_salary', 'monthly_commitment', 'risk_tolerance'])
      trackFunnelStep('onboarding_profile_saved', { risk: form.risk_tolerance })
      localStorage.setItem(SEEN_KEY, '1')
      showSuccess('Profile saved ✓ — now add your funds')
      setStep(2)
    } catch {
      showError('Could not save — please try again')
    } finally {
      setSaving(false)
    }
  }

  const go = (path, action) => {
    localStorage.setItem(SEEN_KEY, '1')
    trackFunnelStep('onboarding_action', { action })
    setOpen(false)
    navigate(path)
  }

  if (!open) return null

  return (
    <div
      className="fixed inset-0 z-[60] flex items-center justify-center bg-black/50 p-4"
      onClick={() => dismiss('backdrop')}
      role="presentation"
    >
      <div
        ref={dialogRef}
        tabIndex={-1}
        role="dialog"
        aria-modal="true"
        aria-labelledby="onboarding-title"
        onClick={(e) => e.stopPropagation()}
        className="w-full max-w-lg rounded-2xl shadow-2xl outline-none"
        style={{ backgroundColor: 'var(--card-bg)', border: '1px solid var(--border-primary)' }}
      >
        {/* Header */}
        <div className="rounded-t-2xl px-6 py-4 text-white"
          style={{ background: 'linear-gradient(135deg, #4f46e5 0%, #7c3aed 50%, #a855f7 100%)' }}>
          <div className="flex items-center justify-between">
            <h2 id="onboarding-title" className="text-lg font-extrabold">
              {step === 1 ? '👋 Welcome! Let’s set you up' : '🎉 You’re set — add your funds'}
            </h2>
            <button type="button" onClick={() => dismiss('close')} aria-label="Close onboarding"
              className="rounded-full px-2 text-white/80 hover:text-white cursor-pointer text-xl leading-none">×</button>
          </div>
          {/* Progress */}
          <div className="mt-3 flex items-center gap-2" aria-hidden="true">
            <div className={`h-1.5 flex-1 rounded-full ${step >= 1 ? 'bg-white' : 'bg-white/30'}`} />
            <div className={`h-1.5 flex-1 rounded-full ${step >= 2 ? 'bg-white' : 'bg-white/30'}`} />
          </div>
          <p className="mt-2 text-xs text-white/85">Step {step} of 2 · takes ~30 seconds</p>
        </div>

        {step === 1 && (
          <div className="space-y-4 p-6">
            <div>
              <label htmlFor="ob-salary" className="mb-1 block text-sm font-medium" style={{ color: 'var(--text-primary)' }}>
                Monthly income (₹)
              </label>
              <input id="ob-salary" type="number" min="0" inputMode="numeric" placeholder="e.g., 80000"
                value={form.monthly_salary}
                onChange={(e) => setForm((f) => ({ ...f, monthly_salary: e.target.value }))}
                className="w-full rounded-lg border px-4 py-2.5 focus:ring-2 focus:ring-indigo-200 focus:outline-none"
                style={{ color: 'var(--text-primary)', backgroundColor: 'var(--page-bg)', borderColor: 'var(--border-primary)' }} />
              {suggestedSip && (
                <p className="mt-1 text-xs text-indigo-400">💡 Experts suggest investing {suggestedSip}/month</p>
              )}
            </div>

            <div>
              <label htmlFor="ob-commit" className="mb-1 block text-sm font-medium" style={{ color: 'var(--text-primary)' }}>
                Monthly investment budget (₹)
              </label>
              <input id="ob-commit" type="number" min="0" inputMode="numeric" placeholder="e.g., 10000"
                value={form.monthly_commitment}
                onChange={(e) => setForm((f) => ({ ...f, monthly_commitment: e.target.value }))}
                className="w-full rounded-lg border px-4 py-2.5 focus:ring-2 focus:ring-indigo-200 focus:outline-none"
                style={{ color: 'var(--text-primary)', backgroundColor: 'var(--page-bg)', borderColor: 'var(--border-primary)' }} />
            </div>

            <div>
              <span className="mb-1 block text-sm font-medium" style={{ color: 'var(--text-primary)' }}>Risk comfort</span>
              <div className="grid grid-cols-3 gap-2">
                {RISK.map((r) => {
                  const sel = form.risk_tolerance === r.value
                  return (
                    <button key={r.value} type="button"
                      onClick={() => setForm((f) => ({ ...f, risk_tolerance: r.value }))}
                      aria-pressed={sel}
                      className={`rounded-xl border-2 p-2.5 text-center transition cursor-pointer ${sel ? 'ring-2 ring-indigo-400' : ''}`}
                      style={{ borderColor: sel ? 'var(--accent)' : 'var(--border-primary)', backgroundColor: 'var(--page-bg)' }}>
                      <div className="text-lg">{r.icon}</div>
                      <div className="text-xs font-semibold" style={{ color: 'var(--text-primary)' }}>{r.label}</div>
                      <div className="text-[10px]" style={{ color: 'var(--text-secondary)' }}>{r.hint}</div>
                    </button>
                  )
                })}
              </div>
            </div>

            <div className="flex items-center justify-between pt-1">
              <button type="button" onClick={() => dismiss('skip')}
                className="text-sm cursor-pointer" style={{ color: 'var(--text-secondary)' }}>
                Skip for now
              </button>
              <button type="button" onClick={saveProfile} disabled={!step1Valid || saving}
                className="rounded-lg px-5 py-2.5 text-sm font-bold text-white shadow-sm disabled:opacity-50 cursor-pointer"
                style={{ backgroundColor: '#4f46e5' }}>
                {saving ? 'Saving…' : 'Continue →'}
              </button>
            </div>
          </div>
        )}

        {step === 2 && (
          <div className="space-y-3 p-6">
            <p className="text-sm" style={{ color: 'var(--text-secondary)' }}>
              Bring in your holdings to unlock scores, risk analysis and AI insights.
            </p>
            <button type="button" onClick={() => go('/portfolio?import=1', 'import')}
              className="flex w-full items-center gap-3 rounded-xl border-2 p-3 text-left transition hover:shadow-sm cursor-pointer"
              style={{ borderColor: 'var(--accent)', backgroundColor: 'var(--page-bg)' }}>
              <span className="text-xl">📥</span>
              <span className="min-w-0 flex-1">
                <span className="block text-sm font-bold" style={{ color: 'var(--text-primary)' }}>Import from a statement</span>
                <span className="block text-xs" style={{ color: 'var(--text-secondary)' }}>Groww · Zerodha · CAMS/CAS · Excel · CSV — auto-detected</span>
              </span>
              <span aria-hidden="true" style={{ color: 'var(--accent)' }}>→</span>
            </button>

            <button type="button" onClick={() => go('/portfolio', 'manual')}
              className="flex w-full items-center gap-3 rounded-xl border-2 p-3 text-left transition hover:shadow-sm cursor-pointer"
              style={{ borderColor: 'var(--border-primary)', backgroundColor: 'var(--page-bg)' }}>
              <span className="text-xl">✍️</span>
              <span className="min-w-0 flex-1">
                <span className="block text-sm font-bold" style={{ color: 'var(--text-primary)' }}>Add a fund manually</span>
                <span className="block text-xs" style={{ color: 'var(--text-secondary)' }}>Search and enter units &amp; amount</span>
              </span>
              <span aria-hidden="true" style={{ color: 'var(--text-secondary)' }}>→</span>
            </button>

            <button type="button" onClick={() => go('/suggestions', 'starter')}
              className="flex w-full items-center gap-3 rounded-xl border-2 p-3 text-left transition hover:shadow-sm cursor-pointer"
              style={{ borderColor: 'var(--border-primary)', backgroundColor: 'var(--page-bg)' }}>
              <span className="text-xl">🎯</span>
              <span className="min-w-0 flex-1">
                <span className="block text-sm font-bold" style={{ color: 'var(--text-primary)' }}>I’m new — suggest a starter portfolio</span>
                <span className="block text-xs" style={{ color: 'var(--text-secondary)' }}>Get a ready-made plan for your budget &amp; risk</span>
              </span>
              <span aria-hidden="true" style={{ color: 'var(--text-secondary)' }}>→</span>
            </button>

            <div className="pt-1 text-center">
              <button type="button" onClick={() => dismiss('done_later')}
                className="text-sm cursor-pointer" style={{ color: 'var(--text-secondary)' }}>
                I’ll do this later
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  )
}
