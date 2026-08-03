import { useState } from 'react'

const positionClasses = {
  top: 'bottom-full left-1/2 -translate-x-1/2 mb-2',
  bottom: 'top-full left-1/2 -translate-x-1/2 mt-2',
  left: 'right-full top-1/2 -translate-y-1/2 mr-2',
  right: 'left-full top-1/2 -translate-y-1/2 ml-2',
}

export default function Tooltip({ text, position = 'top' }) {
  const [visible, setVisible] = useState(false)

  return (
    <span
      className="relative inline-flex cursor-help"
      onMouseEnter={() => setVisible(true)}
      onMouseLeave={() => setVisible(false)}
    >
      <span className="text-indigo-400 text-sm">ℹ️</span>

      {visible && (
        <span
          className={`absolute z-50 w-56 rounded-lg border px-3 py-2 text-xs leading-relaxed shadow-lg ${positionClasses[position]}`}
          style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)', color: 'var(--text-primary)' }}
        >
          {text}
        </span>
      )}
    </span>
  )
}
