import { useState, useEffect } from 'react'

const CASHFREE_FORM_URL = 'https://payments.cashfree.com/forms?code=mutualfundassessor'

const COST_ITEMS = [
  { icon: '🖥️', label: 'Server & DB hosting', cost: '₹3,000/mo' },
  { icon: '📊', label: 'Data APIs & AI', cost: '₹1,500/mo' },
  { icon: '🔒', label: 'Domain & security', cost: '₹200/mo' },
  { icon: '☕', label: 'Developer chai', cost: 'Priceless' },
]

const PROMISES = [
  'No ads, ever',
  'No data selling',
  'No AMC commissions',
  '100% unbiased recommendations',
]

export default function DonateModal({ open, onClose }) {
  const [showCosts, setShowCosts] = useState(false)

  useEffect(() => {
    if (open) setShowCosts(false)
  }, [open])

  if (!open) return null

  return (
    <div className="fixed inset-0 z-[9999] flex items-center justify-center p-4" onClick={onClose}>
      <div className="absolute inset-0 bg-black/60 backdrop-blur-sm" />
      <div
        className="relative w-full max-w-md rounded-2xl shadow-2xl overflow-hidden"
        style={{ background: 'var(--bg-primary)', border: '1px solid var(--border-primary)' }}
        onClick={e => e.stopPropagation()}
      >
        {/* Header */}
        <div className="px-6 pt-6 pb-4 text-center" style={{ background: 'linear-gradient(135deg, rgba(99,102,241,0.1), rgba(139,92,246,0.1))' }}>
          <button onClick={onClose} className="absolute top-3 right-3 text-xl opacity-50 hover:opacity-100 cursor-pointer" style={{ color: 'var(--text-primary)' }}>✕</button>
          <span className="text-4xl">🌳</span>
          <h2 className="text-lg font-bold mt-2" style={{ color: 'var(--text-primary)' }}>Help Us Keep Running</h2>
          <p className="text-xs mt-1" style={{ color: 'var(--text-secondary)' }}>
            We're running at a loss — your support keeps MF Assessor alive
          </p>
        </div>

        <div className="px-6 pb-6">
          {/* Promise badges */}
          <div className="flex flex-wrap gap-1.5 justify-center my-3">
            {PROMISES.map(p => (
              <span key={p} className="text-[10px] px-2 py-0.5 rounded-full font-medium" style={{ background: 'var(--bg-secondary)', color: 'var(--text-secondary)', border: '1px solid var(--border-primary)' }}>
                ✅ {p}
              </span>
            ))}
          </div>

          {/* Cashfree Payment Form Button */}
          <a
            href={CASHFREE_FORM_URL}
            target="_blank"
            rel="noopener noreferrer"
            className="block w-full py-3.5 rounded-xl text-sm font-bold text-white text-center transition-all hover:opacity-90 hover:scale-[1.01] active:scale-[0.99] cursor-pointer"
            style={{ background: 'linear-gradient(135deg, #6366f1, #8b5cf6)' }}
          >
            🌳 Support Now — UPI, Cards, Netbanking
          </a>

          <p className="text-center text-[10px] mt-2" style={{ color: 'var(--text-secondary)' }}>
            🔒 Secure payment via Cashfree • You choose the amount
          </p>

          {/* Where money goes — expandable */}
          <button
            onClick={() => setShowCosts(!showCosts)}
            className="w-full mt-3 text-xs font-medium text-center cursor-pointer hover:underline"
            style={{ color: 'var(--text-secondary)' }}
          >
            {showCosts ? '▲ Hide details' : '▼ Where does the money go?'}
          </button>

          {showCosts && (
            <div className="mt-2 rounded-xl p-3 space-y-1.5" style={{ background: 'var(--bg-secondary)', border: '1px solid var(--border-primary)' }}>
              {COST_ITEMS.map(item => (
                <div key={item.label} className="flex items-center justify-between text-xs">
                  <span style={{ color: 'var(--text-secondary)' }}>{item.icon} {item.label}</span>
                  <span className="font-semibold" style={{ color: 'var(--text-primary)' }}>{item.cost}</span>
                </div>
              ))}
              <div className="border-t pt-1.5 mt-1.5" style={{ borderColor: 'var(--border-primary)' }}>
                <div className="flex items-center justify-between text-xs font-bold">
                  <span style={{ color: 'var(--text-primary)' }}>Total monthly cost</span>
                  <span style={{ color: 'var(--text-primary)' }}>~₹4,700</span>
                </div>
              </div>
              <p className="text-[10px] mt-1" style={{ color: 'var(--text-secondary)' }}>
                🎯 Future: Mobile app • Stock analyzer • Hindi/Tamil support
              </p>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
