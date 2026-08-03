import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { vi } from 'vitest'

vi.mock('../lib/api', () => ({
  default: { get: vi.fn(), post: vi.fn(), put: vi.fn(), delete: vi.fn() },
}))

const mockSuccess = vi.fn()
const mockError = vi.fn()
vi.mock('../lib/ToastContext', () => ({
  useToast: () => ({ toast: vi.fn(), success: mockSuccess, error: mockError, warn: vi.fn() }),
}))

vi.mock('../lib/analytics', () => ({
  trackFunnelStep: vi.fn(),
  trackProfileUpdate: vi.fn(),
}))

import api from '../lib/api'
import OnboardingWizard from '../components/OnboardingWizard'

function renderWizard() {
  return render(
    <MemoryRouter>
      <OnboardingWizard />
    </MemoryRouter>
  )
}

describe('OnboardingWizard', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    localStorage.clear()
  })

  it('does not show if onboarding was already seen', async () => {
    localStorage.setItem('onboarding_seen', '1')
    renderWizard()
    // Give the delayed effect time to (not) run
    await new Promise((r) => setTimeout(r, 1100))
    expect(api.get).not.toHaveBeenCalled()
    expect(screen.queryByRole('dialog')).toBeNull()
  })

  it('does not show for a user who already has a profile', async () => {
    api.get.mockResolvedValue({ data: { monthly_salary: 80000 } })
    renderWizard()
    await new Promise((r) => setTimeout(r, 1100))
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(localStorage.getItem('onboarding_seen')).toBe('1')
  })

  it('shows for a new user (no profile) and walks through both steps', async () => {
    api.get.mockRejectedValue(new Error('no profile'))
    api.post.mockResolvedValue({ data: {} })
    const user = userEvent.setup()
    renderWizard()

    const dialog = await screen.findByRole('dialog', {}, { timeout: 2500 })
    expect(dialog).toBeInTheDocument()
    expect(screen.getByText(/Let.s set you up/i)).toBeInTheDocument()

    await user.type(screen.getByLabelText(/Monthly income/i), '80000')
    await user.type(screen.getByLabelText(/Monthly investment budget/i), '10000')
    await user.click(screen.getByRole('button', { name: /Aggressive/i }))
    await user.click(screen.getByRole('button', { name: /Continue/i }))

    await waitFor(() => expect(api.post).toHaveBeenCalledWith(
      '/user/profile',
      expect.objectContaining({ monthly_salary: 80000, monthly_commitment: 10000, risk_tolerance: 'aggressive' }),
    ))
    // Advanced to step 2
    expect(await screen.findByText(/Import from a statement/i)).toBeInTheDocument()
    expect(localStorage.getItem('onboarding_seen')).toBe('1')
  }, 10000)

  it('falls back to PUT if POST fails (profile already exists)', async () => {
    api.get.mockRejectedValue(new Error('no profile'))
    api.post.mockRejectedValue(new Error('exists'))
    api.put.mockResolvedValue({ data: {} })
    const user = userEvent.setup()
    renderWizard()

    await screen.findByRole('dialog', {}, { timeout: 2500 })
    await user.type(screen.getByLabelText(/Monthly income/i), '50000')
    await user.type(screen.getByLabelText(/Monthly investment budget/i), '5000')
    await user.click(screen.getByRole('button', { name: /Continue/i }))

    await waitFor(() => expect(api.put).toHaveBeenCalled())
    expect(await screen.findByText(/Import from a statement/i)).toBeInTheDocument()
  })

  it('Skip for now dismisses and remembers', async () => {
    api.get.mockRejectedValue(new Error('no profile'))
    const user = userEvent.setup()
    renderWizard()

    await screen.findByRole('dialog', {}, { timeout: 2500 })
    await user.click(screen.getByRole('button', { name: /Skip for now/i }))

    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    expect(localStorage.getItem('onboarding_seen')).toBe('1')
    expect(api.post).not.toHaveBeenCalled()
  })

  it('Continue is disabled until income is entered', async () => {
    api.get.mockRejectedValue(new Error('no profile'))
    renderWizard()
    await screen.findByRole('dialog', {}, { timeout: 2500 })
    expect(screen.getByRole('button', { name: /Continue/i })).toBeDisabled()
  })
})
