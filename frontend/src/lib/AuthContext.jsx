import { createContext, useContext, useState, useEffect, useCallback } from 'react'
import { onAuthStateChanged } from 'firebase/auth'
import {
  auth,
  isFirebaseConfigured,
  signInWithProvider,
  signInWithEmail,
  signUpWithEmail,
  sendMagicLink,
  completeMagicLinkSignIn,
  signOut,
  getIdToken,
} from './firebase'
import api, { ensureGuestId } from './api'
import { trackLogin, trackLogout, setUserProperties } from './analytics'

// Sanitize Firebase auth errors to prevent account enumeration
function sanitizeAuthError(error) {
  const code = error?.code || ''
  if (code.includes('user-not-found') || code.includes('wrong-password') || code.includes('invalid-credential'))
    return 'Invalid email or password.'
  if (code.includes('email-already-in-use'))
    return 'An account with this email already exists.'
  if (code.includes('too-many-requests'))
    return 'Too many attempts. Please try again later.'
  if (code.includes('popup-closed'))
    return 'Sign-in popup was closed.'
  return 'Authentication failed. Please try again.'
}

const AuthContext = createContext(null)
export { AuthContext }

// Guest ID management — uses server-signed IDs to prevent impersonation.
function getGuestId() {
  let id = localStorage.getItem('guestId')
  // Migrate away legacy UNSIGNED ids (a signed id looks like "<uuid>.<sig>").
  // The backend now rejects unsigned ids, so discard and re-fetch a signed one.
  if (id && !id.includes('.')) {
    localStorage.removeItem('guestId')
    id = null
  }
  if (!id) ensureGuestId().catch(() => {})
  return id
}

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null)       // Firebase user or null
  const [profile, setProfile] = useState(null)  // Backend user profile
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)

  const isGuest = !user
  const guestId = getGuestId()

  // Fetch backend profile
  const fetchProfile = useCallback(async () => {
    try {
      const resp = await api.get('/auth/me')
      setProfile(resp.data)
      setUserProperties(!resp.data?.firebase_uid)
    } catch {
      // Profile fetch failed — not critical
    }
  }, [])

  // Listen to Firebase auth state
  useEffect(() => {
    if (!isFirebaseConfigured || !auth) {
      setLoading(false)
      fetchProfile()
      return
    }

    const unsubscribe = onAuthStateChanged(auth, async (firebaseUser) => {
      setUser(firebaseUser)
      setLoading(false)

      if (firebaseUser) {
        // Migrate guest data if user just logged in
        const prevGuestId = localStorage.getItem('guestId')
        if (prevGuestId) {
          try {
            await api.post('/auth/migrate', { guest_id: prevGuestId })
            localStorage.removeItem('guestId')
          } catch {
            // Migration may fail if no guest data — that's ok
          }
        }
      }

      fetchProfile()
    })

    // Check for magic link callback
    completeMagicLinkSignIn().catch(() => {})

    return () => unsubscribe()
  }, [fetchProfile])

  // Login methods
  const loginWithProvider = async (providerName) => {
    setError(null)
    try {
      await signInWithProvider(providerName)
      trackLogin(providerName)
    } catch (e) {
      setError(sanitizeAuthError(e))
      throw e
    }
  }

  const loginWithEmail = async (email, password) => {
    setError(null)
    try {
      await signInWithEmail(email, password)
      trackLogin('email')
    } catch (e) {
      setError(sanitizeAuthError(e))
      throw e
    }
  }

  const registerWithEmail = async (email, password) => {
    setError(null)
    try {
      await signUpWithEmail(email, password)
    } catch (e) {
      setError(sanitizeAuthError(e))
      throw e
    }
  }

  const loginWithMagicLink = async (email) => {
    setError(null)
    try {
      await sendMagicLink(email)
    } catch (e) {
      setError(sanitizeAuthError(e))
      throw e
    }
  }

  const logout = async () => {
    trackLogout()
    await signOut()
    setUser(null)
    setProfile(null)
    // Generate fresh signed guest ID for clean separation
    try {
      await ensureGuestId({ force: true })
    } catch {
      /* leave guestId unset — a signed ID will be fetched on next load */
    }
  }

  const value = {
    user,
    profile,
    loading,
    error,
    isGuest,
    isFirebaseConfigured,
    guestId,
    loginWithProvider,
    loginWithEmail,
    registerWithEmail,
    loginWithMagicLink,
    logout,
    refreshProfile: fetchProfile,
    getIdToken,
  }

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth() {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth must be used within AuthProvider')
  return ctx
}
