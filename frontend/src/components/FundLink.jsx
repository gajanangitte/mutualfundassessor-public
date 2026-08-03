import { Link } from 'react-router-dom'

/**
 * Clickable fund name that navigates to the Explorer page.
 * Uses scheme_code if available, otherwise falls back to name-based search.
 */
export default function FundLink({ name, schemeCode, className = '', style, children }) {
  const displayText = children || name || 'Unknown Fund'
  const destination = schemeCode
    ? `/fund/${schemeCode}`
    : `/explorer?q=${encodeURIComponent(name || '')}`

  return (
    <Link
      to={destination}
      onClick={(event) => event.stopPropagation()}
      className={`cursor-pointer hover:text-indigo-400 hover:underline transition-colors ${className}`}
      style={style}
      title={`View ${name || ''} details`}
    >
      {displayText}
    </Link>
  )
}
