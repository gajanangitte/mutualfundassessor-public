import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('../lib/api', () => ({
  default: {
    get: vi.fn(),
    post: vi.fn(),
    put: vi.fn(),
    delete: vi.fn(),
  },
}))

vi.mock('react-helmet-async', () => ({
  Helmet: () => null,
  HelmetProvider: ({ children }) => children,
}))

const mockToastError = vi.fn()

vi.mock('../lib/ToastContext', () => ({
  useToast: () => ({ toast: vi.fn(), success: vi.fn(), error: mockToastError, warn: vi.fn() }),
}))

vi.mock('../lib/analytics', () => ({
  trackProfileUpdate: vi.fn(),
  trackFunnelStep: vi.fn(),
  bumpSessionEngagement: vi.fn(),
  trackPageView: vi.fn(),
  startPageTimer: vi.fn(),
  endPageTimer: vi.fn(),
  initScrollTracking: vi.fn(),
  flushScrollDepth: vi.fn(),
}))

vi.mock('../lib/AuthContext', () => ({
  useAuth: () => ({ user: null, logout: vi.fn() }),
}))

vi.mock('../lib/firebase', () => ({
  deleteAccount: vi.fn(),
}))

import api from '../lib/api'
import Profile from '../pages/Profile'

function renderProfile() {
  return render(
    <MemoryRouter>
      <Profile />
    </MemoryRouter>
  )
}

describe('Profile', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('shows loading state initially', () => {
    api.get.mockReturnValue(new Promise(() => {})) // never resolves
    renderProfile()
    expect(screen.getByText('Loading profile…')).toBeInTheDocument()
  })

  it('renders profile form fields after loading', async () => {
    api.get.mockRejectedValue({ response: { status: 404 } })
    renderProfile()
    await waitFor(() => {
      expect(screen.getByText('👤 Investor Profile')).toBeInTheDocument()
    })
    expect(screen.getByPlaceholderText('e.g., 80000')).toBeInTheDocument()
    expect(screen.getByPlaceholderText('e.g., 10000')).toBeInTheDocument()
  })

  it('shows risk tolerance cards', async () => {
    api.get.mockRejectedValue({ response: { status: 404 } })
    renderProfile()
    await waitFor(() => {
      expect(screen.getByText('Conservative')).toBeInTheDocument()
    })
    expect(screen.getAllByText('Moderate').length).toBeGreaterThanOrEqual(1)
    expect(screen.getByText('Aggressive')).toBeInTheDocument()
  })

  it('loads existing profile data', async () => {
    api.get.mockResolvedValue({
      data: {
        monthly_salary: 80000,
        monthly_commitment: 10000,
        risk_tolerance: 'aggressive',
        goals: [],
      },
    })
    renderProfile()
    await waitFor(() => {
      expect(screen.getByPlaceholderText('e.g., 80000')).toHaveValue(80000)
    })
    expect(screen.getByPlaceholderText('e.g., 10000')).toHaveValue(10000)
  })

  it('loads and saves persisted email reminder preferences', async () => {
    const user = userEvent.setup()
    api.get.mockImplementation((url) => {
      if (url === '/user/notification-preferences') {
        return Promise.resolve({
          data: {
            weekly_digest: true,
            nav_alerts: true,
            email: 'investor@example.com',
            email_available: true,
            delivery_available: true,
          },
        })
      }
      if (url === '/portfolio/holdings') return Promise.resolve({ data: [] })
      return Promise.resolve({
        data: {
          monthly_salary: 80000,
          monthly_commitment: 10000,
          risk_tolerance: 'moderate',
          goals: [],
        },
      })
    })
    api.put.mockResolvedValue({
      data: {
        weekly_digest: true,
        nav_alerts: true,
        email: 'investor@example.com',
        email_available: true,
        delivery_available: true,
      },
    })
    renderProfile()

    const digest = await screen.findByRole('checkbox', { name: /Weekly portfolio digest/ })
    expect(digest).toBeChecked()
    expect(screen.getByText(/investor@example.com/)).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Save email reminders' }))

    await waitFor(() => {
      expect(api.put).toHaveBeenCalledWith('/user/notification-preferences', {
        weekly_digest: true,
        nav_alerts: true,
      })
    })
  })

  it('allows preference changes while delivery is unavailable', async () => {
    api.get.mockImplementation((url) => {
      if (url === '/user/notification-preferences') {
        return Promise.resolve({
          data: {
            weekly_digest: true,
            nav_alerts: true,
            email: 'investor@example.com',
            email_available: true,
            delivery_available: false,
          },
        })
      }
      if (url === '/portfolio/holdings') return Promise.resolve({ data: [] })
      return Promise.resolve({ data: { goals: [] } })
    })
    renderProfile()

    expect(await screen.findByRole('checkbox', { name: /Weekly portfolio digest/ })).toBeEnabled()
    expect(screen.getByRole('checkbox', { name: /Watchlist target alerts/ })).toBeEnabled()
    expect(screen.getByRole('button', { name: 'Save email reminders' })).toBeEnabled()
    expect(screen.getByText(/reminders will resume when delivery is restored/)).toBeInTheDocument()
  })

  it('saves profile via POST for new profile', async () => {
    const user = userEvent.setup()
    api.get.mockRejectedValue({ response: { status: 404 } })
    api.post.mockResolvedValue({ data: {} })
    renderProfile()

    await waitFor(() => {
      expect(screen.getByPlaceholderText('e.g., 80000')).toBeInTheDocument()
    })

    await user.type(screen.getByPlaceholderText('e.g., 80000'), '50000')
    await user.type(screen.getByPlaceholderText('e.g., 10000'), '5000')
    await user.click(screen.getByText('Create Profile'))

    await waitFor(() => {
      expect(api.post).toHaveBeenCalledWith('/user/profile', expect.objectContaining({
        monthly_salary: 50000,
        monthly_commitment: 5000,
        risk_tolerance: 'moderate',
      }))
    })
  })

  it('saves profile via PUT for existing profile', async () => {
    const user = userEvent.setup()
    api.get.mockResolvedValue({
      data: {
        monthly_salary: 80000,
        monthly_commitment: 10000,
        risk_tolerance: 'moderate',
        goals: [],
      },
    })
    api.put.mockResolvedValue({ data: {} })
    renderProfile()

    await waitFor(() => {
      expect(screen.getByText('Update Profile')).toBeInTheDocument()
    })

    await user.click(screen.getByText('Update Profile'))

    await waitFor(() => {
      expect(api.put).toHaveBeenCalledWith('/user/profile', expect.objectContaining({
        risk_tolerance: 'moderate',
      }))
    })
  })

  it('shows error toast on save failure', async () => {
    const user = userEvent.setup()
    api.get.mockRejectedValue({ response: { status: 404 } })
    api.post.mockRejectedValue(new Error('Network error'))
    renderProfile()

    await waitFor(() => {
      expect(screen.getByPlaceholderText('e.g., 80000')).toBeInTheDocument()
    })

    await user.type(screen.getByPlaceholderText('e.g., 80000'), '50000')
    await user.type(screen.getByPlaceholderText('e.g., 10000'), '5000')
    await user.click(screen.getByText('Create Profile'))

    await waitFor(() => {
      expect(mockToastError).toHaveBeenCalledWith('Failed to save profile')
    })
  })

  it('shows "+ Add Goal" button', async () => {
    api.get.mockRejectedValue({ response: { status: 404 } })
    renderProfile()
    await waitFor(() => {
      expect(screen.getByRole('button', { name: /Add Goal/ })).toBeInTheDocument()
    })
  })

  it('displays existing goals', async () => {
    api.get.mockResolvedValue({
      data: {
        monthly_salary: 80000,
        monthly_commitment: 10000,
        risk_tolerance: 'moderate',
        goals: [
          { id: 1, goal_type: 'retirement', target_amount: 20000000, timeline_years: 25 },
        ],
      },
    })
    renderProfile()
    await waitFor(() => {
      expect(screen.getByText('Retirement')).toBeInTheDocument()
    })
  })
})
