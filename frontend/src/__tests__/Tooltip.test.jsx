import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import Tooltip from '../components/Tooltip'

describe('Tooltip', () => {
  it('renders the info icon', () => {
    render(<Tooltip text="Help text" />)
    expect(screen.getByText('ℹ️')).toBeInTheDocument()
  })

  it('does not show tooltip text initially', () => {
    render(<Tooltip text="Help text" />)
    expect(screen.queryByText('Help text')).not.toBeInTheDocument()
  })

  it('shows tooltip text on hover', async () => {
    const user = userEvent.setup()
    render(<Tooltip text="Help text" />)
    await user.hover(screen.getByText('ℹ️').closest('span'))
    expect(screen.getByText('Help text')).toBeInTheDocument()
  })

  it('hides tooltip text on mouse leave', async () => {
    const user = userEvent.setup()
    render(<Tooltip text="Help text" />)
    const trigger = screen.getByText('ℹ️').closest('span')
    await user.hover(trigger)
    expect(screen.getByText('Help text')).toBeInTheDocument()
    await user.unhover(trigger)
    expect(screen.queryByText('Help text')).not.toBeInTheDocument()
  })

  it('supports top position (default)', async () => {
    const user = userEvent.setup()
    render(<Tooltip text="Top tip" />)
    await user.hover(screen.getByText('ℹ️').closest('span'))
    const tip = screen.getByText('Top tip')
    expect(tip.className).toContain('bottom-full')
  })

  it('supports bottom position', async () => {
    const user = userEvent.setup()
    render(<Tooltip text="Bottom tip" position="bottom" />)
    await user.hover(screen.getByText('ℹ️').closest('span'))
    const tip = screen.getByText('Bottom tip')
    expect(tip.className).toContain('top-full')
  })

  it('supports left position', async () => {
    const user = userEvent.setup()
    render(<Tooltip text="Left tip" position="left" />)
    await user.hover(screen.getByText('ℹ️').closest('span'))
    const tip = screen.getByText('Left tip')
    expect(tip.className).toContain('right-full')
  })

  it('supports right position', async () => {
    const user = userEvent.setup()
    render(<Tooltip text="Right tip" position="right" />)
    await user.hover(screen.getByText('ℹ️').closest('span'))
    const tip = screen.getByText('Right tip')
    expect(tip.className).toContain('left-full')
  })
})
