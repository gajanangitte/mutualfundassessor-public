/**
 * Usage tracker — localStorage-based, no sign-in required.
 * 
 * Tracks analysis/suggestions usage per browser.
 * After free limit, requires donation to unlock 30 more days.
 * 
 * Security: localStorage can be cleared by user — acceptable loss.
 * The goal is goodwill donations, not hard enforcement.
 */

const STORAGE_KEY = 'mfa_usage'
const FREE_ANALYSES = 1
const FREE_SUGGESTIONS = 1
const UNLOCK_DAYS = 30

function getUsage() {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (!raw) return null
    return JSON.parse(raw)
  } catch {
    return null
  }
}

function initUsage() {
  const usage = {
    id: crypto.randomUUID?.() || Math.random().toString(36).substring(2),
    analysis_count: 0,
    suggestions_count: 0,
    first_visit: Date.now(),
    donated_until: null,
  }
  localStorage.setItem(STORAGE_KEY, JSON.stringify(usage))
  return usage
}

function saveUsage(usage) {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(usage))
}

/** Check if user has active donation (unlocked) */
export function isUnlocked() {
  const usage = getUsage()
  if (!usage) return false
  if (!usage.donated_until) return false
  return Date.now() < usage.donated_until
}

/** Check if user can run analysis for free */
export function canRunAnalysis() {
  const usage = getUsage() || initUsage()
  if (isUnlocked()) return true
  return usage.analysis_count < FREE_ANALYSES
}

/** Check if user can run suggestions for free */
export function canRunSuggestions() {
  const usage = getUsage() || initUsage()
  if (isUnlocked()) return true
  return usage.suggestions_count < FREE_SUGGESTIONS
}

/** Record that user ran an analysis */
export function recordAnalysis() {
  const usage = getUsage() || initUsage()
  usage.analysis_count = (usage.analysis_count || 0) + 1
  saveUsage(usage)
}

/** Record that user ran suggestions */
export function recordSuggestions() {
  const usage = getUsage() || initUsage()
  usage.suggestions_count = (usage.suggestions_count || 0) + 1
  saveUsage(usage)
}

/** Unlock after donation — duration based on tier */
export function unlockAfterDonation(days = 1) {
  const usage = getUsage() || initUsage()
  usage.donated_until = Date.now() + days * 24 * 60 * 60 * 1000
  usage.tier = days >= 36000 ? 'lifetime' : days >= 365 ? 'annual' : days >= 30 ? 'monthly' : 'try'
  saveUsage(usage)
}

/** Get usage stats for display */
export function getUsageStats() {
  const usage = getUsage() || initUsage()
  return {
    analysisCount: usage.analysis_count || 0,
    suggestionsCount: usage.suggestions_count || 0,
    isUnlocked: isUnlocked(),
    daysRemaining: usage.donated_until
      ? Math.max(0, Math.ceil((usage.donated_until - Date.now()) / (24 * 60 * 60 * 1000)))
      : 0,
    freeAnalysesLeft: Math.max(0, FREE_ANALYSES - (usage.analysis_count || 0)),
    freeSuggestionsLeft: Math.max(0, FREE_SUGGESTIONS - (usage.suggestions_count || 0)),
  }
}

/** Check if paywall feature flag is enabled */
export function isPaywallEnabled() {
  // Feature flag — set in .env or env var
  // Default: disabled (free for all)
  return import.meta.env.VITE_ENABLE_PAYWALL === 'true'
}
