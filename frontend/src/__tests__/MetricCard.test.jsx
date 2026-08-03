import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import MetricCard from '../components/MetricCard'

describe('MetricCard', () => {
  it('renders label and value', () => {
    render(<MetricCard label="Sharpe Ratio" value="1.5" />)
    expect(screen.getByText('Sharpe Ratio')).toBeInTheDocument()
    expect(screen.getByText('1.5')).toBeInTheDocument()
  })

  it('applies green color coding by default', () => {
    const { container } = render(<MetricCard label="Test" value="10" />)
    const card = container.firstChild
    expect(card.className).toContain('border-green-400')
  })

  it('applies yellow color coding', () => {
    const { container } = render(<MetricCard label="Test" value="5" colorCode="yellow" />)
    const card = container.firstChild
    expect(card.className).toContain('border-yellow-400')
  })

  it('applies red color coding', () => {
    const { container } = render(<MetricCard label="Test" value="1" colorCode="red" />)
    const card = container.firstChild
    expect(card.className).toContain('border-red-400')
  })

  it('shows tooltip when provided', async () => {
    const user = userEvent.setup()
    render(<MetricCard label="Alpha" value="2.5" tooltip="Alpha measures excess return" />)
    expect(screen.getByText('ℹ️')).toBeInTheDocument()
    await user.hover(screen.getByText('ℹ️').closest('span'))
    expect(screen.getByText('Alpha measures excess return')).toBeInTheDocument()
  })

  it('does not show tooltip when not provided', () => {
    render(<MetricCard label="Beta" value="0.9" />)
    expect(screen.queryByText('ℹ️')).not.toBeInTheDocument()
  })
})
