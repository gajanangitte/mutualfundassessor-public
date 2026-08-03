import { Link } from 'react-router-dom'

/**
 * Scoring-engine reference — shown on every page that displays fund scores or
 * rankings. Points users to the fully transparent Scoring Lab (methodology +
 * user-tunable weights) and reinforces that scores are algorithmic and
 * educational, not investment advice. Part of our radical-transparency /
 * SEBI-positioning approach.
 */
export default function ScoringEngineNote({ className = '' }) {
  return (
    <div
      className={`rounded-lg border px-4 py-2.5 text-xs leading-relaxed flex flex-wrap items-center gap-x-2 gap-y-1 ${className}`}
      style={{ backgroundColor: 'var(--page-bg)', borderColor: 'var(--border-primary)', color: 'var(--text-secondary)' }}
    >
      <span aria-hidden="true">⚙️</span>
      <span>
        Scores come from our{' '}
        <Link to="/how-we-score" className="font-semibold underline" style={{ color: 'var(--accent)' }}>open, transparent scoring engine</Link>; rankings compare only
        category peers, and missing inputs lower confidence. Educational, <strong>not</strong> buy/sell advice.
      </span>
      <Link to="/scoring-lab" className="font-semibold whitespace-nowrap" style={{ color: 'var(--accent)' }}>
        Set your own weights →
      </Link>
    </div>
  )
}
