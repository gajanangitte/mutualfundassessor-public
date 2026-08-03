// Google Analytics 4 helper — wraps gtag() with custom events
// Tracks both basic events and deep engagement signals for MVP/moat analysis
import { hasAnalyticsConsent } from './consent'

const GA_ID = 'G-9GV6ZM3WPV'

function gtag() {
  // DPDP: never send analytics without consent.
  if (!hasAnalyticsConsent()) return
  if (typeof window !== 'undefined' && window.gtag) {
    window.gtag(...arguments)
  }
}

// ── Page view (called on route change) ──
export function trackPageView(path, title) {
  gtag('config', GA_ID, { page_path: path, page_title: title })
}

// ── Core feature events ──

export function trackFundSearch() {
  gtag('event', 'fund_search')
}

export function trackFundView() {
  gtag('event', 'fund_view')
}

export function trackPortfolioAction(action) {
  gtag('event', 'portfolio_action', { action })
}

export function trackAnalysisRun(holdingsCount) {
  gtag('event', 'analysis_run', { holdings_count: holdingsCount })
}

export function trackSuggestionsView(suggestionsCount) {
  gtag('event', 'suggestions_view', { suggestions_count: suggestionsCount })
}

// ── Auth events ──

export function trackLogin(method) {
  gtag('event', 'login', { method })
}

export function trackSignup(method) {
  gtag('event', 'sign_up', { method })
}

export function trackLogout() {
  gtag('event', 'logout')
}

export function trackProfileUpdate(fields) {
  gtag('event', 'profile_update', { updated_fields: fields.join(',') })
}

export function trackDataRefresh(source) {
  gtag('event', 'data_refresh', { source })
}

export function trackThemeChange(theme) {
  gtag('event', 'theme_change', { theme })
}

export function setUserProperties(isGuest) {
  gtag('set', 'user_properties', {
    user_type: isGuest ? 'guest' : 'authenticated',
  })
}

// ═══════════════════════════════════════════════════════
// MVP / Moat analytics — engagement depth & value moments
// ═══════════════════════════════════════════════════════

// ── Time-on-page tracking ──
// Sends engagement_time event when user leaves a page
const _pageTimers = {}

export function startPageTimer(page) {
  _pageTimers[page] = Date.now()
}

export function endPageTimer(page) {
  if (!_pageTimers[page]) return
  const seconds = Math.round((Date.now() - _pageTimers[page]) / 1000)
  if (seconds >= 3) { // ignore bounces < 3s
    gtag('event', 'engagement_time', {
      page_name: page,
      time_seconds: seconds,
      time_bucket: seconds < 15 ? 'brief' : seconds < 60 ? 'moderate' : seconds < 180 ? 'deep' : 'power_user',
    })
  }
  delete _pageTimers[page]
}

// ── Section visibility tracking ──
// Track which analysis sections users actually scroll to and read
const _observedSections = new Set()

export function trackSectionView(sectionName, page) {
  const key = `${page}:${sectionName}`
  if (_observedSections.has(key)) return
  _observedSections.add(key)
  gtag('event', 'section_view', { section_name: sectionName, page_name: page })
}

// ── Scroll depth ──
let _maxScrollDepth = 0
let _scrollPage = ''
let _scrollTimer = null

export function initScrollTracking(page) {
  _maxScrollDepth = 0
  _scrollPage = page
  _observedSections.clear()
  if (_scrollTimer) clearInterval(_scrollTimer)
  _scrollTimer = setInterval(() => {
    const depth = Math.round(
      ((window.scrollY + window.innerHeight) / document.documentElement.scrollHeight) * 100
    )
    if (depth > _maxScrollDepth) _maxScrollDepth = depth
  }, 2000)
}

export function flushScrollDepth() {
  if (_scrollTimer) clearInterval(_scrollTimer)
  _scrollTimer = null
  if (_maxScrollDepth > 0 && _scrollPage) {
    gtag('event', 'scroll_depth', {
      page_name: _scrollPage,
      max_percent: _maxScrollDepth,
      depth_bucket: _maxScrollDepth < 25 ? 'shallow' : _maxScrollDepth < 50 ? 'mid' : _maxScrollDepth < 75 ? 'deep' : 'complete',
    })
  }
}

// ── Feature engagement (which tools users actually use) ──
export function trackFeatureUse(feature, details = {}) {
  gtag('event', 'feature_use', { feature_name: feature, ...details })
}

// ── Value moments (signals that user got value) ──
export function trackValueMoment(moment, details = {}) {
  gtag('event', 'value_moment', { moment_type: moment, ...details })
}

// ── Funnel tracking (profile → portfolio → analysis → suggestions) ──
export function trackFunnelStep(step, details = {}) {
  gtag('event', 'funnel_step', { step_name: step, step_index: _FUNNEL_ORDER[step] ?? -1, ...details })
}
const _FUNNEL_ORDER = {
  'profile_created': 1,
  'first_holding_added': 2,
  'portfolio_has_3_funds': 3,
  'analysis_run': 4,
  'analysis_read': 5,
  'suggestions_viewed': 6,
  'suggestion_acted': 7,
}

// ── Compare / Screener engagement ──
export function trackCompare(fundNames) {
  gtag('event', 'funds_compared', {
    fund_count: fundNames.length,
  })
}

export function trackScreenerFilter(filters) {
  gtag('event', 'screener_filter', {
    filter_count: Object.keys(filters).length,
    filters_used: Object.keys(filters).join(','),
  })
}

// ── Glossary / educational engagement ──
export function trackGlossaryTerm(term) {
  gtag('event', 'glossary_term_viewed', { term_name: term })
}

// ── Tooltip / info button interactions (learning signals) ──
export function trackTooltipView(tooltipId, page) {
  gtag('event', 'tooltip_viewed', { tooltip_id: tooltipId, page_name: page })
}

// ── Error tracking (UX friction signals) ──
export function trackError(errorType, details = {}) {
  gtag('event', 'user_error', { error_type: errorType, ...details })
}

// ── Session-level engagement score ──
// Call at end of session (beforeunload) to get composite engagement
let _sessionActions = 0
let _sessionStart = Date.now()

export function bumpSessionEngagement() {
  _sessionActions++
}

export function flushSessionEngagement() {
  const durationMin = Math.round((Date.now() - _sessionStart) / 60000)
  if (_sessionActions > 0) {
    gtag('event', 'session_engagement', {
      action_count: _sessionActions,
      session_minutes: durationMin,
      engagement_level: _sessionActions < 3 ? 'low' : _sessionActions < 10 ? 'medium' : _sessionActions < 25 ? 'high' : 'power',
    })
  }
}

// ── Share / export actions (viral signals) ──
export function trackShare(method, content) {
  gtag('event', 'share', { method, content_type: content })
}

export function trackExport(format, content) {
  gtag('event', 'export_action', { format, content_type: content })
}

// ── Chat widget usage ──
export function trackChatInteraction(action, messageCount = 0) {
  gtag('event', 'chat_interaction', { action, message_count: messageCount })
}
