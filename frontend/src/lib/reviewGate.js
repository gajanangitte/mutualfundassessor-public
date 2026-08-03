export function shouldShowReviewGate() {
  const lastShown = localStorage.getItem('review_gate_last_shown')
  if (lastShown) {
    const daysSince = (Date.now() - parseInt(lastShown)) / (1000 * 60 * 60 * 24)
    if (daysSince < 7) return false
  }
  return true
}
