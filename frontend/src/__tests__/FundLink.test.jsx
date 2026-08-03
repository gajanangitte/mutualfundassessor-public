import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it } from 'vitest'

import FundLink from '../components/FundLink'

describe('FundLink', () => {
  it('renders a native link to scheme details', () => {
    render(
      <MemoryRouter>
        <FundLink name="Example Fund" schemeCode="123456" />
      </MemoryRouter>
    )

    expect(screen.getByRole('link', { name: 'Example Fund' })).toHaveAttribute(
      'href',
      '/fund/123456'
    )
  })

  it('falls back to an encoded Explorer search link', () => {
    render(
      <MemoryRouter>
        <FundLink name="Example & Growth Fund" />
      </MemoryRouter>
    )

    expect(screen.getByRole('link', { name: 'Example & Growth Fund' })).toHaveAttribute(
      'href',
      '/explorer?q=Example%20%26%20Growth%20Fund'
    )
  })
})
