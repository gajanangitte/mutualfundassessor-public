import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import InstallPrompt from './InstallPrompt'

const originalUserAgent = Object.getOwnPropertyDescriptor(window.navigator, 'userAgent')
const originalStandalone = Object.getOwnPropertyDescriptor(window.navigator, 'standalone')
const originalMatchMedia = window.matchMedia

function setUserAgent(userAgent) {
  Object.defineProperty(window.navigator, 'userAgent', {
    configurable: true,
    value: userAgent,
  })
}

function setStandalone(isStandalone) {
  Object.defineProperty(window.navigator, 'standalone', {
    configurable: true,
    value: isStandalone,
  })
}

function setDisplayMode(isStandalone) {
  window.matchMedia = vi.fn().mockReturnValue({
    matches: isStandalone,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
  })
}

function dispatchInstallPrompt(outcome = 'accepted') {
  const event = new Event('beforeinstallprompt')
  event.prompt = vi.fn()
  event.userChoice = Promise.resolve({ outcome })

  act(() => {
    window.dispatchEvent(event)
  })

  return event
}

describe('InstallPrompt', () => {
  beforeEach(() => {
    localStorage.clear()
    setUserAgent('Mozilla/5.0 Chrome/123 Safari/537.36')
    setStandalone(false)
    setDisplayMode(false)
  })

  afterEach(() => {
    vi.restoreAllMocks()
    localStorage.clear()
    window.matchMedia = originalMatchMedia

    if (originalUserAgent) {
      Object.defineProperty(window.navigator, 'userAgent', originalUserAgent)
    }
    if (originalStandalone) {
      Object.defineProperty(window.navigator, 'standalone', originalStandalone)
    } else {
      delete window.navigator.standalone
    }
  })

  it('shows and accepts the native desktop install prompt', async () => {
    render(<InstallPrompt />)
    const installEvent = dispatchInstallPrompt()

    expect(screen.getByText('Install MF Assessor')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Install' }))

    expect(installEvent.prompt).toHaveBeenCalledOnce()
    await waitFor(() => {
      expect(screen.queryByText('Install MF Assessor')).not.toBeInTheDocument()
    })
    expect(localStorage.getItem('pwa_dismissed')).toBeNull()
  })

  it('shows iOS home-screen instructions without a native event', () => {
    setUserAgent(
      'Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 Version/17.0 Mobile/15E148 Safari/604.1',
    )

    render(<InstallPrompt />)

    expect(screen.getByText('Install MF Assessor')).toBeInTheDocument()
    expect(screen.getByText(/Tap Share, then choose “Add to Home Screen”/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Install' })).not.toBeInTheDocument()
  })

  it('stays hidden in standalone display mode', () => {
    setDisplayMode(true)
    render(<InstallPrompt />)
    dispatchInstallPrompt()

    expect(screen.queryByText('Install MF Assessor')).not.toBeInTheDocument()
  })

  it('honors the dismissal cooldown', () => {
    localStorage.setItem('pwa_dismissed', Date.now().toString())
    render(<InstallPrompt />)
    dispatchInstallPrompt()

    expect(screen.queryByText('Install MF Assessor')).not.toBeInTheDocument()
  })

  it('stores the cooldown when the banner is dismissed', () => {
    render(<InstallPrompt />)
    dispatchInstallPrompt()

    fireEvent.click(screen.getByRole('button', { name: 'Dismiss install prompt' }))

    expect(screen.queryByText('Install MF Assessor')).not.toBeInTheDocument()
    expect(Number(localStorage.getItem('pwa_dismissed'))).toBeGreaterThan(0)
  })
})
