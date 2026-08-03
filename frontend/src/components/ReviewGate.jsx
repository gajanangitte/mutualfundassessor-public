import { useState, useEffect } from 'react'
import api from '../lib/api'

function StarRating({ rating, setRating }) {
  const [hover, setHover] = useState(0)
  const labels = ['', 'Needs work', 'Could be better', 'Pretty good', 'Love it!', 'Perfect! 🎉']

  return (
    <div className="text-center space-y-1">
      <div className="flex gap-2 justify-center">
        {[1, 2, 3, 4, 5].map((star) => {
          const active = (hover || rating) >= star
          return (
            <button
              key={star}
              type="button"
              onClick={() => setRating(star)}
              onMouseEnter={() => setHover(star)}
              onMouseLeave={() => setHover(0)}
              className="transition-all duration-200 transform hover:scale-130 active:scale-95 focus:outline-none cursor-pointer"
              style={{ fontSize: '2.8rem', lineHeight: 1 }}
              aria-label={`Rate ${star} star${star > 1 ? 's' : ''}`}
            >
              <span style={{
                filter: active ? 'none' : 'grayscale(0.7) opacity(0.35)',
                transition: 'filter 0.25s, transform 0.25s',
                display: 'inline-block',
                animation: active
                  ? `starDance 2s ease-in-out infinite ${star * 0.2}s, starTwinkle 1.8s ease-in-out infinite ${star * 0.15}s`
                  : `starIdleInactive 5s ease-in-out infinite ${star * 0.5}s`,
              }}>⭐</span>
            </button>
          )
        })}
      </div>
      <p className="text-xs font-medium h-4" style={{ color: 'var(--text-secondary)' }}>
        {labels[hover || rating] || ''}
      </p>
    </div>
  )
}

export default function ReviewGate({ onComplete, trigger }) {
  const [rating, setRating] = useState(0)
  const [feedback, setFeedback] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [visible, setVisible] = useState(false)

  useEffect(() => {
    requestAnimationFrame(() => setVisible(true))
  }, [])

  const handleSubmit = async () => {
    setSubmitting(true)
    try {
      await api.post('/analysis/review', {
        rating,
        feedback: feedback.trim(),
        trigger,
        skipped: false,
      })
    } catch { /* best-effort */ }
    localStorage.setItem('review_gate_last_shown', String(Date.now()))
    localStorage.setItem('review_gate_skip_count', '0')
    setSubmitting(false)
    onComplete()
  }

  const handleSkip = () => {
    // Respect the user's dismissal across pages instead of prompting again immediately.
    const skipCount = parseInt(localStorage.getItem('review_gate_skip_count') || '0')
    localStorage.setItem('review_gate_skip_count', String(skipCount + 1))
    localStorage.setItem('review_gate_last_shown', String(Date.now()))
    onComplete()
  }

  return (
    <>
      <style>{`
        @keyframes reviewFadeIn { from { opacity: 0 } to { opacity: 1 } }
        @keyframes reviewScaleIn {
          from { opacity: 0; transform: scale(0.92) translateY(24px) }
          to { opacity: 1; transform: scale(1) translateY(0) }
        }
        @keyframes reviewFloat {
          0%, 100% { transform: translateY(0) }
          50% { transform: translateY(-6px) }
        }
        @keyframes reviewShimmer {
          0% { background-position: -200% center }
          100% { background-position: 200% center }
        }
        @keyframes reviewPulse {
          0%, 100% { box-shadow: 0 0 0 0 rgba(99, 102, 241, 0.4) }
          50% { box-shadow: 0 0 0 8px rgba(99, 102, 241, 0) }
        }
        @keyframes shineWave {
          0% { left: -60%; }
          100% { left: 120%; }
        }
        @keyframes borderGlow {
          0%, 100% { box-shadow: 0 0 15px rgba(99, 102, 241, 0.2), 0 0 30px rgba(168, 85, 247, 0.1); }
          33% { box-shadow: 0 0 20px rgba(168, 85, 247, 0.3), 0 0 40px rgba(236, 72, 153, 0.15); }
          66% { box-shadow: 0 0 20px rgba(236, 72, 153, 0.25), 0 0 40px rgba(99, 102, 241, 0.12); }
        }
        @keyframes starDance {
          0%, 100% { transform: scale(1.15) rotate(0deg) translateY(0); }
          15% { transform: scale(1.25) rotate(-8deg) translateY(-4px); }
          30% { transform: scale(1.1) rotate(6deg) translateY(2px); }
          50% { transform: scale(1.3) rotate(-3deg) translateY(-6px); }
          70% { transform: scale(1.12) rotate(5deg) translateY(1px); }
          85% { transform: scale(1.22) rotate(-5deg) translateY(-3px); }
        }
        @keyframes starTwinkle {
          0%, 100% { filter: drop-shadow(0 0 6px rgba(250, 204, 21, 0.7)) brightness(1.05); }
          25% { filter: drop-shadow(0 0 16px rgba(250, 204, 21, 1)) brightness(1.35); }
          50% { filter: drop-shadow(0 0 8px rgba(250, 204, 21, 0.5)) brightness(1.1); }
          75% { filter: drop-shadow(0 0 22px rgba(255, 215, 0, 1)) brightness(1.4); }
        }
        @keyframes starIdleInactive {
          0%, 100% { transform: scale(1) rotate(0deg) translateY(0); }
          33% { transform: scale(1.02) rotate(1deg) translateY(-1px); }
          66% { transform: scale(0.98) rotate(-1deg) translateY(1px); }
        }
        @keyframes donationGlow {
          0%, 100% { box-shadow: 0 4px 15px rgba(245, 158, 11, 0.3); }
          50% { box-shadow: 0 4px 25px rgba(234, 88, 12, 0.5); }
        }
      `}</style>
      <div
        className="fixed inset-0 z-50 flex items-center justify-center p-4"
        role="dialog"
        aria-modal="true"
        aria-labelledby="review-gate-title"
        style={{
          backgroundColor: 'rgba(0, 0, 0, 0.65)',
          backdropFilter: 'blur(12px)',
          WebkitBackdropFilter: 'blur(12px)',
          animation: 'reviewFadeIn 0.3s ease-out',
        }}
      >
        <div
          className="w-full max-w-md rounded-3xl shadow-2xl overflow-hidden relative"
          style={{
            backgroundColor: 'var(--card-bg)',
            animation: visible ? 'reviewScaleIn 0.5s cubic-bezier(0.16, 1, 0.3, 1), borderGlow 4s ease-in-out infinite' : 'none',
            border: '1px solid var(--border-primary)',
          }}
        >
          {/* Shine wave sweeping across the modal */}
          <div className="absolute inset-0 overflow-hidden pointer-events-none z-10 rounded-3xl">
            <div style={{
              position: 'absolute', top: 0, width: '50%', height: '100%',
              background: 'linear-gradient(90deg, transparent 0%, rgba(255,255,255,0.08) 40%, rgba(255,255,255,0.15) 50%, rgba(255,255,255,0.08) 60%, transparent 100%)',
              animation: 'shineWave 4s ease-in-out infinite',
              transform: 'skewX(-15deg)',
            }} />
          </div>
          {/* Gradient header with texture */}
          <div className="relative px-6 py-8 text-center overflow-hidden"
            style={{
              background: 'linear-gradient(135deg, #4f46e5 0%, #7c3aed 35%, #a855f7 65%, #ec4899 100%)',
            }}
          >
            {/* Decorative texture circles */}
            <div className="absolute inset-0 overflow-hidden">
              <div className="absolute -top-10 -right-10 w-40 h-40 rounded-full" style={{ background: 'radial-gradient(circle, rgba(255,255,255,0.15) 0%, transparent 70%)' }} />
              <div className="absolute -bottom-8 -left-8 w-32 h-32 rounded-full" style={{ background: 'radial-gradient(circle, rgba(255,255,255,0.12) 0%, transparent 70%)' }} />
              <div className="absolute top-4 left-1/4 w-20 h-20 rounded-full" style={{ background: 'radial-gradient(circle, rgba(255,255,255,0.08) 0%, transparent 70%)' }} />
              <div className="absolute bottom-2 right-1/4 w-16 h-16 rounded-full" style={{ background: 'radial-gradient(circle, rgba(255,255,255,0.06) 0%, transparent 70%)' }} />
              {/* Dot pattern texture */}
              <div className="absolute inset-0" style={{
                backgroundImage: 'radial-gradient(rgba(255,255,255,0.08) 1px, transparent 1px)',
                backgroundSize: '16px 16px',
              }} />
            </div>

            <div className="relative">
              <div style={{ animation: 'reviewFloat 3s ease-in-out infinite' }}>
                <img
                  src={'/conch-light.png'}
                  alt="MF Assessor"
                  className="w-18 h-18 mx-auto mb-3"
                  style={{ width: '72px', height: '72px', filter: 'drop-shadow(0 6px 16px rgba(0,0,0,0.35))' }}
                />
              </div>
              <h2 id="review-gate-title" className="text-xl font-extrabold text-white tracking-tight">
                Love MF Assessor? 🚀
              </h2>
              <p className="text-base font-semibold text-white/90 mt-2 leading-relaxed" style={{ textShadow: '0 2px 8px rgba(0,0,0,0.3)' }}>
                Your review helps thousands of investors find us
              </p>
            </div>
          </div>

          {/* Body */}
          <div className="px-6 py-6 space-y-5">
            {/* Star rating */}
            <StarRating rating={rating} setRating={setRating} />

            {/* Feedback textarea */}
            <div className="relative">
              <textarea
                value={feedback}
                onChange={(e) => setFeedback(e.target.value.slice(0, 500))}
                placeholder="What do you love? What can we improve? (optional)"
                rows={3}
                maxLength={500}
                className="w-full rounded-xl px-4 py-3 text-sm border resize-none focus:ring-2 focus:ring-indigo-500 focus:border-indigo-500 outline-none transition-all"
                style={{
                  backgroundColor: 'var(--page-bg)',
                  borderColor: 'var(--border-primary)',
                  color: 'var(--text-primary)',
                }}
              />
              <span className="absolute bottom-2 right-3 text-xs" style={{ color: 'var(--text-secondary)' }}>
                {feedback.length}/500
              </span>
            </div>

            {/* Submit button */}
            <button
              onClick={handleSubmit}
              disabled={submitting || rating === 0}
              className="w-full py-3.5 rounded-xl text-sm font-bold text-white shadow-lg transition-all disabled:opacity-30 disabled:cursor-not-allowed cursor-pointer"
              style={{
                background: rating > 0
                  ? 'linear-gradient(135deg, #4f46e5, #7c3aed, #a855f7)'
                  : '#9ca3af',
                backgroundSize: '200% auto',
                animation: rating > 0 ? 'reviewShimmer 3s linear infinite, reviewPulse 2s ease-in-out infinite' : 'none',
              }}
            >
              {submitting ? 'Submitting…' : rating > 0 ? 'Submit & Continue ✨' : 'Select a rating above ☝️'}
            </button>

            {/* Donation CTA */}
            <a
              href="https://payments.cashfree.com/forms?code=mutualfundassessor"
              target="_blank"
              rel="noopener noreferrer"
              className="flex items-center justify-center gap-2 w-full py-3 rounded-xl text-sm font-semibold transition-all hover:opacity-90 cursor-pointer"
              style={{
                background: 'linear-gradient(135deg, #f59e0b, #ea580c)',
                color: 'white',
                animation: 'donationGlow 2.5s ease-in-out infinite',
              }}
            >
              🙏 We're running at a loss — your support keeps us alive
            </a>

            {/* Skip */}
            <button
              onClick={handleSkip}
              disabled={submitting}
              className="w-full py-2 text-xs font-medium transition-colors cursor-pointer hover:underline"
              style={{ color: 'var(--text-secondary)' }}
            >
              Skip for now
            </button>
          </div>
        </div>
      </div>
    </>
  )
}
