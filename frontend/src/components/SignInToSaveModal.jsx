import { useContext, useEffect, useState } from 'react'
import { AuthContext } from '../lib/AuthContext'
import { trackFunnelStep, trackLogin, trackFeatureUse } from '../lib/analytics'

/**
 * Contextual one-tap sign-in prompt shown at the "moment of loss" — right after
 * a guest saves their first holding. Protects against silent data loss without
 * gating the funnel. Uses AuthContext defensively so it never breaks isolated
 * renders (e.g. tests without an AuthProvider).
 */
export default function SignInToSaveModal({ open, onClose }) {
  const auth = useContext(AuthContext)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    if (open && auth?.isFirebaseConfigured) {
      trackFunnelStep('signin_prompt_shown', { trigger: 'first_save' })
    }
  }, [open, auth?.isFirebaseConfigured])

  if (!open || !auth || !auth.isFirebaseConfigured) return null

  const handleSignIn = async () => {
    setBusy(true)
    try {
      await auth.loginWithProvider('google')
      trackLogin('google')
      trackFunnelStep('signin_prompt_converted', { trigger: 'first_save' })
      onClose?.()
    } catch {
      /* error surfaced via AuthContext */
    } finally {
      setBusy(false)
    }
  }

  const handleDismiss = () => {
    trackFeatureUse('signin_prompt_dismissed', { trigger: 'first_save' })
    onClose?.()
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4"
      style={{ backgroundColor: 'rgba(0,0,0,0.5)' }}
      onClick={handleDismiss}
      role="dialog"
      aria-modal="true"
    >
      <div
        className="w-full max-w-sm rounded-2xl p-6 shadow-xl"
        style={{ backgroundColor: 'var(--card-bg)' }}
        onClick={(e) => e.stopPropagation()}
      >
        <div className="text-center">
          <div className="text-4xl mb-2" aria-hidden="true">🔒</div>
          <h3 className="text-lg font-bold mb-1" style={{ color: 'var(--text-primary)' }}>
            Keep your portfolio safe
          </h3>
          <p className="text-sm mb-5" style={{ color: 'var(--text-secondary)' }}>
            Your holdings are saved on <b>this device only</b>. Sign in with Google so they
            aren&apos;t lost if you clear your browser or switch devices — it takes one tap.
          </p>
        </div>
        <button
          type="button"
          onClick={handleSignIn}
          disabled={busy}
          className="w-full cursor-pointer rounded-lg px-4 py-2.5 text-sm font-bold text-white shadow-sm transition-all disabled:opacity-60 mb-2"
          style={{ backgroundColor: '#4f46e5' }}
        >
          {busy ? 'Signing in…' : 'Sign in with Google'}
        </button>
        <button
          type="button"
          onClick={handleDismiss}
          className="w-full cursor-pointer rounded-lg px-4 py-2 text-sm font-medium"
          style={{ color: 'var(--text-secondary)' }}
        >
          Maybe later
        </button>
      </div>
    </div>
  )
}
