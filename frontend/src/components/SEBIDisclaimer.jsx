/**
 * SEBI compliance disclaimer — shown on all analysis, scoring, and ranking pages.
 * Required because we are not SEBI-registered (yet) and must position as data/education tool.
 */
export default function SEBIDisclaimer({ compact = false }) {
  if (compact) {
    return (
      <p className="text-[10px] text-center py-1.5 leading-relaxed" style={{ color: 'var(--text-secondary)', opacity: 0.7 }}>
        ⚠️ Not investment advice. For educational & informational purposes only. Past performance ≠ future returns. Consult a SEBI-registered Investment Adviser before investing.
      </p>
    )
  }

  return (
    <div className="rounded-lg border px-4 py-3 text-xs leading-relaxed" style={{ backgroundColor: 'var(--page-bg)', borderColor: 'var(--border-primary)', color: 'var(--text-secondary)' }}>
      <p className="font-semibold mb-1" style={{ color: 'var(--text-primary)' }}>⚠️ Important Disclaimer</p>
      <p>
        Mutual Fund Assessor provides data-driven analysis for <strong>educational and informational purposes only</strong>.
        This does not constitute investment advice under SEBI regulations. Past performance does not guarantee future returns.
        ML scores and AI assessments are based on historical data and mathematical models — they are not buy/sell/hold recommendations.
        Please consult a <strong>SEBI-registered Investment Adviser</strong> before making investment decisions.
        Mutual fund investments are subject to market risks. Read all scheme-related documents carefully.
      </p>
    </div>
  )
}
