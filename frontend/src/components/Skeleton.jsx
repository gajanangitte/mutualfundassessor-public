export function SkeletonCard({ lines = 3, className = '' }) {
 return (
 <div className={`rounded-xl border border-gray-200 bg-white p-5 ${className}`}>
 <div className="skeleton h-5 w-1/3 mb-4" />
 {Array.from({ length: lines }).map((_, i) => (
 <div key={i} className="skeleton h-4 mb-2" style={{ width: `${85 - i * 15}%` }} />
 ))}
 </div>
 )
}

export function SkeletonTable({ rows = 5, cols = 4 }) {
 return (
 <div className="overflow-x-auto rounded-xl border border-gray-200">
 <table className="w-full">
 <thead>
 <tr style={{ backgroundColor: 'var(--page-bg)' }}>
 {Array.from({ length: cols }).map((_, i) => (
 <th key={i} className="px-4 py-3"><div className="skeleton h-4 w-20" /></th>
 ))}
 </tr>
 </thead>
 <tbody>
 {Array.from({ length: rows }).map((_, r) => (
 <tr key={r} className="border-t border-gray-100">
 {Array.from({ length: cols }).map((_, c) => (
 <td key={c} className="px-4 py-3"><div className="skeleton h-4" style={{ width: `${60 + Math.random() * 30}%` }} /></td>
 ))}
 </tr>
 ))}
 </tbody>
 </table>
 </div>
 )
}

export function SkeletonChart({ className = '' }) {
 return (
 <div className={`rounded-xl border border-gray-200 bg-white p-5 ${className}`}>
 <div className="skeleton h-5 w-1/4 mb-4" />
 <div className="skeleton h-48 w-full" />
 </div>
 )
}
