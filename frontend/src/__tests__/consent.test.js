// @vitest-environment jsdom
import { beforeEach, describe, expect, it, vi } from 'vitest'
import {
  getStoredConsent,
  hasAnalyticsConsent,
  hasConsentDecision,
  grantConsent,
  denyConsent,
  initConsent,
} from '../lib/consent'
import { trackFundSearch } from '../lib/analytics'

const GA_SELECTOR = 'script[src*="googletagmanager"]'

beforeEach(() => {
  localStorage.clear()
  window.__gaScriptLoaded = false
  window.dataLayer = []
  window.gtag = vi.fn()
  document.querySelectorAll(GA_SELECTOR).forEach((s) => s.remove())
})

describe('DPDP consent gating', () => {
  it('starts with no decision and analytics denied', () => {
    expect(getStoredConsent()).toBeNull()
    expect(hasAnalyticsConsent()).toBe(false)
    expect(hasConsentDecision()).toBe(false)
  })

  it('grant records consent, updates Consent Mode, and injects GA', () => {
    grantConsent()
    expect(getStoredConsent()).toBe('granted')
    expect(hasAnalyticsConsent()).toBe(true)
    expect(hasConsentDecision()).toBe(true)
    expect(window.gtag).toHaveBeenCalledWith(
      'consent',
      'update',
      expect.objectContaining({ analytics_storage: 'granted' }),
    )
    expect(document.querySelector(GA_SELECTOR)).toBeTruthy()
  })

  it('deny records refusal, denies Consent Mode, and does NOT inject GA', () => {
    denyConsent()
    expect(getStoredConsent()).toBe('denied')
    expect(hasAnalyticsConsent()).toBe(false)
    expect(hasConsentDecision()).toBe(true)
    expect(window.gtag).toHaveBeenCalledWith(
      'consent',
      'update',
      expect.objectContaining({ analytics_storage: 'denied' }),
    )
    expect(document.querySelector(GA_SELECTOR)).toBeNull()
  })

  it('suppresses analytics events until consent is granted', () => {
    trackFundSearch('hdfc')
    expect(window.gtag).not.toHaveBeenCalledWith('event', 'fund_search', expect.anything())

    grantConsent()
    window.gtag.mockClear()
    trackFundSearch('hdfc')
    expect(window.gtag).toHaveBeenCalledWith('event', 'fund_search')
  })

  it('initConsent restores GA for a returning granted visitor', () => {
    localStorage.setItem('dpdp_consent_v1', 'granted')
    initConsent()
    expect(window.gtag).toHaveBeenCalledWith(
      'consent',
      'update',
      expect.objectContaining({ analytics_storage: 'granted' }),
    )
    expect(document.querySelector(GA_SELECTOR)).toBeTruthy()
  })

  it('initConsent keeps GA unloaded for a returning visitor who declined', () => {
    localStorage.setItem('dpdp_consent_v1', 'denied')
    initConsent()
    expect(document.querySelector(GA_SELECTOR)).toBeNull()
  })
})
