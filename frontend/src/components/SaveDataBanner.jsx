import { useContext, useState } from 'react'
import { AuthContext } from '../lib/AuthContext'

/**
 * Nudges anonymous (guest) users to sign in with Google so their stored data
 * (portfolio, watchlist) survives a browser/cookie clear or device switch.
 * Renders only for guests when `show` is true and Firebase auth is configured.
 */
export default function SaveDataBanner({ show = true, message }) {
  const auth = useContext(AuthContext)
  const [dismissed, setDismissed] = useState(
    () => sessionStorage.getItem('dismiss_save_banner') === '1'
  )
  const [busy, setBusy] = useState(false)

  // No provider (e.g. isolated tests) → render nothing.
  if (!auth) return null
  const { isGuest, loginWithProvider, isFirebaseConfigured } = auth

  if (!show || !isGuest || !isFirebaseConfigured || dismissed) return null

  const handleSignIn = async () => {
    setBusy(true)
    try {
      await loginWithProvider('google')
    } catch {
      /* error is surfaced via AuthContext */
    } finally {
      setBusy(false)
    }
  }

  return (
    <div
      className="rounded-xl border px-4 py-3 flex flex-wrap items-center justify-between gap-3"
      style={{ backgroundColor: 'rgba(245,158,11,0.10)', borderColor: 'rgba(245,158,11,0.35)' }}
      role="status"
    >
      <div className="flex items-start gap-2">
        <span className="text-lg" aria-hidden="true">🔒</span>
        <div>
          <p className="text-sm font-semibold" style={{ color: 'var(--text-primary)' }}>
            Save your data
          </p>
          <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>
            {message ||
              "You're browsing as a guest. Sign in with Google so your holdings aren't lost if you clear your browser or switch devices."}
          </p>
        </div>
      </div>
      <div className="flex items-center gap-2 shrink-0">
        <button
          type="button"
          onClick={handleSignIn}
          disabled={busy}
          className="cursor-pointer rounded-lg px-3 py-1.5 text-xs font-bold text-white shadow-sm transition-all disabled:opacity-60"
          style={{ backgroundColor: '#4f46e5' }}
        >
          {busy ? 'Signing in…' : 'Sign in with Google'}
        </button>
        <button
          type="button"
          onClick={() => {
            setDismissed(true)
            sessionStorage.setItem('dismiss_save_banner', '1')
          }}
          className="cursor-pointer text-xs px-2 py-1"
          style={{ color: 'var(--text-secondary)' }}
          aria-label="Dismiss"
        >
          Not now
        </button>
      </div>
    </div>
  )
}
