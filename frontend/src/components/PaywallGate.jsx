import { useState, useEffect, useCallback } from 'react'
import { unlockAfterDonation } from '../lib/usageTracker'
import api from '../lib/api'

const TIER_CARDS = [
  { id: 'try',      price: null,  label: '1-Day Pass',  days: 1,     emoji: '☕', desc: 'Try it out',        badge: null },
  { id: 'monthly',  price: 49,    label: 'Monthly',     days: 30,    emoji: '🌟', desc: '₹1.6/day',          badge: null },
  { id: 'annual',   price: 199,   label: 'Annual',      days: 365,   emoji: '💎', desc: '₹16.5/mo — save 66%', badge: 'Best Value' },
  { id: 'lifetime', price: 499,   label: 'Lifetime',    days: 36500, emoji: '🚀', desc: 'Pay once, use forever', badge: 'Early Bird' },
]

export default function PaywallGate({ feature, onUnlock, onSkip }) {
  const [showStory, setShowStory] = useState(false)
  const [loading, setLoading] = useState(null) // tier id being processed
  const [orderId, setOrderId] = useState(null)
  const [selectedTier, setSelectedTier] = useState(null)
  const [polling, setPolling] = useState(false)
  const [error, setError] = useState(null)
  const featureLabel = feature === 'analysis' ? 'Health Check' : 'AI Insights'

  // Get or create guest ID from localStorage
  const getGuestId = () => {
    try {
      const raw = localStorage.getItem('mfa_usage')
      if (raw) return JSON.parse(raw).id
    } catch {}
    const id = crypto.randomUUID?.() || Math.random().toString(36).substring(2)
    localStorage.setItem('mfa_usage', JSON.stringify({ id, analysis_count: 0, suggestions_count: 0, first_visit: Date.now() }))
    return id
  }

  const handleTierSelect = async (tier) => {
    setLoading(tier.id)
    setSelectedTier(tier)
    setError(null)
    try {
      const res = await api.post('/payments/create-order', {
        amount: tier.price || 10,
        guest_id: getGuestId(),
        tier: tier.id,
      })
      const { order_id, payment_session_id } = res.data

      if (payment_session_id) {
        setOrderId(order_id)
        if (window.Cashfree) {
          const cf = new window.Cashfree({ mode: res.data.environment === 'sandbox' ? 'sandbox' : 'production' })
          cf.checkout({ paymentSessionId: payment_session_id, redirectTarget: '_blank' })
        } else {
          window.open(`https://payments.cashfree.com/order/#${order_id}`, '_blank')
        }
        setPolling(true)
      }
    } catch (e) {
      console.error('Payment creation failed:', e)
      window.open('https://payments.cashfree.com/forms?code=mutualfundassessor', '_blank')
      setOrderId('fallback')
      setPolling(true)
    } finally {
      setLoading(null)
    }
  }

  // Poll for payment status
  const pollStatus = useCallback(async () => {
    if (!orderId || orderId === 'fallback') return

    try {
      const res = await api.get(`/payments/status/${orderId}`)
      if (res.data.status === 'paid') {
        const days = selectedTier?.days || 1
        unlockAfterDonation(days)
        setPolling(false)
        onUnlock?.()
      }
    } catch {}
  }, [orderId, onUnlock, selectedTier])

  useEffect(() => {
    if (!polling) return
    const interval = setInterval(pollStatus, 3000) // Check every 3s
    const timeout = setTimeout(() => {
      setPolling(false) // Stop after 5 min
    }, 300000)
    return () => { clearInterval(interval); clearTimeout(timeout) }
  }, [polling, pollStatus])

  // Fallback confirmation for when Cashfree form is used (no webhook)
  const handleManualConfirm = () => {
    if (orderId === 'fallback') {
      unlockAfterDonation(selectedTier?.days || 1)
      onUnlock?.()
    }
  }

  return (
    <div className="rounded-2xl border-2 overflow-hidden shadow-lg" style={{ borderColor: 'rgba(99,102,241,0.3)', backgroundColor: 'var(--card-bg)' }}>
      {/* Header */}
      <div className="px-6 py-5 text-center" style={{ background: 'linear-gradient(135deg, rgba(99,102,241,0.12), rgba(139,92,246,0.08))' }}>
        <span className="text-4xl">🔓</span>
        <h3 className="text-lg font-bold mt-2" style={{ color: 'var(--text-primary)' }}>
          You've used your free {featureLabel}!
        </h3>
        <p className="text-sm mt-1.5" style={{ color: 'var(--text-secondary)' }}>
          We're currently running at a loss. Your support — any amount — helps us keep this tool alive and free for everyone.
        </p>
      </div>

      <div className="px-6 py-5 space-y-4">
        {!polling ? (
          <>
            {/* Tier cards */}
            <div className="grid grid-cols-2 gap-2">
              {TIER_CARDS.map(tier => (
                <button
                  key={tier.id}
                  onClick={() => handleTierSelect(tier)}
                  disabled={loading}
                  className={`relative rounded-xl p-3 text-center transition-all hover:scale-[1.03] active:scale-[0.97] cursor-pointer border-2 disabled:opacity-50 ${
                    tier.badge ? 'nav-shine' : ''
                  }`}
                  style={{
                    backgroundColor: 'var(--page-bg)',
                    borderColor: tier.id === 'annual' ? '#6366f1' : tier.id === 'lifetime' ? '#8b5cf6' : 'var(--border-primary)',
                    color: 'var(--text-primary)',
                    overflow: 'hidden',
                    position: 'relative',
                  }}
                >
                  {tier.badge && (
                    <span className="absolute top-0 right-0 text-[9px] font-bold px-1.5 py-0.5 rounded-bl-lg text-white" style={{ backgroundColor: tier.id === 'annual' ? '#6366f1' : '#8b5cf6' }}>
                      {tier.badge}
                    </span>
                  )}
                  <span className="text-2xl block">{tier.emoji}</span>
                  <span className="text-sm font-bold block mt-1">
                    {loading === tier.id ? '⏳' : tier.price ? `₹${tier.price}` : 'Any ₹'}
                  </span>
                  <span className="text-xs font-semibold block" style={{ color: 'var(--text-primary)' }}>{tier.label}</span>
                  <span className="text-[10px] block mt-0.5" style={{ color: 'var(--text-secondary)' }}>{tier.desc}</span>
                </button>
              ))}
            </div>
          </>
        ) : (
          <div className="text-center space-y-3">
            <div className="flex items-center justify-center gap-2">
              <div className="h-5 w-5 animate-spin rounded-full border-2 border-indigo-300 border-t-indigo-600" />
              <p className="text-sm font-medium" style={{ color: 'var(--text-primary)' }}>Waiting for payment confirmation…</p>
            </div>
            {orderId === 'fallback' && (
              <button onClick={handleManualConfirm} className="text-xs underline cursor-pointer" style={{ color: 'var(--text-secondary)' }}>
                I've completed the payment ✓
              </button>
            )}
          </div>
        )}

        {error && <p className="text-xs text-center text-red-500">{error}</p>}

        <p className="text-center text-[10px]" style={{ color: 'var(--text-secondary)' }}>
          🔒 Secure payment via Cashfree • UPI, Cards, Netbanking
        </p>

        {/* What you get */}
        <div className="rounded-xl p-3 space-y-1" style={{ backgroundColor: 'var(--page-bg)' }}>
          <p className="text-xs font-semibold" style={{ color: 'var(--text-primary)' }}>All plans include:</p>
          <div className="grid grid-cols-2 gap-1 text-[11px]" style={{ color: 'var(--text-secondary)' }}>
            <span>✅ Unlimited Health Checks</span>
            <span>✅ Unlimited AI Insights</span>
            <span>✅ All fund data & screener</span>
            <span>✅ No ads, no data selling</span>
          </div>
        </div>

        {/* Our Story */}
        <button
          onClick={() => setShowStory(!showStory)}
          className="w-full text-xs text-center cursor-pointer hover:underline"
          style={{ color: 'var(--text-secondary)' }}
        >
          {showStory ? '▲ Hide our story' : '▼ Our Dream and Mission'}
        </button>

        {showStory && (
          <div className="rounded-xl p-4 text-xs space-y-3" style={{ backgroundColor: 'var(--page-bg)', color: 'var(--text-secondary)', lineHeight: '1.7' }}>
            <p>It all started with a dream of financial independence. Which was soon crushed by my small investments as compared to inflation, lol, but more so after being duped by a financial advisor who invested my family's money in funds that had serious overlap problems, in bad AMCs with oversaturated portfolio and poor liquidity.</p>
            <p>Saving people from horrors of these ravenous wolves and to save their hard-earned money, were the main motivations for the genesis of this product. I really hope you make the best of this and keep the reviews coming.</p>
            <div className="border-t pt-3 mt-2" style={{ borderColor: 'var(--border-primary)' }}>
              <p className="font-bold text-sm mb-1.5" style={{ color: 'var(--text-primary)' }}>Where your money goes</p>
              <p>All your money goes in the upkeep and development of our technical system, and you will be supporting ONLY our operational ability!</p>
              <p className="mt-2">We would run heavier algorithms, use accurate but paid data, make our product universally accessible across devices and languages and expand to other investment domains and countries.</p>
            </div>
          </div>
        )}

        {/* Skip option */}
        {onSkip && (
          <button
            onClick={onSkip}
            className="w-full text-xs text-center py-2 cursor-pointer opacity-50 hover:opacity-80"
            style={{ color: 'var(--text-secondary)' }}
          >
            Skip for now (1 more free use)
          </button>
        )}
      </div>
    </div>
  )
}
