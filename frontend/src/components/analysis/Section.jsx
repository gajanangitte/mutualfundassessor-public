import Tooltip from '../Tooltip'

export function Section({ title, subtitle, tooltip, children, icon, accentColor }) {
  const accent = accentColor || 'indigo'
  const borderMap = {
    indigo: 'border-l-indigo-500', purple: 'border-l-purple-500', emerald: 'border-l-emerald-500',
    amber: 'border-l-amber-500', blue: 'border-l-blue-500', rose: 'border-l-rose-500',
    teal: 'border-l-teal-500', orange: 'border-l-orange-500', cyan: 'border-l-cyan-500',
    red: 'border-l-red-500', green: 'border-l-green-500',
  }
  const textMap = {
    indigo: 'text-indigo-700', purple: 'text-purple-700', emerald: 'text-emerald-700',
    amber: 'text-amber-700', blue: 'text-blue-700', rose: 'text-rose-700',
    teal: 'text-teal-700', orange: 'text-orange-700', cyan: 'text-cyan-700',
    red: 'text-red-700', green: 'text-green-700',
  }
  return (
    <details open className={`rounded-2xl border border-l-4 ${borderMap[accent] || borderMap.indigo} shadow-sm hover:shadow-md transition-shadow`} style={{ backgroundColor: 'var(--card-bg)', borderTopColor: 'var(--border-primary)', borderRightColor: 'var(--border-primary)', borderBottomColor: 'var(--border-primary)' }}>
      <summary className="cursor-pointer select-none px-6 py-4 flex flex-col gap-1 rounded-t-2xl list-none [&::-webkit-details-marker]:hidden" style={{ '--tw-bg-opacity': 1 }} onMouseEnter={e => e.currentTarget.style.backgroundColor = 'var(--card-bg-hover)'} onMouseLeave={e => e.currentTarget.style.backgroundColor = ''}>
        <div className="flex items-center gap-2.5">
          {icon && <span className="text-xl">{icon}</span>}
          <h3 className={`text-lg font-extrabold ${textMap[accent] || textMap.indigo}`}>{title}</h3>
          {tooltip && <Tooltip text={tooltip} />}
          <span className="ml-auto text-gray-400 text-[10px] hidden sm:inline">▲</span>
        </div>
        {subtitle && <p className="text-sm leading-snug pl-0.5" style={{ color: 'var(--text-secondary)' }}>{subtitle}</p>}
      </summary>
      <div className="px-6 pb-6">
        {children}
      </div>
    </details>
  )
}
