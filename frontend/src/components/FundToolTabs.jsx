import { NavLink } from 'react-router-dom'

/**
 * Unified tab bar for the merged "Find & Compare" fund tools. Rendered at the
 * top of both the Explorer (Find Funds) and Compare pages so they read as one
 * feature with two tabs.
 */
const TABS = [
  { to: '/explorer', label: '🔍 Explore', end: false },
  { to: '/compare', label: '⚖️ Compare', end: false },
]

export default function FundToolTabs() {
  return (
    <div
      className="flex gap-1 rounded-xl border p-1"
      style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}
      role="tablist"
      aria-label="Find and compare funds"
    >
      {TABS.map((t) => (
        <NavLink
          key={t.to}
          to={t.to}
          end={t.end}
          role="tab"
          className="flex-1 rounded-lg px-4 py-2 text-center text-sm font-semibold transition-colors"
          style={({ isActive }) => ({
            backgroundColor: isActive ? 'var(--accent)' : 'transparent',
            color: isActive ? '#ffffff' : 'var(--text-secondary)',
          })}
        >
          {t.label}
        </NavLink>
      ))}
    </div>
  )
}
