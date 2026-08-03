import axios from 'axios'
import { auth, isFirebaseConfigured } from './firebase'

const api = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL || '/api',
  timeout: 300000,   // 5 min — ML pipeline + 350 fund scoring can be slow
})

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || '/api'
let guestIdPromise = null

function isSignedGuestId(value) {
  return typeof value === 'string' && value.includes('.')
}

export async function ensureGuestId({ force = false } = {}) {
  if (force) localStorage.removeItem('guestId')

  const stored = localStorage.getItem('guestId')
  if (isSignedGuestId(stored)) return stored
  if (stored) localStorage.removeItem('guestId')

  if (!guestIdPromise) {
    guestIdPromise = fetch(`${API_BASE_URL}/auth/guest-id`, { method: 'POST' })
      .then(async (response) => {
        if (!response.ok) throw new Error('Unable to create guest session')
        const data = await response.json()
        if (!isSignedGuestId(data?.guest_id)) {
          throw new Error('Server returned an invalid guest session')
        }
        const tokenCreatedElsewhere = localStorage.getItem('guestId')
        if (isSignedGuestId(tokenCreatedElsewhere)) {
          return tokenCreatedElsewhere
        }
        localStorage.setItem('guestId', data.guest_id)
        return data.guest_id
      })
      .finally(() => {
        guestIdPromise = null
      })
  }

  return guestIdPromise
}

async function replaceRejectedGuestId(rejectedGuestId) {
  const currentGuestId = localStorage.getItem('guestId')
  return (
    isSignedGuestId(currentGuestId) && currentGuestId !== rejectedGuestId
      ? currentGuestId
      : ensureGuestId({ force: true })
  )
}

// Wait for Firebase auth to initialize before first request
let authReady = !isFirebaseConfigured
const authReadyPromise = new Promise((resolve) => {
  if (!isFirebaseConfigured || !auth) {
    resolve()
    return
  }
  import('firebase/auth').then(({ onAuthStateChanged }) => {
    const unsub = onAuthStateChanged(auth, () => {
      authReady = true
      unsub()
      resolve()
    })
  })
})

export async function authenticatedFetch(input, init = {}) {
  if (!authReady) await authReadyPromise

  const headers = new Headers(init.headers || {})
  try {
    if (auth?.currentUser) {
      headers.delete('X-Guest-ID')
      headers.set('Authorization', `Bearer ${await auth.currentUser.getIdToken()}`)
    } else {
      headers.delete('Authorization')
      headers.set('X-Guest-ID', await ensureGuestId())
    }
  } catch (error) {
    if (!auth?.currentUser) throw error
    headers.delete('Authorization')
    headers.set('X-Guest-ID', await ensureGuestId())
  }

  let response = await fetch(input, { ...init, headers })
  if (response.status === 400 && headers.has('X-Guest-ID')) {
    const data = await response.clone().json().catch(() => null)
    if (data?.detail === 'Invalid guest ID') {
      headers.set(
        'X-Guest-ID',
        await replaceRejectedGuestId(headers.get('X-Guest-ID')),
      )
      response = await fetch(input, { ...init, headers })
    }
  }
  return response
}

// Intercept every request to add auth headers
api.interceptors.request.use(async (config) => {
  // Wait for Firebase to determine if user is logged in
  if (!authReady) await authReadyPromise

  try {
    if (auth?.currentUser) {
      const token = await auth.currentUser.getIdToken()
      config.headers.Authorization = `Bearer ${token}`
    } else {
      config.headers['X-Guest-ID'] = await ensureGuestId()
    }
  } catch (error) {
    if (!auth?.currentUser) throw error
    config.headers['X-Guest-ID'] = await ensureGuestId()
  }
  return config
})

// Retry with backoff for transient server errors (429, 503) and token refresh on 401
api.interceptors.response.use(
  (res) => res,
  async (error) => {
    const { config, response } = error
    if (!config || config._retryCount >= 2) return Promise.reject(error)

    const status = response?.status

    if (
      status === 400 &&
      response?.data?.detail === 'Invalid guest ID' &&
      config.headers?.['X-Guest-ID'] &&
      !config._guestRefreshed
    ) {
      config._guestRefreshed = true
      config.headers['X-Guest-ID'] = await replaceRejectedGuestId(
        config.headers['X-Guest-ID'],
      )
      return api(config)
    }

    // Token expired — try refresh once, then force sign-out
    if (status === 401 && auth?.currentUser) {
      // Already retried with refreshed token and STILL got 401 → session is broken
      if (config._tokenRefreshed) {
        // Force sign out — prevents infinite 401 loop
        try {
          const { signOut: fbSignOut } = await import('firebase/auth')
          await fbSignOut(auth)
        } catch { /* ignore */ }
        localStorage.removeItem('guestId')
        try {
          await ensureGuestId({ force: true })
        } catch {
          /* leave guestId unset — do not create an unsigned ID */
        }
        return Promise.reject(error)
      }
      // First 401 — try refreshing the token
      config._tokenRefreshed = true
      try {
        const newToken = await auth.currentUser.getIdToken(true)
        config.headers.Authorization = `Bearer ${newToken}`
        return api(config)
      } catch {
        // Token refresh itself failed — sign out immediately
        try {
          const { signOut: fbSignOut } = await import('firebase/auth')
          await fbSignOut(auth)
        } catch { /* ignore */ }
        localStorage.removeItem('guestId')
        return Promise.reject(error)
      }
    }

    if ((status === 429 || status === 503) && !config.skipRetry) {
      config._retryCount = (config._retryCount || 0) + 1
      const delay = config._retryCount * 2000 // 2s, 4s backoff
      await new Promise(r => setTimeout(r, delay))
      return api(config)
    }
    return Promise.reject(error)
  }
)

export default api
