/**
 * Smart INR formatter — compact notation for large numbers, full for small.
 * ₹999 → ₹999
 * ₹50,000 → ₹50,000
 * ₹1,50,000 → ₹1.5L
 * ₹50,00,000 → ₹50L
 * ₹1,00,00,000 → ₹1Cr
 * ₹2,35,00,000 → ₹2.35Cr
 */
export function formatINR(v, { compact = true, decimals = 0 } = {}) {
  if (v == null || isNaN(v)) return '—'
  const n = Number(v)
  const abs = Math.abs(n)
  const sign = n < 0 ? '-' : ''

  if (!compact || abs < 100000) {
    // Below 1 Lakh — show full with Indian commas
    return `${sign}₹${abs.toLocaleString('en-IN', { maximumFractionDigits: decimals })}`
  }

  if (abs < 10000000) {
    // 1L to 99.99L
    const lakhs = abs / 100000
    const d = lakhs >= 10 ? 0 : lakhs >= 1 ? 1 : 2
    return `${sign}₹${lakhs.toFixed(d)}L`
  }

  // 1Cr+
  const crores = abs / 10000000
  const d = crores >= 100 ? 0 : crores >= 10 ? 1 : 2
  return `${sign}₹${crores.toFixed(d)}Cr`
}

/**
 * Format INR with full precision (no compact) — for tables, tooltips
 */
export function formatINRFull(v) {
  if (v == null || isNaN(v)) return '—'
  return `₹${Number(v).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
}

/**
 * Format percentage with sign
 */
export function formatPct(v, decimals = 1) {
  if (v == null || isNaN(v)) return '—'
  const n = Number(v)
  return `${n >= 0 ? '+' : ''}${n.toFixed(decimals)}%`
}
