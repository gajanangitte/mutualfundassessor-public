/**
 * Firebase configuration and auth provider setup.
 *
 * To enable Firebase Auth:
 * 1. Create a Firebase project at https://console.firebase.google.com
 * 2. Enable Auth providers (Google, GitHub, Email/Password, etc.)
 * 3. Copy your Firebase config values into a .env file:
 *    VITE_FIREBASE_API_KEY=...
 *    VITE_FIREBASE_AUTH_DOMAIN=...
 *    VITE_FIREBASE_PROJECT_ID=...
 *    VITE_FIREBASE_APP_ID=...
 *
 * Without these env vars, the app runs in guest-only mode.
 */

import { initializeApp } from 'firebase/app'
import {
  getAuth,
  GoogleAuthProvider,
  GithubAuthProvider,
  OAuthProvider,
  FacebookAuthProvider,
  EmailAuthProvider,
  signInWithPopup,
  signInWithEmailAndPassword,
  createUserWithEmailAndPassword,
  sendSignInLinkToEmail,
  isSignInWithEmailLink,
  signInWithEmailLink,
  signOut as firebaseSignOut,
  deleteUser,
} from 'firebase/auth'

const firebaseConfig = {
  apiKey: import.meta.env.VITE_FIREBASE_API_KEY || '',
  authDomain: import.meta.env.VITE_FIREBASE_AUTH_DOMAIN || '',
  projectId: import.meta.env.VITE_FIREBASE_PROJECT_ID || '',
  appId: import.meta.env.VITE_FIREBASE_APP_ID || '',
}

// Only initialize if config is provided
const isFirebaseConfigured = Boolean(firebaseConfig.apiKey && firebaseConfig.projectId)

let app = null
let auth = null

if (isFirebaseConfigured) {
  app = initializeApp(firebaseConfig)
  auth = getAuth(app)
}

// Auth providers
const googleProvider = new GoogleAuthProvider()
const githubProvider = new GithubAuthProvider()
const appleProvider = new OAuthProvider('apple.com')
const facebookProvider = new FacebookAuthProvider()

// Magic link action code settings
const actionCodeSettings = {
  url: window.location.origin + '/',
  handleCodeInApp: true,
}

/**
 * Sign in with OAuth provider (popup).
 */
export async function signInWithProvider(providerName) {
  if (!auth) throw new Error('Firebase not configured')

  const providers = {
    google: googleProvider,
    github: githubProvider,
    apple: appleProvider,
    facebook: facebookProvider,
  }

  const provider = providers[providerName]
  if (!provider) throw new Error(`Unknown provider: ${providerName}`)

  return signInWithPopup(auth, provider)
}

/**
 * Sign in with email and password.
 */
export async function signInWithEmail(email, password) {
  if (!auth) throw new Error('Firebase not configured')
  return signInWithEmailAndPassword(auth, email, password)
}

/**
 * Create account with email and password.
 */
export async function signUpWithEmail(email, password) {
  if (!auth) throw new Error('Firebase not configured')
  return createUserWithEmailAndPassword(auth, email, password)
}

/**
 * Send magic link email (passwordless sign-in).
 */
export async function sendMagicLink(email) {
  if (!auth) throw new Error('Firebase not configured')
  await sendSignInLinkToEmail(auth, email, actionCodeSettings)
  // Save email for verification on callback (sessionStorage — cleared on tab close)
  window.sessionStorage.setItem('emailForSignIn', email)
}

/**
 * Complete magic link sign-in (called on callback page).
 */
export async function completeMagicLinkSignIn() {
  if (!auth) throw new Error('Firebase not configured')
  if (!isSignInWithEmailLink(auth, window.location.href)) return null

  let email = window.sessionStorage.getItem('emailForSignIn')
  if (!email) {
    email = window.prompt('Please provide your email for confirmation')
  }
  if (!email) return null

  const result = await signInWithEmailLink(auth, email, window.location.href)
  window.sessionStorage.removeItem('emailForSignIn')
  return result
}

/**
 * Sign out.
 */
export async function signOut() {
  if (!auth) return
  return firebaseSignOut(auth)
}

/**
 * Get current Firebase ID token for API calls.
 */
export async function getIdToken() {
  if (!auth?.currentUser) return null
  return auth.currentUser.getIdToken(true)
}

/**
 * Permanently delete the current Firebase auth account (DPDP right to erasure).
 * May throw `auth/requires-recent-login` if the session is old — the caller
 * should ask the user to sign in again and retry.
 */
export async function deleteAccount() {
  if (!auth?.currentUser) return
  return deleteUser(auth.currentUser)
}

export { auth, isFirebaseConfigured }
