// DPDP / GDPR-style consent management for analytics cookies.
//
// The GA4 tag in index.html now starts with Google Consent Mode v2 set to
// "denied" for analytics/ad storage. This module is the single place that
// records the visitor's choice, updates Consent Mode, and (only on grant)
// injects the gtag.js script so that NO analytics network calls happen until
// the visitor has given free, specific, informed, affirmative consent — and
// lets them withdraw it just as easily.

const CONSENT_KEY = 'dpdp_consent_v1'
const GA_ID = 'G-9GV6ZM3WPV'

export const CONSENT_EVENT = 'dpdp-consent-changed'
export const OPEN_CONSENT_EVENT = 'dpdp-open-consent'

// 'granted' | 'denied' | null (no choice yet)
export function getStoredConsent() {
  try {
    return localStorage.getItem(CONSENT_KEY)
  } catch {
    return null
  }
}

export function hasAnalyticsConsent() {
  return getStoredConsent() === 'granted'
}

export function hasConsentDecision() {
  const v = getStoredConsent()
  return v === 'granted' || v === 'denied'
}

function updateGtagConsent(granted) {
  if (typeof window === 'undefined' || typeof window.gtag !== 'function') return
  window.gtag('consent', 'update', {
    analytics_storage: granted ? 'granted' : 'denied',
    ad_storage: 'denied',
    ad_user_data: 'denied',
    ad_personalization: 'denied',
  })
}

// Injects the GA4 tag exactly once, and only after consent is granted.
function loadGoogleAnalytics() {
  if (typeof window === 'undefined' || typeof document === 'undefined') return
  if (window.__gaScriptLoaded) return
  window.__gaScriptLoaded = true

  const script = document.createElement('script')
  script.async = true
  script.src = `https://www.googletagmanager.com/gtag/js?id=${GA_ID}`
  document.head.appendChild(script)

  if (typeof window.gtag === 'function') {
    window.gtag('js', new Date())
    // anonymize_ip minimises the personal data GA processes (DPDP data minimisation).
    window.gtag('config', GA_ID, { anonymize_ip: true })
  }
}

function notifyChange() {
  if (typeof window !== 'undefined') {
    window.dispatchEvent(new Event(CONSENT_EVENT))
  }
}

export function grantConsent() {
  try {
    localStorage.setItem(CONSENT_KEY, 'granted')
  } catch {
    /* storage unavailable — consent will simply be asked again next visit */
  }
  updateGtagConsent(true)
  loadGoogleAnalytics()
  notifyChange()
}

export function denyConsent() {
  try {
    localStorage.setItem(CONSENT_KEY, 'denied')
  } catch {
    /* ignore */
  }
  updateGtagConsent(false)
  notifyChange()
}

// Called once on app boot. Restores analytics for a returning visitor who has
// already consented, so their choice persists across sessions without asking
// again. Does nothing (keeps GA unloaded) if they declined or never chose.
export function initConsent() {
  if (hasAnalyticsConsent()) {
    updateGtagConsent(true)
    loadGoogleAnalytics()
  }
}

// Lets any component (e.g. the footer "Cookie preferences" link) re-open the
// consent banner so the visitor can change or withdraw their choice.
export function openConsentSettings() {
  if (typeof window !== 'undefined') {
    window.dispatchEvent(new Event(OPEN_CONSENT_EVENT))
  }
}
