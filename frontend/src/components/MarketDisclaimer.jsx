/**
 * Standard SEBI mutual fund disclaimer banner.
 * Shows on pages that display fund data, suggestions, or analysis.
 * Collapsed by default on mobile to save space.
 */
export default function MarketDisclaimer({ compact = false }) {
  if (compact) {
    return (
      <p className="text-xs leading-relaxed text-center py-2" style={{ color: 'var(--text-secondary)' }}>
        ⚠️ Mutual fund investments are subject to market risks. This app is NOT SEBI-registered. Not investment advice.
      </p>
    )
  }

  return (
    <details className="rounded-xl border px-5 py-3"
      style={{ borderColor: 'var(--border-primary)', backgroundColor: 'var(--card-bg)' }}>
      <summary className="text-xs font-bold cursor-pointer select-none list-none [&::-webkit-details-marker]:hidden flex items-center gap-1"
        style={{ color: 'var(--text-primary)' }}>
        ⚠️ Important Disclaimer
        <span className="ml-auto text-[10px] font-normal" style={{ color: 'var(--text-secondary)' }}>tap to read</span>
      </summary>
      <div className="text-xs leading-relaxed mt-2 space-y-2" style={{ color: 'var(--text-primary)' }}>
        <p>
          <strong>Mutual fund investments are subject to market risks. Read all scheme-related documents carefully before investing.</strong>
        </p>
        <p>
          <strong>This application is NOT registered with SEBI</strong> and does not provide personalized investment advice. 
          Recommendations are algorithm-generated based on historical data and may not account for your personal financial circumstances.
        </p>
        <p>
          No investment adviser has reviewed your profile before these suggestions were generated. 
          This tool is not a substitute for advice from a SEBI-registered investment adviser. 
          Always consult a qualified financial advisor before making investment decisions.
        </p>
        <p>
          Past performance is not indicative of future returns. The scores, ratings, and recommendations shown 
          are for educational and informational purposes only.
        </p>
      </div>
    </details>
  )
}
