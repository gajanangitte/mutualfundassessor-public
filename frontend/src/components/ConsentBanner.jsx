import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  initConsent,
  grantConsent,
  denyConsent,
  hasConsentDecision,
  CONSENT_EVENT,
  OPEN_CONSENT_EVENT,
} from '../lib/consent'

// DPDP-compliant cookie/analytics consent banner.
//
// - Restores analytics for returning consented visitors on boot (initConsent).
// - Shows an Accept / Decline choice only when no decision has been recorded.
// - Analytics (GA4) stays fully unloaded until the visitor clicks Accept.
// - Declining is as easy as accepting (equal-prominence buttons) per DPDP.
// - Can be re-opened from the footer to change or withdraw consent.
export default function ConsentBanner() {
  const [visible, setVisible] = useState(false)

  useEffect(() => {
    // Restore prior consent (loads GA only if previously granted).
    initConsent()
    // Ask only if the visitor has never made a choice.
    if (!hasConsentDecision()) setVisible(true)

    const reopen = () => setVisible(true)
    const onChange = () => {
      if (hasConsentDecision()) setVisible(false)
    }
    window.addEventListener(OPEN_CONSENT_EVENT, reopen)
    window.addEventListener(CONSENT_EVENT, onChange)
    return () => {
      window.removeEventListener(OPEN_CONSENT_EVENT, reopen)
      window.removeEventListener(CONSENT_EVENT, onChange)
    }
  }, [])

  if (!visible) return null

  const accept = () => {
    grantConsent()
    setVisible(false)
  }
  const decline = () => {
    denyConsent()
    setVisible(false)
  }

  return (
    <div
      role="dialog"
      aria-live="polite"
      aria-label="Cookie and analytics consent"
      className="fixed inset-x-0 bottom-0 z-[9999] px-3 pb-3 sm:px-4 sm:pb-4"
    >
      <div
        className="mx-auto flex max-w-3xl flex-col gap-3 rounded-2xl border p-4 shadow-2xl sm:flex-row sm:items-center sm:gap-4 sm:p-5"
        style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}
      >
        <div className="flex-1 text-sm leading-relaxed" style={{ color: 'var(--text-secondary)' }}>
          <span className="mr-1.5 font-semibold" style={{ color: 'var(--text-primary)' }}>
            We value your privacy.
          </span>
          We use essential cookies to run this site, and analytics cookies only
          if you allow them, to understand usage and improve the tool. No
          analytics run until you choose. See our{' '}
          <Link to="/privacy" className="font-medium text-indigo-500 hover:underline" onClick={() => setVisible(false)}>
            Privacy Policy
          </Link>
          .
        </div>
        <div className="flex shrink-0 gap-2.5">
          <button
            type="button"
            onClick={decline}
            className="flex-1 rounded-xl border px-4 py-2.5 text-sm font-semibold transition-colors hover:opacity-80 sm:flex-none"
            style={{ borderColor: 'var(--border-primary)', color: 'var(--text-secondary)' }}
          >
            Decline
          </button>
          <button
            type="button"
            onClick={accept}
            className="flex-1 rounded-xl px-4 py-2.5 text-sm font-semibold text-white shadow transition-colors hover:bg-indigo-700 sm:flex-none"
            style={{ backgroundColor: '#4f46e5' }}
          >
            Accept
          </button>
        </div>
      </div>
    </div>
  )
}
