import Tooltip from './Tooltip'

const colorMap = {
  green: 'border-green-400 bg-green-500/10',
  yellow: 'border-yellow-400 bg-yellow-500/10',
  red: 'border-red-400 bg-red-500/10',
}

export default function MetricCard({ label, value, tooltip, colorCode = 'green' }) {
  return (
    <div
      className={`rounded-xl border-l-4 p-5 shadow-sm ${colorMap[colorCode] ?? colorMap.green}`}
    >
      <div className="flex items-center gap-2">
        <span className="text-sm font-medium" style={{ color: 'var(--text-secondary)' }}>{label}</span>
        {tooltip && <Tooltip text={tooltip} />}
      </div>
      <p className="mt-2 text-2xl font-bold" style={{ color: 'var(--text-primary)' }}>{value}</p>
    </div>
  )
}
