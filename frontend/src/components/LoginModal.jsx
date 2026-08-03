import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useAuth } from '../lib/AuthContext'
import { FiX, FiMail, FiGithub, FiSend } from 'react-icons/fi'
import { FcGoogle } from 'react-icons/fc'
import { FaApple, FaFacebook } from 'react-icons/fa'

export default function LoginModal({ isOpen, onClose }) {
  const { loginWithProvider, loginWithEmail, registerWithEmail, loginWithMagicLink, error, isFirebaseConfigured } = useAuth()
  const [mode, setMode] = useState('options') // options | email | magic | register
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [magicSent, setMagicSent] = useState(false)
  const [localError, setLocalError] = useState('')
  const [loading, setLoading] = useState(false)

  if (!isOpen) return null

  const handleProvider = async (provider) => {
    setLoading(true)
    setLocalError('')
    try {
      await loginWithProvider(provider)
      onClose()
    } catch (e) {
      setLocalError(e.message?.includes?.('Firebase') ? 'Authentication failed. Please try again.' : (e.message || 'Authentication failed.'))
    } finally {
      setLoading(false)
    }
  }

  const handleEmailLogin = async (e) => {
    e.preventDefault()
    setLoading(true)
    setLocalError('')
    try {
      await loginWithEmail(email, password)
      onClose()
    } catch (err) {
      setLocalError('Login failed. Please check your credentials and try again.')
    } finally {
      setLoading(false)
    }
  }

  const handleRegister = async (e) => {
    e.preventDefault()
    setLoading(true)
    setLocalError('')
    try {
      await registerWithEmail(email, password)
      onClose()
    } catch (err) {
      setLocalError('Sign-up failed. Please try again.')
    } finally {
      setLoading(false)
    }
  }

  const handleMagicLink = async (e) => {
    e.preventDefault()
    setLoading(true)
    setLocalError('')
    try {
      await loginWithMagicLink(email)
      setMagicSent(true)
    } catch (err) {
      setLocalError('Could not send magic link. Please try again.')
    } finally {
      setLoading(false)
    }
  }

  const displayError = localError || error

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 backdrop-blur-sm" role="dialog" aria-modal="true" aria-labelledby="login-modal-title">
      <div className="rounded-2xl shadow-2xl w-full max-w-md mx-4 overflow-hidden" style={{ backgroundColor: 'var(--card-bg)' }}>
        {/* Header */}
        <div className="bg-gradient-to-r from-indigo-600 to-purple-600 px-6 py-5 flex items-center justify-between">
          <div>
            <h2 id="login-modal-title" className="text-xl font-bold text-white">Welcome</h2>
            <p className="text-indigo-100 text-sm mt-0.5">Sign in to save your portfolio across devices</p>
          </div>
          <button onClick={onClose} aria-label="Close login dialog" className="text-white/80 hover:text-white transition-colors">
            <FiX size={22} />
          </button>
        </div>

        <div className="p-6">
          {!isFirebaseConfigured && (
            <div className="mb-4 p-3 rounded-lg text-sm" style={{ background: 'rgba(245,158,11,0.1)', border: '1px solid rgba(245,158,11,0.3)', color: 'var(--text-primary)' }}>
              Firebase is not configured. Set VITE_FIREBASE_* env variables to enable sign-in.
            </div>
          )}

          {displayError && (
            <div className="mb-4 p-3 rounded-lg text-sm" style={{ background: 'rgba(239,68,68,0.1)', border: '1px solid rgba(239,68,68,0.3)', color: 'var(--text-primary)' }}>
              {displayError}
            </div>
          )}

          {/* Main options */}
          {mode === 'options' && (
            <div className="space-y-3">
              {/* Magic Link — highlighted as USP */}
              <button
                onClick={() => setMode('magic')}
                disabled={!isFirebaseConfigured || loading}
                className="w-full flex items-center gap-3 px-4 py-3 bg-gradient-to-r from-violet-500 to-purple-500 text-white rounded-xl hover:from-violet-600 hover:to-purple-600 transition-all shadow-md hover:shadow-lg disabled:opacity-50"
              >
                <FiSend size={20} />
                <div className="text-left">
                  <div className="font-semibold">Magic Link ✨</div>
                  <div className="text-xs text-violet-100">No password needed — sign in via email link</div>
                </div>
              </button>

              <div className="relative my-4">
                <div className="absolute inset-0 flex items-center"><div className="w-full border-t" style={{ borderColor: 'var(--border-primary)' }} /></div>
                <div className="relative flex justify-center text-sm"><span className="px-3 text-gray-400" style={{ backgroundColor: 'var(--card-bg)' }}>or continue with</span></div>
              </div>

              {/* OAuth providers */}
              <div className="grid grid-cols-2 gap-3">
                <button
                  onClick={() => handleProvider('google')}
                  disabled={!isFirebaseConfigured || loading}
                  className="flex items-center justify-center gap-2 px-4 py-2.5 border rounded-xl transition-colors disabled:opacity-50"
                  style={{ borderColor: 'var(--border-primary)' }}
                >
                  <FcGoogle size={20} />
                  <span className="text-sm font-medium" style={{ color: 'var(--text-secondary)' }}>Google</span>
                </button>
                <button
                  onClick={() => handleProvider('github')}
                  disabled={!isFirebaseConfigured || loading}
                  className="flex items-center justify-center gap-2 px-4 py-2.5 border rounded-xl transition-colors disabled:opacity-50"
                  style={{ borderColor: 'var(--border-primary)' }}
                >
                  <FiGithub size={20} style={{ color: 'var(--text-primary)' }} />
                  <span className="text-sm font-medium" style={{ color: 'var(--text-secondary)' }}>GitHub</span>
                </button>
                <button
                  onClick={() => handleProvider('apple')}
                  disabled={!isFirebaseConfigured || loading}
                  className="flex items-center justify-center gap-2 px-4 py-2.5 border rounded-xl transition-colors disabled:opacity-50"
                  style={{ borderColor: 'var(--border-primary)' }}
                >
                  <FaApple size={20} style={{ color: 'var(--text-primary)' }} />
                  <span className="text-sm font-medium" style={{ color: 'var(--text-secondary)' }}>Apple</span>
                </button>
                <button
                  onClick={() => handleProvider('facebook')}
                  disabled={!isFirebaseConfigured || loading}
                  className="flex items-center justify-center gap-2 px-4 py-2.5 border rounded-xl transition-colors disabled:opacity-50"
                  style={{ borderColor: 'var(--border-primary)' }}
                >
                  <FaFacebook size={20} className="text-blue-400" />
                  <span className="text-sm font-medium" style={{ color: 'var(--text-secondary)' }}>Facebook</span>
                </button>
              </div>

              <div className="relative my-4">
                <div className="absolute inset-0 flex items-center"><div className="w-full border-t" style={{ borderColor: 'var(--border-primary)' }} /></div>
                <div className="relative flex justify-center text-sm"><span className="px-3 text-gray-400" style={{ backgroundColor: 'var(--card-bg)' }}>or</span></div>
              </div>

              <button
                onClick={() => setMode('email')}
                disabled={!isFirebaseConfigured || loading}
                className="w-full flex items-center justify-center gap-2 px-4 py-2.5 border rounded-xl transition-colors disabled:opacity-50"
                style={{ borderColor: 'var(--border-primary)' }}
              >
                <FiMail size={18} style={{ color: 'var(--text-secondary)' }} />
                <span className="text-sm font-medium" style={{ color: 'var(--text-secondary)' }}>Email & Password</span>
              </button>
            </div>
          )}

          {/* Email login form */}
          {mode === 'email' && (
            <form onSubmit={handleEmailLogin} className="space-y-4">
              <div>
                <label className="block text-sm font-medium mb-1" style={{ color: 'var(--text-secondary)' }}>Email</label>
                <input
                  type="email" required value={email} onChange={e => setEmail(e.target.value)}
                  className="w-full px-3 py-2 border rounded-lg focus:ring-2 focus:ring-indigo-500 outline-none"
                  style={{ borderColor: 'var(--border-primary)', backgroundColor: 'var(--card-bg)', color: 'var(--text-primary)' }}
                  placeholder="you@example.com"
                />
              </div>
              <div>
                <label className="block text-sm font-medium mb-1" style={{ color: 'var(--text-secondary)' }}>Password</label>
                <input
                  type="password" required value={password} onChange={e => setPassword(e.target.value)}
                  className="w-full px-3 py-2 border rounded-lg focus:ring-2 focus:ring-indigo-500 outline-none"
                  style={{ borderColor: 'var(--border-primary)', backgroundColor: 'var(--card-bg)', color: 'var(--text-primary)' }}
                  placeholder="••••••••"
                />
              </div>
              <button
                type="submit" disabled={loading}
                className="w-full py-2.5 bg-indigo-600 text-white rounded-lg hover:bg-indigo-700 transition-colors font-medium disabled:opacity-50"
              >
                {loading ? 'Signing in…' : 'Sign In'}
              </button>
              <div className="flex items-center justify-between text-sm">
                <button type="button" onClick={() => setMode('register')} className="text-indigo-400 hover:underline">
                  Create account
                </button>
                <button type="button" onClick={() => setMode('options')} style={{ color: 'var(--text-secondary)' }}>
                  ← Back
                </button>
              </div>
            </form>
          )}

          {/* Register form */}
          {mode === 'register' && (
            <form onSubmit={handleRegister} className="space-y-4">
              <div>
                <label className="block text-sm font-medium mb-1" style={{ color: 'var(--text-secondary)' }}>Email</label>
                <input
                  type="email" required value={email} onChange={e => setEmail(e.target.value)}
                  className="w-full px-3 py-2 border rounded-lg focus:ring-2 focus:ring-indigo-500 outline-none"
                  style={{ borderColor: 'var(--border-primary)', backgroundColor: 'var(--card-bg)', color: 'var(--text-primary)' }}
                />
              </div>
              <div>
                <label className="block text-sm font-medium mb-1" style={{ color: 'var(--text-secondary)' }}>Password (6+ characters)</label>
                <input
                  type="password" required minLength={6} value={password} onChange={e => setPassword(e.target.value)}
                  className="w-full px-3 py-2 border rounded-lg focus:ring-2 focus:ring-indigo-500 outline-none"
                  style={{ borderColor: 'var(--border-primary)', backgroundColor: 'var(--card-bg)', color: 'var(--text-primary)' }}
                />
              </div>
              <button
                type="submit" disabled={loading}
                className="w-full py-2.5 bg-green-600 text-white rounded-lg hover:bg-green-700 transition-colors font-medium disabled:opacity-50"
              >
                {loading ? 'Creating…' : 'Create Account'}
              </button>
              <button type="button" onClick={() => setMode('email')} className="w-full text-sm" style={{ color: 'var(--text-secondary)' }}>
                ← Back to Sign In
              </button>
            </form>
          )}

          {/* Magic link form */}
          {mode === 'magic' && !magicSent && (
            <form onSubmit={handleMagicLink} className="space-y-4">
              <div className="p-3 rounded-lg text-sm" style={{ background: 'rgba(139,92,246,0.1)', color: 'var(--text-primary)' }}>
                ✨ We'll send a secure sign-in link to your email — no password needed!
              </div>
              <div>
                <label className="block text-sm font-medium mb-1" style={{ color: 'var(--text-secondary)' }}>Email</label>
                <input
                  type="email" required value={email} onChange={e => setEmail(e.target.value)}
                  className="w-full px-3 py-2 border rounded-lg focus:ring-2 focus:ring-violet-500 outline-none"
                  style={{ borderColor: 'var(--border-primary)', backgroundColor: 'var(--card-bg)', color: 'var(--text-primary)' }}
                  placeholder="you@example.com"
                />
              </div>
              <button
                type="submit" disabled={loading}
                className="w-full py-2.5 bg-gradient-to-r from-violet-500 to-purple-500 text-white rounded-lg hover:from-violet-600 hover:to-purple-600 transition-all font-medium disabled:opacity-50"
              >
                {loading ? 'Sending…' : 'Send Magic Link ✨'}
              </button>
              <button type="button" onClick={() => setMode('options')} className="w-full text-sm" style={{ color: 'var(--text-secondary)' }}>
                ← Back
              </button>
            </form>
          )}

          {/* Magic link sent confirmation */}
          {mode === 'magic' && magicSent && (
            <div className="text-center py-4">
              <div className="text-4xl mb-3">📧</div>
              <h3 className="text-lg font-semibold" style={{ color: 'var(--text-primary)' }}>Check your email!</h3>
              <p className="text-sm mt-2" style={{ color: 'var(--text-secondary)' }}>
                We've sent a sign-in link to <strong style={{ color: 'var(--text-secondary)' }}>{email}</strong>.
                Click the link to sign in — no password needed.
              </p>
              <button
                onClick={() => { setMagicSent(false); setMode('options') }}
                className="mt-4 text-sm text-indigo-400 hover:underline"
              >
                ← Back to options
              </button>
            </div>
          )}

          {/* Guest notice */}
          <div className="mt-6 pt-4 border-t" style={{ borderColor: 'var(--border-primary)' }}>
            <p className="text-xs text-center text-gray-400">
              You can use the app without signing in. Login saves your portfolio across devices.
            </p>
            <p className="mt-2 text-xs text-center text-gray-400">
              By continuing you agree to our{' '}
              <Link to="/terms" onClick={onClose} className="text-indigo-400 hover:underline">Terms</Link>{' '}
              and{' '}
              <Link to="/privacy" onClick={onClose} className="text-indigo-400 hover:underline">Privacy Policy</Link>.
            </p>
          </div>
        </div>
      </div>
    </div>
  )
}
