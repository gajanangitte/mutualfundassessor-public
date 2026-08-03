import { useEffect, useState } from 'react'

const DISMISS_COOLDOWN_MS = 7 * 24 * 60 * 60 * 1000

function wasRecentlyDismissed() {
  const lastDismissed = localStorage.getItem('pwa_dismissed')
  return Boolean(lastDismissed && Date.now() - Number(lastDismissed) < DISMISS_COOLDOWN_MS)
}

function isStandalone() {
  return Boolean(
    window.matchMedia?.('(display-mode: standalone)').matches
    || window.navigator?.standalone === true,
  )
}

function isIosSafari() {
  const userAgent = navigator.userAgent
  return /iPhone|iPad|iPod/.test(userAgent)
    && /Safari/.test(userAgent)
    && !/CriOS|FxiOS|Chrome/.test(userAgent)
}

export default function InstallPrompt() {
  const [deferredPrompt, setDeferredPrompt] = useState(null)
  const [dismissed, setDismissed] = useState(wasRecentlyDismissed)
  const [installed, setInstalled] = useState(isStandalone)
  const showIosPrompt = !installed && isIosSafari()

  useEffect(() => {
    if (dismissed || installed || showIosPrompt) return undefined

    const handler = (e) => {
      e.preventDefault()
      setDeferredPrompt(e)
    }
    window.addEventListener('beforeinstallprompt', handler)

    const installedHandler = () => {
      localStorage.removeItem('pwa_dismissed')
      setInstalled(true)
    }
    window.addEventListener('appinstalled', installedHandler)

    return () => {
      window.removeEventListener('beforeinstallprompt', handler)
      window.removeEventListener('appinstalled', installedHandler)
    }
  }, [dismissed, installed, showIosPrompt])

  const handleInstall = async () => {
    if (!deferredPrompt) return
    deferredPrompt.prompt()
    const { outcome } = await deferredPrompt.userChoice
    if (outcome === 'accepted') {
      localStorage.removeItem('pwa_dismissed')
      setInstalled(true)
    } else {
      handleDismiss()
    }
    setDeferredPrompt(null)
  }

  const handleDismiss = () => {
    setDismissed(true)
    localStorage.setItem('pwa_dismissed', String(Date.now()))
  }

  if (dismissed || installed) return null
  if (!deferredPrompt && !showIosPrompt) return null

  return (
    <aside className="pwa-install-prompt mx-auto mb-4 max-w-5xl animate-slide-in" aria-label="Install MF Assessor">
      <div className="flex items-center gap-3 rounded-2xl border px-3 py-3 shadow-sm sm:px-4"
        style={{ backgroundColor: 'var(--install-bg)', borderColor: 'var(--install-border)' }}>
        <span className="hidden h-10 w-10 shrink-0 items-center justify-center rounded-xl text-xl sm:flex" style={{ backgroundColor: 'var(--install-icon-bg)' }} aria-hidden="true">📲</span>
        <div className="min-w-0 flex-1">
          <p className="text-sm font-bold leading-5" style={{ color: 'var(--text-primary)' }}>Install MF Assessor</p>
          <p className="text-sm leading-5" style={{ color: 'var(--text-secondary)' }}>
            {showIosPrompt
              ? 'Tap Share, then choose “Add to Home Screen”.'
              : 'Open your portfolio faster and keep the app available from your home screen.'}
          </p>
        </div>
        {!showIosPrompt && (
          <button onClick={handleInstall}
            className="min-h-11 shrink-0 rounded-xl bg-indigo-700 px-4 py-2 text-sm font-bold text-white transition-colors hover:bg-indigo-800 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-indigo-600">
            Install
          </button>
        )}
        <button onClick={handleDismiss} aria-label="Dismiss install prompt"
          className="flex min-h-11 min-w-11 shrink-0 items-center justify-center rounded-xl text-lg leading-none transition-colors hover:bg-black/5 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-indigo-600"
          style={{ color: 'var(--text-secondary)' }}>
          ✕
        </button>
      </div>
    </aside>
  )
}
